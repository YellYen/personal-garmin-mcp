import asyncio
import os
import subprocess
import sys

import pytest
import requests
from fastmcp import Client
from garmin_personal_api.errors import HttpError

from garmin_mcp import client, paths
from garmin_mcp.client import Garmin, GarminError

SECRET = "made-up-secret-value"  # pragma: allowlist secret


def failing(error):
    class Api:
        def get_fitness_age(self, when):
            raise error
    return Api()


@pytest.mark.parametrize("error", [
    HttpError(status_code=500, method="GET", url=f"https://example.test/{SECRET}", response_text=SECRET),
    requests.exceptions.InvalidHeader(f"bad header ApiKey {SECRET}"),
    ValueError(SECRET),
])
def test_errors_never_repeat_secrets(tmp_path, error):
    garmin = Garmin(connect=lambda force=False: failing(error), cache_dir=tmp_path)
    with pytest.raises(GarminError) as caught:
        garmin.get("get_fitness_age", "2030-01-01")
    assert SECRET not in str(caught.value)
    assert caught.value.__suppress_context__


def test_reauthenticates_once_on_401(tmp_path):
    forced = []
    expired = failing(HttpError(status_code=401, method="GET", url="u", response_text=""))

    class Fresh:
        def get_fitness_age(self, when):
            return []

    def connect(force=False):
        forced.append(force)
        return Fresh() if force else expired

    assert Garmin(connect=connect, cache_dir=tmp_path).get("get_fitness_age", "2030-01-01") == []
    assert forced == [False, True]


def test_bad_key_file_is_not_echoed(tmp_path, monkeypatch):
    key_file = tmp_path / "api-key"
    key_file.write_text(f"{SECRET} extra")
    monkeypatch.setattr(paths, "API_KEY_FILE", key_file)
    with pytest.raises(GarminError) as caught:
        client._read_key()
    assert SECRET not in str(caught.value)


def test_secrets_and_data_stay_in_project():
    assert paths.API_KEY_FILE == paths.PROJECT_ROOT / ".secrets" / "api-key"
    assert paths.TOKEN_CACHE_FILE.parent == paths.SECRETS_DIR
    assert paths.DATA_DIR == paths.PROJECT_ROOT / "data"


def test_paths_do_not_depend_on_working_directory(tmp_path):
    code = "from garmin_mcp import paths; print(paths.API_KEY_FILE)"
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True,
                         check=True, env=os.environ | {"PYTHONPATH": str(paths.PROJECT_ROOT)})
    assert out.stdout.strip() == str(paths.API_KEY_FILE)


def test_only_read_tools_are_offered():
    import server

    async def listing():
        async with Client(server.mcp) as session:
            return await session.list_tools()

    found = asyncio.run(listing())
    assert {t.name for t in found} == {"get_sleep", "get_recovery", "get_fitness", "list_activities",
                                       "get_activity_details", "get_trends",
                                       "get_everfit_workouts"}
    assert all(t.annotations.read_only_hint for t in found)


def test_commit_guard_finds_the_key_without_printing_it(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "check_secrets.py").write_bytes(
        (paths.PROJECT_ROOT / "scripts" / "check_secrets.py").read_bytes())
    (tmp_path / ".secrets").mkdir()
    (tmp_path / ".secrets" / "api-key").write_text(SECRET + "\n")
    (tmp_path / "notes.txt").write_text(f"key is {SECRET}")
    (tmp_path / "ride.fit").write_text("x")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-f", "notes.txt", "ride.fit"], cwd=tmp_path, check=True)
    result = subprocess.run([sys.executable, "scripts/check_secrets.py"], cwd=tmp_path,
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert "notes.txt" in result.stdout and "ride.fit" in result.stdout
    assert SECRET not in result.stdout + result.stderr
