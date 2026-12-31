"""skillab-lingo / lingo: understand, detect, languages, pack, config, serve, mcp."""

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

    pack_p = sub.add_parser("pack", help="auto language-pack builder: build, batch, status, registry, promote")
    pack_sub = pack_p.add_subparsers(dest="pack_cmd")
    pb = pack_sub.add_parser("build", help="build a language pack draft and gate activation on 100% QG")
    pb.add_argument("lang", help="ISO code or language name (e.g. gu, mr, Gujarati)")
    pb.add_argument("--sample", default="", help="optional user sample text (scrubbed, max 200 chars)")
    pb.add_argument("--no-qg", action="store_true", help="create draft only without running QG")
    pb.add_argument("--json", action="store_true")

    pbat = pack_sub.add_parser("batch", help="batch-build packs across multiple languages or encountered queue")
    pbat.add_argument("langs", nargs="*", help="language codes or names")
    pbat.add_argument("--from-queue", action="store_true", help="include encountered languages at or above threshold")
    pbat.add_argument("--no-qg", action="store_true", help="create drafts only without running QG")
    pbat.add_argument("--no-resume", action="store_true", help="rebuild even if already active")
    pbat.add_argument("--json", action="store_true")

    ps = pack_sub.add_parser("status", help="show status and QG scores for one or all language packs")
    ps.add_argument("lang", nargs="?", help="optional language code or name")
    ps.add_argument("--json", action="store_true")

    pr = pack_sub.add_parser("registry", help="browse the 430+ language catalog")
    pr.add_argument("--search", default=None, help="filter by code, name, or script")
    pr.add_argument("--limit", type=int, default=50)
    pr.add_argument("--json", action="store_true")

    pp = pack_sub.add_parser("promote", help="open promotion PRs for a 100%-QG active pack (never auto-merges)")
    pp.add_argument("lang", help="active language code or name")
    pp.add_argument("--dry-run", action="store_true", help="preview promotion plan without pushing or opening PRs")
    pp.add_argument("--json", action="store_true")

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
    except (ImportError, ValueError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _run(a: argparse.Namespace, ap: argparse.ArgumentParser) -> int:
    if not a.cmd:
        ap.print_help()
        _options(["Try it: skillab-lingo understand \"your request\"", "Build a pack: skillab-lingo pack build gu", "Use it from an agent: skillab-lingo mcp"])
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
    if a.cmd == "pack":
        return _run_pack(a, Service)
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
        _options(["POST /v1/understand", "GET /v1/packs/status", "Stop with Ctrl-C"])
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            srv.server_close()
    return 0


def _run_pack(a: argparse.Namespace, svc: Any) -> int:
    if not a.pack_cmd:
        res = svc.pack_status()
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if a.pack_cmd == "build":
        res = svc.pack_build(a.lang, sample=a.sample, run_qg=not a.no_qg)
        if a.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            qg = res.get("qg") or {}
            print(f"Pack: {res.get('name')} ({res.get('code')}) — status: {res.get('status')}")
            if qg:
                print(f"QG alone: {qg.get('alone_scores')} | chained: {qg.get('chained_scores')} | passed: {qg.get('passed')}")
            _options(res.get("next_options", []))
        return 0 if res.get("status") in ("active", "draft") else 1
    if a.pack_cmd == "batch":
        res = svc.pack_batch(languages=a.langs, from_queue=a.from_queue, run_qg=not a.no_qg, resume=not a.no_resume)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if a.pack_cmd == "status":
        res = svc.pack_status(a.lang)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if a.pack_cmd == "registry":
        res = svc.pack_registry(search=a.search, limit=a.limit)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if a.pack_cmd == "promote":
        res = svc.pack_promote(a.lang, dry_run=a.dry_run)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    return 0
