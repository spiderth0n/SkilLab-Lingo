"""The same three calls for the HTTP API, the MCP server and the command line. Nothing is stored."""

from __future__ import annotations

from typing import Any

from . import interview, unknown
from . import language_engine as le


class Service:
    @staticmethod
    def understand(text: str, language: str | None = None, personal: list[str] | None = None) -> dict[str, Any]:
        """The trimmed request, plus the catalogue words a router can search with ("search")."""
        res = le.understand(text, language, personal=personal)
        return {**res, "search": le.search_words(res)}

    @staticmethod
    def detect(text: str) -> dict[str, Any]:
        found = le.detect(text)
        return {**found, "supported": found["code"] in le.SUPPORTED and found["code"] not in le.UNSUPPORTED, "next_options": ["Trim it: understand", "Translate it instead: Polyglot"]}

    @staticmethod
    def languages() -> dict[str, Any]:
        return {"supported": {c: le.language_name(c) for c in le.SUPPORTED if c not in le.UNSUPPORTED}, "unsupported": {c: le.language_name(c) for c in le.UNSUPPORTED}, "interview": {c: le.language_name(c) for c in interview.languages()},
                "polyglot": {c: v[0] for c, v in le.pg.LANGUAGES.items() if c not in le.SUPPORTED},
                "next_options": ["Trim a request: understand", "Turn it on in the Router: SKILLAB_LANGUAGE_ENGINE=on"]}

    @staticmethod
    def unknown(text: str, queue: bool = True) -> dict[str, Any]:
        """Flag text whose language detection cannot name, and queue it for review unless it looks like an injection attempt."""
        return unknown.check(text, queue)

    @staticmethod
    def review_queue() -> dict[str, Any]:
        return {"pending": unknown.review_queue(), "queue_path": str(unknown.queue_path())}

    @staticmethod
    def resolve(review_id: str, language: str, note: str = "") -> dict[str, Any]:
        return unknown.resolve(review_id, language, note)
