"""skillab-lingo: understand, detect, languages, config, serve, mcp."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any


def _options(items: list[str]) -> None:
    print("\nNext options:")
    for i, o in enumerate(items, 1):
        print(f"  {i}. {o}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="skillab-lingo", description="Understand and trim a request in the user's own language.")
    sub = ap.add_subparsers(dest="cmd")
    for name, text in (("understand", "trim a request and show what it is about"), ("detect", "only name the language")):
        p = sub.add_parser(name, help=text)
        p.add_argument("text", nargs="*", help="the request (or read from stdin)")
        p.add_argument("--json", action="store_true")
        if name == "understand":
            p.add_argument("--language", help="language code or name instead of detection")
    p = sub.add_parser("unknown", help="flag text whose language is not found and queue it for review")
    p.add_argument("text", nargs="*")
    sub.add_parser("review-queue", help="unknown-language samples waiting for review")
    p = sub.add_parser("review", help="say which language a queued sample is in")
    p.add_argument("review_id")
    p.add_argument("language")
    sub.add_parser("languages", help="which languages it handles, and which go to Polyglot")
    sub.add_parser("config", help="whether it is on, and where its config file is")
    p = sub.add_parser("serve", help="HTTP API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8792)
    sub.add_parser("mcp", help="MCP server on stdio")
    a = ap.parse_args(argv)
    for s in (sys.stdin, sys.stdout):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    try:
        return _run(a, ap)
    except (ImportError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _run(a: argparse.Namespace, ap: argparse.ArgumentParser) -> int:
    if not a.cmd:
        ap.print_help()
        _options(["Try it: skillab-lingo understand \"your request\"", "See the languages: skillab-lingo languages", "Use it from an agent: skillab-lingo mcp"])
        return 0
    from . import language_engine as le
    from .service import Service

    if a.cmd in ("understand", "detect"):
        text = " ".join(a.text) if a.text else sys.stdin.read()
        res: dict[str, Any] = Service.understand(text, a.language) if a.cmd == "understand" else Service.detect(text)
        if a.json or a.cmd == "detect":
            print(json.dumps(res, indent=2, ensure_ascii=False))
        elif not res["ok"] or not res["language"]["code"]:
            print(res["note"])
        else:
            print(f"Language: {res['language']['name']}\n{res['confirmation'] or res['trimmed']}\nLeft out: {', '.join(res['removed']) or 'nothing'}")
            print(f"Your keywords: {', '.join(k['text'] for k in res['keywords'])}")
            _options(res["next_options"])
        return 0 if a.cmd == "detect" or res["ok"] else 1
    if a.cmd == "unknown":
        print(json.dumps(Service.unknown(" ".join(a.text) if a.text else sys.stdin.read()), indent=2, ensure_ascii=False))
    elif a.cmd == "review-queue":
        print(json.dumps(Service.review_queue(), indent=2, ensure_ascii=False))
    elif a.cmd == "review":
        print(json.dumps(Service.resolve(a.review_id, a.language), indent=2, ensure_ascii=False))
    elif a.cmd == "languages":
        print(json.dumps(Service.languages(), indent=2, ensure_ascii=False))
    elif a.cmd == "config":
        print(json.dumps({**le.load_config(), "config_path": str(le.config_path())}, indent=2, ensure_ascii=False))
    elif a.cmd == "mcp":
        from .mcp_server import serve
        serve()
    elif a.cmd == "serve":
        from .http_api import make_server
        srv = make_server(Service(), a.host, a.port)
        print(f"SkilLab-Lingo on http://{a.host}:{srv.server_address[1]}")
        _options(["POST /v1/understand", "GET /v1/languages", "Stop with Ctrl-C"])
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            srv.server_close()
    return 0
