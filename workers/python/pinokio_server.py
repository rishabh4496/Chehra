"""Localhost-only Pinokio HTTP server bridging Chehra's built React UI to workers/python/worker.py's Service."""

from __future__ import annotations

import argparse
import hmac
import json
import mimetypes
import secrets
import signal
import sys
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIST_DIR = (ROOT / "apps" / "desktop" / "dist").resolve()
WORKERS_PY = Path(__file__).resolve().parent
if str(WORKERS_PY) not in sys.path:
    sys.path.insert(0, str(WORKERS_PY))

import project  # noqa: E402
import worker  # noqa: E402

MAX_RPC_BYTES = worker.MAX_FRAME


@contextmanager
def create_server(port: int = 0, home: Path | None = None, dist_dir: Path | None = None) -> Iterator[ThreadingHTTPServer]:
    dist = (dist_dir or DIST_DIR).resolve()
    if not (dist / "index.html").is_file():
        raise FileNotFoundError(f"Built UI missing at {dist}; run npm run build in apps/desktop first.")

    token = secrets.token_hex(32)
    service = project.Service(home=home)
    lock = threading.Lock()
    closing = False
    index_raw = (dist / "index.html").read_text(encoding="utf-8")
    bridge_tag = f'<script>window.__CHEHRA_BRIDGE_TOKEN__={json.dumps(token)};</script>'
    index_html = (index_raw.replace("</head>", f"{bridge_tag}</head>", 1) if "</head>" in index_raw else bridge_tag + index_raw).encode("utf-8")

    class ChehraPinokioHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:
            pass  # never log paths, tokens, or payloads

        def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            req_path = self.path.split("?", 1)[0].split("#", 1)[0]
            if req_path in ("/", "/index.html"):
                self._send_bytes(HTTPStatus.OK, index_html, "text/html; charset=utf-8")
                return
            if req_path == "/health":
                self._send_bytes(HTTPStatus.OK, b'{"ok":true}', "application/json; charset=utf-8")
                return

            rel = req_path.lstrip("/")
            if not rel or "\\" in rel or ":" in rel or ".." in rel.split("/"):
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found", "text/plain; charset=utf-8")
                return
            candidate = (dist / rel).resolve()
            try:
                candidate.relative_to(dist)
            except ValueError:
                self._send_bytes(HTTPStatus.FORBIDDEN, b"Forbidden", "text/plain; charset=utf-8")
                return
            if not candidate.is_file() or project.is_link(candidate):
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found", "text/plain; charset=utf-8")
                return
            ctype, _ = mimetypes.guess_type(str(candidate))
            self._send_bytes(HTTPStatus.OK, candidate.read_bytes(), ctype or "application/octet-stream")

        def do_POST(self) -> None:
            if self.path.split("?", 1)[0] != "/api/rpc":
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found", "text/plain; charset=utf-8")
                return
            hdr_tok = self.headers.get("X-Chehra-Bridge-Token") or ""
            if not hmac.compare_digest(hdr_tok, token):
                self._send_bytes(HTTPStatus.FORBIDDEN, b'{"ok":false,"code":"unauthorized","message":"Invalid bridge token."}', "application/json")
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self._send_bytes(HTTPStatus.BAD_REQUEST, b'{"ok":false,"code":"bad_request","message":"Invalid Content-Length."}', "application/json")
                return
            if not 0 < length <= MAX_RPC_BYTES:
                self._send_bytes(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, b'{"ok":false,"code":"too_large","message":"Payload exceeds limit."}', "application/json")
                return

            raw = self.rfile.read(length)
            try:
                def _reject_const(tok: str) -> None:
                    raise ValueError(f"non-finite JSON: {tok}")

                req = json.loads(raw.decode("utf-8"), object_pairs_hook=worker.unique_object, parse_constant=_reject_const)
                if not isinstance(req, dict):
                    raise ValueError("JSON root must be an object")
            except (UnicodeDecodeError, ValueError):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b'{"ok":false,"code":"bad_json","message":"Invalid JSON."}', "application/json")
                return

            cmd = req.get("cmd")
            if cmd == "check_protocol":
                self._send_bytes(HTTPStatus.OK, json.dumps({"version": worker.VERSION}).encode("utf-8"), "application/json")
                return
            if cmd == "shutdown":
                self._send_bytes(HTTPStatus.OK, b'{"ok":true}', "application/json")
                threading.Thread(target=server.shutdown, daemon=True).start()
                return
            if cmd != "project_request" or not isinstance(req.get("op"), str) or not isinstance(req.get("args", {}), dict):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b'{"ok":false,"code":"invalid_request","message":"Malformed RPC envelope."}', "application/json")
                return

            with lock:
                pending = None if closing else executor.submit(service.call, req["op"], req.get("args") or {})
            if pending is None:
                self._send_bytes(HTTPStatus.SERVICE_UNAVAILABLE, b'{"ok":false,"code":"shutdown","message":"Studio is stopping."}', "application/json")
                return
            try:
                reply = {"ok": True, "result": pending.result()}
            except project.ProjectError as exc:
                reply = {"ok": False, "code": exc.code, "message": exc.message, **exc.extra}
            except Exception:
                reply = {"ok": False, "code": "internal", "message": "Operation failed."}

            self._send_bytes(HTTPStatus.OK, json.dumps(reply, separators=(",", ":")).encode("utf-8"), "application/json")

    # SQLite requires one owning thread for the open project, including shutdown.
    with ThreadPoolExecutor(max_workers=1) as executor, ThreadingHTTPServer(("127.0.0.1", int(port)), ChehraPinokioHandler) as server:
        try:
            yield server
        finally:
            with lock:
                closing = True
            executor.submit(service.shutdown).result()


def main() -> int:
    parser = argparse.ArgumentParser(description="Chehra Pinokio HTTP server")
    parser.add_argument("--port", type=int, default=0, help="Port to bind on 127.0.0.1 (0 picks ephemeral)")
    args = parser.parse_args()

    with create_server(port=args.port) as server:
        def _stop(*_args) -> None:
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        print(f"Chehra Studio running at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
