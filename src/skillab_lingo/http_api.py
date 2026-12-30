"""Small HTTP API on the standard library.

POST /v1/understand   {"text": "...", "language"?, "personal"?: [...]}
POST /v1/detect       {"text": "..."}
GET  /v1/languages
GET  /healthz

It listens on 127.0.0.1. For any other address SKILLAB_LINGO_KEY must be set, and callers send it as a Bearer token.
"""

from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .service import Service

MAX_BODY = 1_000_000
LOCAL = ("127.0.0.1", "localhost", "::1")


def make_server(service: Service, host: str = "127.0.0.1", port: int = 8792) -> ThreadingHTTPServer:
    key = os.environ.get("SKILLAB_LINGO_KEY", "")
    if host not in LOCAL and not key:
        raise ValueError("set SKILLAB_LINGO_KEY before listening on anything but this machine")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # requests never reach a log
            return

        def _send(self, code: int, data: Any) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict[str, Any]:
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                raise ValueError("the request is too large")
            data = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(data, dict) or not isinstance(data.get("text"), str):
                raise ValueError("send a JSON object with a text")
            return data

        def _handle(self) -> None:
            path = self.path.split("?")[0]
            if path == "/healthz":
                return self._send(200, {"ok": True, "service": "skillab-lingo"})
            if key and not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {key}".encode()):
                return self._send(401, {"error": "missing or wrong key"})
            # A web page can post plain text to localhost without asking; JSON makes the browser ask first.
            if self.command == "POST" and "application/json" not in self.headers.get("Content-Type", ""):
                return self._send(415, {"error": "send application/json"})
            try:
                if self.command == "POST" and path == "/v1/understand":
                    b = self._body()
                    return self._send(200, service.understand(b["text"], b.get("language"), b.get("personal")))
                if self.command == "POST" and path == "/v1/detect":
                    return self._send(200, service.detect(self._body()["text"]))
                if self.command == "POST" and path == "/v1/unknown":
                    return self._send(200, service.unknown(self._body()["text"]))
                if self.command == "GET" and path == "/v1/review-queue":
                    return self._send(200, service.review_queue())
                if self.command == "GET" and path == "/v1/languages":
                    return self._send(200, service.languages())
                return self._send(404, {"error": "no such address", "next_options": ["POST /v1/understand", "GET /v1/languages"]})
            except (ValueError, TypeError, AttributeError) as exc:
                return self._send(400, {"error": str(exc)})

        do_GET = do_POST = _handle  # noqa: N815

    return ThreadingHTTPServer((host, port), Handler)
