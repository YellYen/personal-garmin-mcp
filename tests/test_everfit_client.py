import json
import os

import pytest

from garmin_mcp.everfit import Everfit, EverfitError

SECRET = "made-up-secret-value"  # pragma: allowlist secret


class Reply:
    def __init__(self, status, body):
        self.status_code, self.body = status, body

    def json(self):
        return self.body


class Http:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.replies.pop(0)


class Keychain:
    def get_password(self, service, user):
        return SECRET


def signed_in(tmp_path, *replies):
    session = tmp_path / "session.json"
    session.write_text(json.dumps({"email": "a@example.test", "device_id": "D", "token": "old",
                                   "client_id": "c1", "expires_at": None}))
    http = Http(*replies)
    return Everfit(http=http, keychain=Keychain(), session_file=session, cache_dir=tmp_path / "c"), http


def test_emailed_code_then_sign_in(tmp_path):
    http = Http(Reply(200, {"requires_2fa": True, "two_fa_token": "t2"}), Reply(200, {"data": {}}),
                Reply(200, {"token": "new", "user": {"_id": "c1"}}))
    everfit = Everfit(http=http, session_file=tmp_path / "s.json")
    everfit.login("a@example.test", SECRET, get_otp=lambda: " 123456 ")
    saved = json.loads((tmp_path / "s.json").read_text())
    assert saved["token"] == "new" and saved["client_id"] == "c1"
    assert SECRET not in (tmp_path / "s.json").read_text()
    if os.name != "nt":  # Windows has no owner-only file mode bits
        assert (tmp_path / "s.json").stat().st_mode & 0o077 == 0
    assert http.calls[1][2]["json"]["code"] == "123456"


def test_expired_token_is_renewed_once(tmp_path):
    everfit, http = signed_in(tmp_path, Reply(401, {}), Reply(200, {"token": "new", "user": {"_id": "c1"}}),
                              Reply(200, {"data": 1}))
    assert everfit._fetch("x", {}) == {"data": 1}
    assert http.calls[-1][2]["headers"]["x-access-token"] == "new"
    assert all(call[2]["allow_redirects"] is False for call in http.calls)


def test_errors_never_repeat_secrets(tmp_path):
    everfit, _ = signed_in(tmp_path, Reply(500, {"message": SECRET}))
    with pytest.raises(EverfitError) as caught:
        everfit._fetch("x", {})
    assert SECRET not in str(caught.value) and "old" not in str(caught.value)
