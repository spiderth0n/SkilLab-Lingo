"""SkilLab-Lingo: the Language Engine. It understands and trims a request in the user's own language, without English in between."""

from __future__ import annotations

__version__ = "0.1.0"

from . import pack_builder
from .language_engine import (
    SUPPORTED,
    PartsMissing,
    active_packs,
    confirmation,
    detect,
    in_language,
    language_code,
    language_name,
    load_config,
    pack,
    reload_packs,
    search_words,
    supported_codes,
    understand,
)
from .pack_builder import build_batch, build_pack, pack_status, promote_pack, record_encounter
from .service import Service
from .unknown import check as unknown_check

__all__ = [
    "SUPPORTED",
    "PartsMissing",
    "Service",
    "__version__",
    "active_packs",
    "build_batch",
    "build_pack",
    "confirmation",
    "detect",
    "in_language",
    "language_code",
    "language_name",
    "load_config",
    "pack",
    "pack_builder",
    "pack_status",
    "promote_pack",
    "record_encounter",
    "reload_packs",
    "search_words",
    "supported_codes",
    "understand",
    "unknown_check",
]
