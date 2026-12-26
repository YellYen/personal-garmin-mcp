import json
import threading
from http.client import HTTPConnection

import pytest

import web
from garmin_mcp.client import GarminError

from .fakes import FakeEverfit


@pytest.fixture
def serve(garmin):
    servers = []

    def start(source=None, everfit=None):
        server = web.make_server(source or garmin, everfit or FakeEverfit(), port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)

        def get(path, headers=None):
            connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            connection.request("GET", path, headers=headers or {})
            response = connection.getresponse()
            body = response.read()
            connection.close()
            return response, body

        return get

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("path", [
    "/api/trends", "/api/sleep?days=7", "/api/recovery?days=7", "/api/fitness",
    "/api/activities?days=7", "/api/activity?id=123", "/api/strength?days=7",
])
def test_every_route_returns_data_without_private_fields(serve, path):
    response, body = serve()(path)
    assert response.status == 200
    assert json.loads(body)
    for private in (b"Sampletown", b"userProfile", b"ownerId", b"startLatitude", b"private note"):
        assert private not in body


@pytest.mark.parametrize("path", ["/", "/style.css", "/app.js", "/charts.js"])
def test_page_files_are_served_with_a_strict_policy(serve, path):
    response, body = serve()(path)
    assert response.status == 200 and body
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["Access-Control-Allow-Origin"] is None


@pytest.mark.parametrize("path", ["/.secrets/api-key", "/../web.py", "/webui/app.js", "/api/nothing"])
def test_nothing_else_can_be_read(serve, path):
    assert serve()(path)[0].status == 404


def test_other_hosts_and_cross_site_requests_are_refused(serve):
    get = serve()
    assert get("/api/trends", {"Host": "attacker.example"})[0].status == 403
    assert get("/api/trends", {"Sec-Fetch-Site": "cross-site"})[0].status == 403


def test_bad_numbers_are_rejected(serve):
    assert serve()("/api/sleep?days=lots")[0].status == 400


@pytest.mark.parametrize("error, status, shown", [
    (GarminError("No API key found."), 502, "No API key found."),
    (RuntimeError("made-up-secret-value"), 500, "Could not read your data. Try again; if it keeps happening, "
                                                "check the terminal running web.py."),
])
def test_errors_are_safe_to_show(serve, error, status, shown):
    class Broken:
        def today(self):
            raise error

    response, body = serve(source=Broken())("/api/sleep")
    assert response.status == status
    assert json.loads(body) == {"error": shown}
