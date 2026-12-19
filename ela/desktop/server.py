"""Local HTTP + SSE server that feeds the desktop web UI.

Pyloid hosts the webview; the page talks to Python over a token-guarded
loopback API. SSE pushes transcript blocks, status and approval requests;
ordinary JSON endpoints handle actions and queries.
"""

from __future__ import annotations

import hmac
import json
import queue
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .bridge import DesktopBridge

WEB_DIR = Path(__file__).resolve().parent / "web"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}

MAX_BODY_BYTES = 2 * 1024 * 1024


class DesktopHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        bridge: DesktopBridge,
        token: str,
        web_dir: Path,
    ):
        super().__init__(address, DesktopRequestHandler)
        self.bridge = bridge
        self.token = token
        self.web_dir = web_dir

    @property
    def url(self) -> str:
        host, port = self.server_address[0], self.server_address[1]
        return f"http://{host}:{port}/?token={self.token}"


class DesktopRequestHandler(BaseHTTPRequestHandler):
    server_version = "ElaDesktop/0.1"
    protocol_version = "HTTP/1.1"
    server: DesktopHTTPServer

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    # -- plumbing ------------------------------------------------------------
    def _parse(self):
        parsed = urlsplit(self.path)
        return unquote(parsed.path), parse_qs(parsed.query)

    def _authorized(self, query: dict[str, list[str]]) -> bool:
        supplied = self.headers.get("X-ELA-Token") or ""
        if not supplied:
            values = query.get("token") or []
            supplied = values[0] if values else ""
        return hmac.compare_digest(supplied, self.server.token)

    def _send_json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _send_error_json(self, message: str, status: int = 400) -> None:
        self._send_json({"ok": False, "error": message}, status=status)

    def _read_json(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            self._send_error_json("request body too large", status=413)
            return None
        try:
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8") or "{}")
        except (OSError, ValueError):
            self._send_error_json("invalid JSON body")
            return None
        if not isinstance(data, dict):
            self._send_error_json("JSON body must be an object")
            return None
        return data

    def _serve_static(self, path: str) -> bool:
        if path in ("/", "/index.html"):
            name = "index.html"
        elif path.startswith("/static/"):
            name = path[len("/static/"):]
        elif path == "/favicon.ico":
            name = "favicon.svg"
        else:
            return False
        if not name or Path(name).name != name:
            return False
        target = self.server.web_dir / name
        if not target.is_file():
            return False
        try:
            body = target.read_bytes()
        except OSError:
            return False
        ctype = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        return True

    # -- GET -----------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        path, query = self._parse()
        if path.startswith("/api/"):
            if not self._authorized(query):
                self._send_error_json("unauthorized", status=401)
                return
            try:
                self._handle_get_api(path, query)
            except Exception as exc:  # keep the server alive
                self._send_error_json(f"{type(exc).__name__}: {exc}", status=500)
            return
        if self._serve_static(path):
            return
        self._send_error_json("not found", status=404)

    def _handle_get_api(self, path: str, query: dict[str, list[str]]) -> None:
        bridge = self.server.bridge
        if path == "/api/state":
            self._send_json(bridge.snapshot())
        elif path == "/api/sessions":
            self._send_json(bridge.get_sessions())
        elif path == "/api/stats":
            range_key = (query.get("range") or ["all"])[0]
            self._send_json(bridge.get_stats(range_key))
        elif path == "/api/search":
            self._send_json(bridge.search((query.get("q") or [""])[0]))
        elif path == "/api/archive":
            self._send_json(bridge.list_archive())
        elif path == "/api/models":
            self._send_json(bridge.list_models())
        elif path == "/api/files":
            self._send_json(bridge.list_artifacts())
        elif path == "/api/file":
            self._send_json(bridge.read_file((query.get("path") or [""])[0]))
        elif path == "/api/context":
            self._send_json(bridge.context_breakdown())
        elif path == "/api/logins":
            self._send_json(bridge.list_logins())
        elif path == "/api/events":
            self._serve_events()
        else:
            self._send_error_json("unknown endpoint", status=404)

    def _write_event(self, event: str, data) -> None:
        payload = json.dumps(data, ensure_ascii=False, default=str)
        frame = f"event: {event}\ndata: {payload}\n\n"
        self.wfile.write(frame.encode("utf-8"))
        self.wfile.flush()

    def _serve_events(self) -> None:
        subscriber, snapshot = self.server.bridge.subscribe_with_snapshot()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            self._write_event("state", snapshot)
            while True:
                try:
                    item = subscriber.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                if item is None:
                    break
                self._write_event(item["event"], item["data"])
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError, ValueError):
            pass
        finally:
            self.server.bridge.unsubscribe(subscriber)
            self.close_connection = True

    # -- POST ----------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        path, query = self._parse()
        if not self._authorized(query):
            self._send_error_json("unauthorized", status=401)
            return
        data = self._read_json()
        if data is None:
            return
        try:
            result = self._handle_post_api(path, data)
        except Exception as exc:
            self._send_error_json(f"{type(exc).__name__}: {exc}", status=500)
            return
        self._send_json(result)

    def _handle_post_api(self, path: str, data: dict) -> dict:
        bridge = self.server.bridge
        if path == "/api/send":
            return bridge.send_message(data.get("text", ""))
        if path == "/api/cancel":
            return bridge.cancel()
        if path == "/api/new":
            return bridge.new_session()
        if path == "/api/open":
            return bridge.open_session(data.get("id", ""))
        if path == "/api/preset":
            return bridge.set_preset(data.get("preset", ""))
        if path == "/api/permission":
            return bridge.set_permission(data.get("mode", ""))
        if path == "/api/effort":
            ultracode = data.get("ultracode") if "ultracode" in data else None
            return bridge.set_effort(data.get("effort"), ultracode)
        if path == "/api/model":
            return bridge.change_model(
                data.get("model", ""), bool(data.get("persist", True))
            )
        if path == "/api/models":
            return bridge.list_models()
        if path == "/api/login":
            return bridge.login(
                data.get("base_url", ""),
                data.get("api_key", ""),
                data.get("label", ""),
            )
        if path == "/api/approval":
            return bridge.respond_approval(data.get("id", ""), bool(data.get("allow")))
        if path == "/api/askuser":
            return bridge.respond_askuser(data.get("id", ""), data.get("answer", ""))
        if path == "/api/workspace":
            return bridge.set_workspace(data.get("path", ""))
        if path == "/api/cot":
            return bridge.set_show_reasoning(bool(data.get("enabled")))
        if path == "/api/preferences":
            return bridge.set_preferences(data)
        if path == "/api/logins/use":
            return bridge.use_login(data.get("id", ""))
        if path == "/api/logins/delete":
            return bridge.delete_login(data.get("id", ""))
        if path == "/api/logins/save_current":
            return bridge.save_current_login(data.get("label", ""))
        if path == "/api/archive":
            return bridge.archive_session(data.get("id", ""))
        if path == "/api/restore":
            return bridge.restore_session(data.get("id", ""))
        if path == "/api/delete":
            return bridge.delete_session(data.get("id", ""))
        if path == "/api/archive/delete":
            return bridge.delete_archived(data.get("ids"))
        if path == "/api/terminal":
            return bridge.run_terminal(data.get("command", ""), data.get("timeout"))
        if path == "/api/terminal/cancel":
            return bridge.cancel_terminal()
        return {"ok": False, "error": f"unknown endpoint: {path}"}


def start_server(
    bridge: DesktopBridge,
    host: str = "127.0.0.1",
    port: int = 0,
    web_dir: Path | None = None,
) -> DesktopHTTPServer:
    token = secrets.token_urlsafe(18)
    server = DesktopHTTPServer(
        (host, int(port)), bridge, token, web_dir or WEB_DIR
    )
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.2},
        name="ela-desktop-http",
        daemon=True,
    )
    thread.start()
    server.thread = thread  # type: ignore[attr-defined]
    return server


def stop_server(server: DesktopHTTPServer) -> None:
    try:
        server.bridge.close()
    except Exception:
        pass
    try:
        server.shutdown()
    except Exception:
        pass
    try:
        server.server_close()
    except Exception:
        pass
