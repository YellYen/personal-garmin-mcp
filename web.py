"""Local web dashboard: the MCP server's read-only tools, shown in your own browser.

It listens on this computer only. Run it and open the printed address.
"""

import argparse
import json
import logging
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastmcp.exceptions import ToolError

from garmin_mcp import tools
from garmin_mcp.client import Garmin
from garmin_mcp.everfit import Everfit

HOST = "127.0.0.1"
PORT = 8765
WEB_DIR = Path(__file__).resolve().parent / "webui"
# A fixed list, so a request can never name any other file.
STATIC = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/charts.js": ("charts.js", "text/javascript"),
}


def _number(query: dict, name: str, default: int) -> int:
    return int(query[name][0]) if name in query else default


ROUTES = {
    "/api/trends": lambda g, e, q: tools.get_trends(g, True, e),
    "/api/sleep": lambda g, e, q: tools.get_sleep(g, _number(q, "days", 28)),
    "/api/recovery": lambda g, e, q: tools.get_recovery(g, _number(q, "days", 28)),
    "/api/fitness": lambda g, e, q: tools.get_fitness(g, _number(q, "days", 90)),
    "/api/activities": lambda g, e, q: tools.list_activities(g, _number(q, "days", 28), None, e),
    "/api/activity": lambda g, e, q: tools.get_activity_details(g, _number(q, "id", 0), e),
    "/api/strength": lambda g, e, q: tools.get_everfit_workouts(g, e, _number(q, "days", 28)),
}


def make_server(garmin, everfit, port: int = PORT) -> ThreadingHTTPServer:
    lock = threading.Lock()  # the Garmin and Everfit clients are used by one request at a time

    class Handler(BaseHTTPRequestHandler):
        server_version = "garmin-dashboard"
        sys_version = ""

        def _reply(self, status: int, content: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(content)

        def _json(self, status: int, value: dict) -> None:
            self._reply(status, json.dumps(value).encode(), "application/json")

        def do_GET(self) -> None:
            # Refusing other host names stops a web page from reaching this server
            # through a domain it has pointed at 127.0.0.1 (DNS rebinding).
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"{HOST}:{port}", f"localhost:{port}"):
                return self._json(HTTPStatus.FORBIDDEN, {"error": "Unknown host."})
            url = urlsplit(self.path)
            if url.path in STATIC:
                name, kind = STATIC[url.path]
                return self._reply(HTTPStatus.OK, (WEB_DIR / name).read_bytes(), kind)
            if url.path == "/favicon.ico":
                return self._reply(HTTPStatus.NO_CONTENT, b"", "image/x-icon")
            route = ROUTES.get(url.path)
            if not route:
                return self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self._json(HTTPStatus.FORBIDDEN, {"error": "Cross-site request refused."})
            try:
                with lock:
                    result = route(garmin, everfit, parse_qs(url.query))
            except ToolError as exc:  # written to be safe to show
                return self._json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
            except ValueError:
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "Bad request."})
            except Exception as exc:
                logging.error("%s failed: %s", url.path, type(exc).__name__)
                return self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": (
                    "Could not read your data. Try again; if it keeps happening, "
                    "check the terminal running web.py.")})
            return self._json(HTTPStatus.OK, result)

        def log_message(self, format, *args) -> None:
            pass

    return ThreadingHTTPServer((HOST, port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Show your Garmin and Everfit data in the browser.")
    parser.add_argument("--port", type=int, default=PORT)
    server = make_server(Garmin(), Everfit(), parser.parse_args().port)
    print(f"Dashboard: http://{HOST}:{server.server_address[1]}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
