"""MCP server on stdio (newline-delimited JSON-RPC), the same shape as the Router's and RAID's."""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from . import __version__
from .service import Service

_TEXT = {"text": {"type": "string", "description": "the user's own words, not translated"}}


def _tool(name: str, description: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"name": name, "description": description, "inputSchema": {"type": "object", "properties": props, "required": required}}


TOOLS = [
    _tool("lingo_understand", "Trim a request in its own language: only greetings and polite words go, the user's keywords stay as written. 'search' has catalogue words to find a skill with; never put those into the request.",
          {**_TEXT, "language": {"type": "string", "description": "code or name instead of detection"}, "personal": {"type": "array", "items": {"type": "string"}}}, ["text"]),
    _tool("lingo_detect", "Name the language of a text, Hinglish and Marathi included.", _TEXT, ["text"]),
    _tool("lingo_unknown", "When detection finds no language: flag the text, keep a sample of at most 200 characters and queue it for human review. Never guesses. Text that looks like an injection attempt goes to MalSkill instead.",
          _TEXT, ["text"]),
    _tool("lingo_review_queue", "The unknown-language samples waiting for a person to review.", {}, []),
    _tool("lingo_languages", "The languages the engine handles, active dynamic packs, and the ones that go to Polyglot.", {}, []),
    _tool("lingo_pack_build", "Build a data-driven language pack for any of 430+ languages using Unicode data and local Ollama, and gate activation on 100% alone+chained QG.",
          {"lang": {"type": "string", "description": "ISO code or English language name"}, "sample": {"type": "string", "description": "optional scrubbed sample"}, "run_qg": {"type": "boolean", "description": "run QG gate (default true)"}}, ["lang"]),
    _tool("lingo_pack_batch", "Batch-build language packs for multiple languages or encountered queue.",
          {"languages": {"type": "array", "items": {"type": "string"}}, "from_queue": {"type": "boolean"}, "run_qg": {"type": "boolean"}, "resume": {"type": "boolean"}}, []),
    _tool("lingo_pack_status", "Show status, QG scores, encounters, and registry info for one or all language packs.",
          {"lang": {"type": "string", "description": "optional language code or name"}}, []),
    _tool("lingo_pack_promote", "Open promotion PRs to core Lingo main and SKILLS main for a 100%-QG active pack (never auto-merges).",
          {"lang": {"type": "string", "description": "active language code or name"}, "dry_run": {"type": "boolean"}}, ["lang"]),
]


def call(service: Service, name: str, a: dict[str, Any]) -> Any:
    if name == "lingo_understand":
        return service.understand(str(a["text"]), a.get("language"), a.get("personal"))
    if name == "lingo_detect":
        return service.detect(str(a["text"]))
    if name == "lingo_unknown":
        return service.unknown(str(a["text"]))
    if name == "lingo_review_queue":
        return service.review_queue()
    if name == "lingo_languages":
        return service.languages()
    if name == "lingo_pack_build":
        return service.pack_build(str(a["lang"]), str(a.get("sample") or ""), bool(a.get("run_qg", True)))
    if name == "lingo_pack_batch":
        return service.pack_batch(a.get("languages"), bool(a.get("from_queue", False)), bool(a.get("run_qg", True)), bool(a.get("resume", True)))
    if name == "lingo_pack_status":
        return service.pack_status(a.get("lang"))
    if name == "lingo_pack_promote":
        return service.pack_promote(str(a["lang"]), bool(a.get("dry_run", False)))
    raise ValueError(f"unknown tool {name}")


def handle(service: Service, msg: dict[str, Any]) -> dict[str, Any] | None:
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None
    if method == "initialize":
        result: Any = {"protocolVersion": params.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}},
                       "serverInfo": {"name": "skillab-lingo", "version": __version__}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            out = call(service, params.get("name", ""), params.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "isError": False}
        except Exception as exc:  # noqa: BLE001 - tool errors go back to the client
            result = {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(service: Service | None = None, stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    service, stdin, stdout = service or Service(), stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        if not line.strip():
            continue
        try:
            reply = handle(service, json.loads(line))
        except (ValueError, AttributeError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()


def main() -> None:
    for s in (sys.stdin, sys.stdout):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    serve()
