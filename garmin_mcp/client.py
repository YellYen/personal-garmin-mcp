"""Authentication, caching and safe errors around Garmin's official client.

Error messages built here never include the API key, token, request headers,
URLs or response bodies.
"""

import hashlib
import json
import os
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import requests
from fastmcp.exceptions import ToolError
from garmin_personal_api.auth import PersonalApiAuthenticator
from garmin_personal_api.client import GarminPersonalApiClient
from garmin_personal_api.errors import GarminPersonalApiError, HttpError

from . import paths

RECENT_TTL = 15 * 60
OLD_TTL = 12 * 60 * 60
PAGE_SIZE = 100
MAX_PAGES = 30


class GarminError(ToolError):
    """An error whose message is safe to show to the assistant."""


def _read_key() -> str:
    try:
        key = paths.API_KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        raise GarminError(
            "No API key found. Save your key in .secrets/api-key in the project folder."
        ) from None
    if not key or not key.isascii() or any(c.isspace() for c in key):
        raise GarminError(".secrets/api-key must contain only the key, on one line.")
    return key


def _connect(force: bool = False):
    with PersonalApiAuthenticator(bearer_token_cache_file=paths.TOKEN_CACHE_FILE) as auth:
        token = auth.obtain_token(_read_key(), force_refresh=force)
    return GarminPersonalApiClient(token.access_token)


def _http_message(status: int) -> str:
    hint = {
        401: " The API key may be wrong or expired; create a new one.",
        403: " The API key may be wrong or expired, or lacks access.",
        404: " Not found.",
        429: " Rate limited; wait a few minutes.",
    }.get(status, "")
    return f"Garmin returned HTTP {status}.{hint}"


class Garmin:
    """Cached, read-only access to Garmin."""

    def __init__(self, connect=_connect, cache_dir: Path | None = None,
                 activity_dir: Path | None = None, today=date.today):
        self._connect = connect
        self._api = None
        self._lock = threading.RLock()
        self.cache_dir = Path(cache_dir or paths.CACHE_DIR)
        self.activity_dir = Path(activity_dir or paths.ACTIVITY_DIR)
        self.today = today

    def _fetch(self, method: str, *args, **kwargs):
        try:
            with self._lock:
                if self._api is None:
                    self._api = self._connect()
                try:
                    return getattr(self._api, method)(*args, **kwargs)
                except HttpError as exc:
                    if exc.status_code != 401:
                        raise
                    self._api = self._connect(force=True)
                    return getattr(self._api, method)(*args, **kwargs)
        except GarminError:
            raise
        except HttpError as exc:
            raise GarminError(_http_message(exc.status_code)) from None
        except requests.RequestException as exc:
            raise GarminError(f"Could not reach Garmin ({type(exc).__name__}).") from None
        except GarminPersonalApiError:
            raise GarminError("Garmin sent an unexpected response.") from None
        except Exception as exc:
            raise GarminError(f"Unexpected error ({type(exc).__name__}).") from None

    def get(self, method: str, *args, ttl: float = RECENT_TTL, **kwargs):
        """Call a client method, reusing a cached JSON answer younger than ttl."""
        raw = json.dumps([method, args, kwargs], sort_keys=True, default=str)
        path = self.cache_dir / f"{method}-{hashlib.sha256(raw.encode()).hexdigest()[:16]}.json"
        try:
            if time.time() - path.stat().st_mtime < ttl:
                return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        value = self._fetch(method, *args, **kwargs)
        _write_private(path, json.dumps(value).encode())
        return value

    def by_range(self, method: str, start: date, end: date, max_days: int, key: str | None = None) -> list:
        """Fetch an inclusive date range in chunks the endpoint accepts, and join the lists."""
        items: list = []
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(chunk_start + timedelta(days=max_days - 1), end)
            recent = chunk_end >= self.today() - timedelta(days=2)
            value = self.get(method, chunk_start.isoformat(), chunk_end.isoformat(),
                             ttl=RECENT_TTL if recent else OLD_TTL)
            if key and isinstance(value, dict):
                value = value.get(key)
            items.extend(value or [])
            chunk_start = chunk_end + timedelta(days=1)
        return items

    def activities(self, start: date, end: date) -> list:
        found: list = []
        for page in range(MAX_PAGES):
            batch = self.get("search_activities", start=page * PAGE_SIZE, limit=PAGE_SIZE,
                             start_date=start.isoformat(), end_date=end.isoformat()) or []
            found.extend(batch)
            if len(batch) < PAGE_SIZE:
                break
        return found

    def activity_zip(self, activity_id: int) -> bytes:
        path = self.activity_dir / f"{int(activity_id)}.zip"
        if path.exists():
            return path.read_bytes()
        content = self._fetch("download_activity", int(activity_id))
        _write_private(path, content)
        return content


def _write_private(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(content)
    os.replace(temp, path)
