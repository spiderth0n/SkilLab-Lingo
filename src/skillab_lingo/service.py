"""The same three calls for the HTTP API, the MCP server and the command line. Nothing is stored."""

from __future__ import annotations

from typing import Any

from . import interview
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
        return {**found, "supported": found["code"] in le.SUPPORTED, "next_options": ["Trim it: understand", "Translate it instead: Polyglot"]}

    @staticmethod
    def languages() -> dict[str, Any]:
        return {"supported": {c: le.language_name(c) for c in le.SUPPORTED}, "interview": {c: le.language_name(c) for c in interview.languages()},
                "polyglot": {c: v[0] for c, v in le.pg.LANGUAGES.items() if c not in le.SUPPORTED},
                "next_options": ["Trim a request: understand", "Turn it on in the Router: SKILLAB_LANGUAGE_ENGINE=on"]}
