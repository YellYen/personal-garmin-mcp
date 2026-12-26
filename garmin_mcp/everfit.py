"""Read-only access to your own Everfit workouts.

Everfit has no official API for a client's workout logs, so this uses the private endpoints of
its mobile app, as documented by github.com/tiararodney/everfit-internal-api (MIT). Everfit can
change or block them at any time.

The only requests made are the two sign-in calls and two workout reads. Error messages never
include the password, tokens, headers, URLs or response bodies.
"""

import base64
import hashlib
import json
import os
import threading
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

import requests

from . import paths
from .client import OLD_TTL, RECENT_TTL, GarminError, _write_private

BASE_URL = "https://api-prod4.everfit.io/api"
APP_VERSION, APP_BUILD, IOS_VERSION = "3.99.1", "2", "27.2"
APP_HEADERS = {
    "x-app-type": "ios-client",
    "user-agent": (f"everfit/{APP_VERSION} (io.everfit.appv2; build:{APP_BUILD}; "
                   f"iOS {IOS_VERSION}.0) Alamofire/5.12.2"),
    "agent": "ios",
    "agent-app-build": f"{APP_VERSION} ({APP_BUILD})",
    "agent-device-os": IOS_VERSION,
}
KEYRING_SERVICE = "personal-garmin-mcp:everfit"
EXPIRY_SKEW = 5 * 60
TIMEOUT = 30
LOGIN_HINT = "Run scripts/everfit_login.py in a terminal to sign in."


class EverfitError(GarminError):
    """An error whose message is safe to show to the assistant."""


def _timezone() -> str:
    _, found, name = os.path.realpath("/etc/localtime").partition("zoneinfo/")
    return name if found else "UTC"


def _claims(token: str) -> dict:
    """The payload of a JWT, unverified: used only for its expiry and profile id."""
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError):
        return {}
    return claims if isinstance(claims, dict) else {}


def _keyring():
    import keyring

    return keyring


class Everfit:
    def __init__(self, http=None, keychain=None, session_file: Path | None = None,
                 cache_dir: Path | None = None, today=date.today):
        self._http = http or requests.Session()
        self._keychain = keychain
        self.session_file = Path(session_file or paths.EVERFIT_SESSION_FILE)
        self.cache_dir = Path(cache_dir or paths.EVERFIT_CACHE_DIR)
        self.today = today
        self._lock = threading.RLock()

    @property
    def keychain(self):
        return self._keychain or _keyring()

    def configured(self) -> bool:
        return self.session_file.exists()

    def _saved(self) -> dict:
        try:
            saved = json.loads(self.session_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return saved if isinstance(saved, dict) else {}

    def _save(self, session: dict) -> None:
        _write_private(self.session_file, json.dumps(session).encode())

    def _send(self, method: str, path: str, headers: dict | None = None, **kwargs):
        try:
            # Redirects are refused so that the token is never sent to another host.
            return self._http.request(
                method, f"{BASE_URL}/{path}", timeout=TIMEOUT, allow_redirects=False,
                headers={**APP_HEADERS, "timezone": _timezone(), **(headers or {})}, **kwargs)
        except requests.RequestException as exc:
            raise EverfitError(f"Could not reach Everfit ({type(exc).__name__}).") from None

    @staticmethod
    def _json(response, what: str) -> dict:
        if response.status_code != 200 and response.status_code != 201:
            raise EverfitError(f"Everfit returned HTTP {response.status_code} for {what}.")
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise EverfitError(f"Everfit sent an unexpected response for {what}.")
        return body

    def login(self, email: str, password: str, get_otp=None) -> None:
        """Sign in and keep the token. get_otp is asked for the emailed code on a new device."""
        saved = self._saved()
        device = saved.get("device_id") or str(uuid.uuid4()).upper()

        def post():
            return self._json(self._send("POST", "auth/login/", {"x-device-token": device},
                                         data={"email": email, "password": password}), "sign-in")

        reply = post()
        if reply.get("requires_2fa"):
            if get_otp is None:
                raise EverfitError(f"Everfit wants the emailed code again. {LOGIN_HINT}")
            challenge = reply.get("two_fa_token")
            verified = self._json(self._send(
                "POST", "auth/2fa/verify-otp",
                {"x-access-token": challenge, "x-device-token": device},
                json={"code": str(get_otp()).strip(), "two_fa_token": challenge}), "the emailed code")
            verified = verified.get("data") or verified
            # A reply without a token still trusts the device, so signing in again then works.
            reply = verified if verified.get("token") else post()

        token = reply.get("token")
        if not token:
            raise EverfitError("Everfit did not return a sign-in token.")
        claims = _claims(token)
        client_id = (reply.get("user") or {}).get("_id") or claims.get("profileId")
        if not client_id:
            raise EverfitError("Everfit did not say which profile signed in.")
        lifetime_ms = reply.get("token_expiry") or 0
        self._save({
            "email": email, "device_id": device, "token": token, "client_id": client_id,
            "expires_at": claims.get("exp") or (time.time() + lifetime_ms / 1000 if lifetime_ms else None),
        })

    def _session(self, force: bool = False) -> dict:
        saved = self._saved()
        expires = saved.get("expires_at")
        if not force and saved.get("token") and (not expires or expires - EXPIRY_SKEW > time.time()):
            return saved
        email = saved.get("email")
        if not email:
            raise EverfitError(f"Everfit is not connected. {LOGIN_HINT}")
        try:
            password = self.keychain.get_password(KEYRING_SERVICE, email)
        except Exception as exc:
            raise EverfitError(f"Could not read the Keychain ({type(exc).__name__}).") from None
        if not password:
            raise EverfitError(f"No Everfit password in the Keychain. {LOGIN_HINT}")
        self.login(email, password)
        return self._saved()

    def _fetch(self, path: str, params: dict) -> dict:
        with self._lock:
            session = self._session()
            response = self._send("GET", path, {"x-access-token": session["token"]}, params=params)
            if response.status_code == 401:
                session = self._session(force=True)
                response = self._send("GET", path, {"x-access-token": session["token"]},
                                      params=params)
        return self._json(response, "workouts")

    def _get(self, path: str, params: dict, ttl: float) -> dict:
        raw = json.dumps([path, params, self._saved().get("client_id")], sort_keys=True)
        cached = self.cache_dir / f"{hashlib.sha256(raw.encode()).hexdigest()[:24]}.json"
        try:
            if time.time() - cached.stat().st_mtime < ttl:
                return json.loads(cached.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        value = self._fetch(path, params)
        _write_private(cached, json.dumps(value).encode())
        return value

    def _ttl(self, day: date) -> float:
        return RECENT_TTL if day >= self.today() - timedelta(days=2) else OLD_TTL

    def assignments(self, start: date, end: date) -> dict:
        """Raw list of the workouts scheduled from start to end."""
        client_id = self._session()["client_id"]
        return self._get("workout/v2/assignments/mobile", {
            "client": client_id,
            "start_date": start.strftime("%m-%d-%Y"),
            "end_date": end.strftime("%m-%d-%Y"),
            "is_include_video_workout": 0,
        }, self._ttl(end))

    def assignment(self, assignment_id: str, day: date) -> dict:
        """Raw detail of one workout, prescribed and logged."""
        return self._get("assignment/get-assignment",
                         {"assignmentId": str(assignment_id), "requestAchievement": "false"},
                         self._ttl(day))
