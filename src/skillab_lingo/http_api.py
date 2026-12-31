"""Small HTTP API on the standard library.

POST /v1/understand      {"text": "...", "language"?, "personal"?: [...]}
POST /v1/detect          {"text": "..."}
POST /v1/unknown         {"text": "..."}
POST /v1/packs/build     {"lang": "...", "sample"?: "...", "run_qg"?: true}
POST /v1/packs/batch     {"languages"?: [...], "from_queue"?: false, "run_qg"?: true, "resume"?: true}
POST /v1/packs/promote   {"lang": "...", "dry_run"?: false}
GET  /v1/packs/status    (?lang=...)
GET  /v1/packs/registry  (?search=...&limit=50)
GET  /v1/review-queue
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
from urllib.parse import parse_qs, urlparse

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

        def _json_body(self) -> dict[str, Any]:
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                raise ValueError("the request is too large")
            data = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(data, dict):
                raise ValueError("send a JSON object")
            return data

        def _body(self) -> dict[str, Any]:
            data = self._json_body()
            if not isinstance(data.get("text"), str):
                raise ValueError("send a JSON object with a text")
            return data

        def _handle(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            if path == "/healthz":
                return self._send(200, {"ok": True, "service": "skillab-lingo"})
            if key and not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {key}".encode()):
                return self._send(401, {"error": "missing or wrong key"})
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
                if self.command == "POST" and path == "/v1/packs/build":
                    b = self._json_body()
                    if not isinstance(b.get("lang"), str) or not b["lang"].strip():
                        raise ValueError("send a JSON object with a lang")
                    return self._send(200, service.pack_build(b["lang"], str(b.get("sample") or ""), bool(b.get("run_qg", True))))
                if self.command == "POST" and path == "/v1/packs/batch":
                    b = self._json_body()
                    return self._send(200, service.pack_batch(b.get("languages"), bool(b.get("from_queue", False)), bool(b.get("run_qg", True)), bool(b.get("resume", True))))
                if self.command == "POST" and path == "/v1/packs/promote":
                    b = self._json_body()
                    if not isinstance(b.get("lang"), str) or not b["lang"].strip():
                        raise ValueError("send a JSON object with a lang")
                    return self._send(200, service.pack_promote(b["lang"], bool(b.get("dry_run", False))))
                if self.command == "GET" and path == "/v1/packs/status":
                    lang = (qs.get("lang") or [None])[0]
                    return self._send(200, service.pack_status(lang))
                if self.command == "GET" and path == "/v1/packs/registry":
                    search = (qs.get("search") or [None])[0]
                    limit = int((qs.get("limit") or ["50"])[0])
                    return self._send(200, service.pack_registry(search=search, limit=limit))
                if self.command == "GET" and path == "/v1/review-queue":
                    return self._send(200, service.review_queue())
                if self.command == "GET" and path == "/v1/languages":
                    return self._send(200, service.languages())
                return self._send(404, {"error": "no such address", "next_options": ["POST /v1/understand", "GET /v1/packs/status", "GET /v1/languages"]})
            except (ValueError, TypeError, AttributeError, RuntimeError) as exc:
                return self._send(400, {"error": str(exc)})

        do_GET = do_POST = _handle  # noqa: N815

    return ThreadingHTTPServer((host, port), Handler)
