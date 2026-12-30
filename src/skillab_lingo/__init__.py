"""SkilLab-Lingo: the Language Engine. It understands and trims a request in the user's own language, without English in between."""

from __future__ import annotations

__version__ = "0.1.0"

from .language_engine import (
    SUPPORTED,
    PartsMissing,
    confirmation,
    detect,
    in_language,
    language_code,
    language_name,
    load_config,
    pack,
    search_words,
    understand,
)
from .service import Service
from .unknown import check as unknown_check

__all__ = ["SUPPORTED", "PartsMissing", "Service", "__version__", "confirmation", "detect", "in_language", "language_code", "language_name",
           "load_config", "pack", "search_words", "understand", "unknown_check"]
