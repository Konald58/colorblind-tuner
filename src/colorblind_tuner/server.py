"""HTTP on 127.0.0.1 only, with a per-run token and a Host check."""

import hmac
import json
import logging
import secrets
import signal
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from colorblind_tuner.app import App, Refused
from colorblind_tuner.color import SIDES
from colorblind_tuner.filters import FilterError
from colorblind_tuner.naming import NAMES
from colorblind_tuner.store import OriginalUnreadable
from colorblind_tuner.wording import system

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
MAX_BODY = 4096
STATIC_DIR = Path(__file__).parent / "static"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/result.js": ("result.js", "text/javascript; charset=utf-8"),
    "/history.js": ("history.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
ACTIONS = ("start", "next", "answer", "cancel", "apply", "restore", "status", "resume", "history")
NEEDS_KEY = (
    b"Open the full address shown in the window where you started Colorblind Tuner. "
    b"It is a new one each time."
)
# A closed terminal is SIGHUP on a Mac and SIGBREAK on Windows.
STOP_SIGNALS = tuple(
    getattr(signal, name)
    for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")
    if hasattr(signal, name)
)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reusing an address would let another program take over the same port.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, app: App, port: int) -> None:
        super().__init__((HOST, port), Handler)
        self.app = app
        self.token = secrets.token_urlsafe(32)
        self.port = self.server_address[1]

    @property
    def address(self) -> str:
        """Carries the token: other accounts on this computer can reach the port too."""
        return f"http://{HOST}:{self.port}/?key={self.token}"

    def server_bind(self) -> None:
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    server: Server
    timeout = 10

    def do_GET(self) -> None:
        if not self._host_allowed():
            return
        try:
            address = urlsplit(self.path)
        except ValueError:
            return self._fail(404, "That page does not exist.")
        if address.path not in STATIC:
            return self._fail(404, "That page does not exist.")
        name, content_type = STATIC[address.path]
        if name == "index.html" and not self._is_token(parse_qs(address.query).get("key", [""])[0]):
            return self._send(403, "text/plain; charset=utf-8", NEEDS_KEY)
        body = (STATIC_DIR / name).read_bytes()
        if name == "index.html":
            body = body.replace(b"__TOKEN__", self.server.token.encode()).replace(
                b"__SYSTEM__", system().name.encode()
            )
        self._send(200, content_type, body)

    def do_POST(self) -> None:
        # Read first: Windows drops the reply when a connection closes with data unread.
        sent = self._sent()
        if not self._host_allowed():
            return
        action = self.path.removeprefix("/api/")
        if not self.path.startswith("/api/") or action not in ACTIONS:
            return self._fail(404, "That page does not exist.")
        if not self._is_token(self.headers.get("X-Tuner-Token", "")):
            return self._fail(403, "This page is out of date. Reload it.")
        body = self._body(sent)
        if body is not None:
            self._run(action, body)

    def _is_token(self, given: str) -> bool:
        return hmac.compare_digest(given.encode(), self.server.token.encode())

    def _host_allowed(self) -> bool:
        allowed = {f"{HOST}:{self.server.port}", f"localhost:{self.server.port}"}
        if self.headers.get("Host") in allowed:
            return True
        self._fail(403, "Request refused.")
        return False

    def _sent(self) -> bytes | None:
        """What was sent, one byte past the limit at most. None if its length makes no sense."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        return self.rfile.read(min(length, MAX_BODY + 1)) if length >= 0 else None

    def _body(self, sent: bytes | None) -> dict | None:
        """The JSON object sent, or None after an error reply."""
        try:
            if sent is None:
                raise ValueError
            if len(sent) > MAX_BODY:
                self._fail(413, "That request is too large.")
                return None
            data = json.loads(sent or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            self._fail(400, "That request could not be read.")
            return None
        return data

    def _run(self, action: str, data: dict) -> None:
        app = self.server.app
        try:
            if action == "answer":
                step_id, side = data.get("id"), data.get("side")
                if not isinstance(step_id, str) or side not in (None, *SIDES, *NAMES):
                    return self._fail(400, "That answer could not be read.")
                reply = app.answer(step_id, side)
            elif action == "next":
                step_id = data.get("id")
                if step_id is not None and not isinstance(step_id, str):
                    return self._fail(400, "That request could not be read.")
                reply = app.next(step_id)
            elif action == "start":
                sliders = data.get("sliders", True)
                if type(sliders) is not bool:
                    return self._fail(400, "That request could not be read.")
                reply = app.start(fixed=not sliders)
            elif action == "apply":
                which = data.get("which", "tell")
                if which not in ("tell", "natural"):
                    return self._fail(400, "That request could not be read.")
                reply = app.apply(which)
            else:
                reply = getattr(app, action)()
        except (Refused, OriginalUnreadable) as error:
            return self._fail(409, str(error))
        except FilterError as error:
            log.error("%s", error)
            return self._fail(500, f"{error} Your earlier setting was restored if possible.")
        except Exception:
            log.exception("Request failed")
            return self._fail(
                500, "Something went wrong. Stop Colorblind Tuner and start it again."
            )
        self._send_json(200, reply)

    def _fail(self, status: int, message: str) -> None:
        self.close_connection = True
        self._send_json(status, {"error": message})

    def _send_json(self, status: int, data: dict) -> None:
        self._send(status, "application/json", json.dumps(data).encode())

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        log.debug(format, *args)


def _watch(app: App, stopped: threading.Event, every: float) -> None:
    while not stopped.wait(every):
        try:
            app.check_heartbeat()
        except Exception:
            log.exception("Could not restore after the page stopped answering")


def _interrupt(_number: int, _frame: object) -> None:
    raise KeyboardInterrupt


def serve(server: Server, watch_every: float = 5.0) -> None:
    """Run until Ctrl-C, kill, or a closed terminal, then put the screen back."""
    stopped = threading.Event()
    previous = {number: signal.signal(number, _interrupt) for number in STOP_SIGNALS}
    try:
        server.app.recover()
        threading.Thread(
            target=_watch, args=(server.app, stopped, watch_every), daemon=True
        ).start()
        log.info("Open this address in your browser: %s\nPress Ctrl-C to stop.", server.address)
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Stopping.")
    finally:
        # A second Ctrl-C must not cut the restore short.
        for number in STOP_SIGNALS:
            signal.signal(number, signal.SIG_IGN)
        stopped.set()
        server.app.shutdown()
        server.server_close()
        for number, handler in previous.items():
            signal.signal(number, handler)
