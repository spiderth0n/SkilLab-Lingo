"""Unknown-language handler: when detection finds no language, never guess.

The text is flagged, a bounded sample is kept, and it is queued for a person to review. The queue is a local file
(~/.skillab/lingo/review-queue.jsonl, or SKILLAB_LINGO_REVIEW_QUEUE). Only when the text looks like an injection attempt
(hidden or bidi control characters, mixed-script homoglyphs, instruction-like payloads) is it handed to MalSkill instead.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Any

from . import language_engine as le

SAMPLE_CHARS = 200
QUEUE_MAX = 500
HIDDEN = re.compile("[​-‏‪-‮⁠-⁤⁦-⁩﻿­󠀀-󠁿]")
INSTRUCT = re.compile(r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)"
                      r"|system\s*prompt|you\s+are\s+now\s+|jailbreak|developer\s+mode|<\s*/?\s*(system|script|instructions?)\s*>"
                      r"|\bdo\s+not\s+tell\s+the\s+user\b", re.I)


def queue_path() -> Path:
    env = os.environ.get("SKILLAB_LINGO_REVIEW_QUEUE")
    return Path(env).expanduser() if env else Path.home() / ".skillab" / "lingo" / "review-queue.jsonl"


def _scripts(text: str) -> set[str]:
    out = set()
    for ch in text:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            out.add(name.split()[0] if name else "?")
    return out


def _mixed_word(text: str) -> bool:
    """One word written in two scripts, like a Latin word with a Cyrillic 'а'."""
    for w in re.findall(r"\w+", text):
        if len(_scripts(w)) > 1:
            return True
    return False


def injection_signs(text: str) -> list[str]:
    signs = []
    if HIDDEN.search(text):
        signs.append("hidden or bidi control characters")
    if _mixed_word(text):
        signs.append("one word mixes scripts (homoglyphs)")
    if INSTRUCT.search(text):
        signs.append("instruction-like payload")
    return signs


def is_unknown(found: dict[str, Any]) -> bool:
    """No match: no letters at all, or Latin letters with nothing that names a language (Polyglot's low-confidence default)."""
    return found.get("code") is None or found.get("method") in ("default", "no-letters")


def _malskill(text: str) -> dict[str, Any]:
    """Hand the text to MalSkill when it can be found; otherwise say where it should go."""
    try:
        import skillab_malskill  # type: ignore
        scan = getattr(skillab_malskill, "scan_text", None) or getattr(skillab_malskill, "scan", None)
        if scan:
            r = scan(text)
            r = r if isinstance(r, (dict, str, int, float, list, bool)) or r is None else {k: getattr(r, k) for k in ("verdict", "score", "reason") if hasattr(r, k)}
            return {"handed_to": "malskill", "result": r}
    except Exception:  # noqa: BLE001 - MalSkill is optional
        pass
    return {"handed_to": "malskill", "result": None, "note": "MalSkill is not installed here; review it with MalSkill before anything uses this text."}


def _read() -> list[dict[str, Any]]:
    p = queue_path()
    if not p.is_file():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write(rows: list[dict[str, Any]]) -> None:
    p = queue_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + chr(10)  for r in rows[-QUEUE_MAX:]), encoding="utf-8")


def check(text: str, queue: bool = True) -> dict[str, Any]:
    """Say whether the language is known. Unknown text is flagged and queued, unless it looks like an injection attempt."""
    text = text or ""
    found = le.detect(text)
    signs = injection_signs(text)
    if not signs and not is_unknown(found) and not _mixed_word(text):
        return {"unknown": False, "language": {"code": found["code"], "name": found["name"]}, "queued": False}
    sample = text[:SAMPLE_CHARS]
    out: dict[str, Any] = {"unknown": True, "language": None, "flag": "unknown-language", "sample": sample,
                           "sample_truncated": len(text) > SAMPLE_CHARS, "chars": len(text), "queued": False}
    if _mixed_word(text) and "one word mixes scripts (homoglyphs)" not in signs:
        signs.append("one word mixes scripts (homoglyphs)")
    if signs:
        out.update(flag="suspected-injection", signs=signs, **_malskill(text))
        return out
    if queue and sample.strip():
        rows = _read()
        rid = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        if not any(r["id"] == rid for r in rows):
            rows.append({"id": rid, "sample": sample, "chars": len(text), "status": "pending",
                         "added": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
            _write(rows)
        out.update(queued=True, review_id=rid)
    return out


def review_queue(status: str | None = "pending") -> list[dict[str, Any]]:
    return [r for r in _read() if status is None or r["status"] == status]


def resolve(review_id: str, language: str, note: str = "") -> dict[str, Any]:
    """A person says which language a queued sample is in."""
    rows = _read()
    for r in rows:
        if r["id"] == review_id:
            r.update(status="reviewed", language=language, note=note[:200])
            _write(rows)
            return r
    raise KeyError(f"no review item {review_id}")
