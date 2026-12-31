"""The same calls for the HTTP API, the MCP server and the command line."""

from __future__ import annotations

from typing import Any

from . import interview, pack_builder, unknown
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
        active = le.supported_codes()
        return {**found, "supported": found["code"] in active and found["code"] not in le.UNSUPPORTED, "next_options": ["Trim it: understand", "Translate it instead: Polyglot"]}

    @staticmethod
    def languages() -> dict[str, Any]:
        active = le.supported_codes()
        return {
            "supported": {c: le.language_name(c) for c in active if c not in le.UNSUPPORTED},
            "unsupported": {c: le.language_name(c) for c in le.UNSUPPORTED},
            "active_packs": sorted(le.active_packs().keys()),
            "catalog_languages": pack_builder.language_registry()["language_count"],
            "interview": {c: le.language_name(c) for c in interview.languages()},
            "polyglot": {c: v[0] for c, v in le.pg.LANGUAGES.items() if c not in active},
            "next_options": ["Trim a request: understand", "Build a new language pack: lingo pack build <lang>", "Turn it on in the Router: SKILLAB_LANGUAGE_ENGINE=on"],
        }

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

    @staticmethod
    def pack_record(text: str, language: str | None = None, threshold: int | None = None) -> dict[str, Any]:
        return pack_builder.record_encounter(text, language=language, threshold=threshold)

    @staticmethod
    def pack_build(lang: str, sample: str = "", run_qg: bool = True) -> dict[str, Any]:
        return pack_builder.build_pack(lang, sample=sample, run_qg=run_qg)

    @staticmethod
    def pack_batch(languages: list[str] | None = None, from_queue: bool = False, run_qg: bool = True, resume: bool = True) -> dict[str, Any]:
        return pack_builder.build_batch(languages=languages, from_queue=from_queue, run_qg=run_qg, resume=resume)

    @staticmethod
    def pack_status(lang: str | None = None) -> dict[str, Any]:
        return pack_builder.pack_status(lang)

    @staticmethod
    def pack_registry(search: str | None = None, limit: int = 50) -> dict[str, Any]:
        return pack_builder.registry_summary(search=search, limit=limit)

    @staticmethod
    def pack_promote(lang: str, dry_run: bool = False) -> dict[str, Any]:
        return pack_builder.promote_pack(lang, dry_run=dry_run)
