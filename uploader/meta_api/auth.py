from __future__ import annotations

import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TextIO
from urllib.parse import parse_qs, urlencode, urlparse

INSTAGRAM_LOGIN_SCOPES = [
    "instagram_business_basic",
    "instagram_business_content_publish",
]
FACEBOOK_LOGIN_SCOPES = [
    "pages_show_list",
    "pages_manage_posts",
    "pages_read_engagement",
]

_META_OAUTH_URL = "https://www.facebook.com/v23.0/dialog/oauth"


def build_login_url(app_id: str, redirect_uri: str, scopes: list[str], state: str) -> str:
    query = urlencode(
        {
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "scope": ",".join(scopes),
            "response_type": "code",
            "state": state,
        }
    )
    return f"{_META_OAUTH_URL}?{query}"


def announce_login_url_and_try_open(login_url: str, out: TextIO | None = None) -> bool:
    stream = out or sys.stdout
    print(f"Open this URL to continue Meta login: {login_url}", file=stream)
    try:
        opened = bool(webbrowser.open(login_url))
    except Exception:
        opened = False
    if not opened:
        print("Browser did not open automatically. Paste the URL above into your browser.", file=stream)
    return opened


def wait_for_auth_code(host: str, port: int, path: str, timeout: int | float = 300) -> str:
    path = path or "/"
    callback_ready = threading.Event()
    state: dict[str, str] = {}

    class _CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != path:
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Not Found")
                return

            query = parse_qs(parsed.query)
            if "error" in query:
                message = query.get("error_description", query["error"])[0]
                state["error"] = message
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Meta authorization failed. Return to CLI for details.")
            elif query.get("code"):
                state["code"] = query["code"][0]
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Meta login received. You can close this window.")
            else:
                state["error"] = "callback received without code"
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Missing authorization code.")

            callback_ready.set()
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, _format: str, *_args: object) -> None:
            return

    server = ThreadingHTTPServer((host, port), _CallbackHandler)
    server.daemon_threads = True
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        if not callback_ready.wait(timeout):
            raise TimeoutError(
                f"meta login callback not received within {timeout} seconds at http://{host}:{port}{path}"
            )
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)

    if state.get("error"):
        raise RuntimeError(f"meta authorization failed: {state['error']}")
    code = state.get("code")
    if not code:
        raise RuntimeError("meta authorization failed: callback did not include code")
    return code
