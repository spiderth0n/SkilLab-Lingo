"""What SkilLab-RAID needs to hold its interview in another language: the lines, the rules and the "that is no fact about you" check.

RAID keeps its checklist, its confidence and its stopping rule. This module has the wordings of the same 28 topics in each
language (written by me, not reviewed by a native speaker) and makes RAID's English label rules work on native words, through
the same word list the Language Engine uses for the catalogue.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import language_engine as le

# a letter, or a mark that belongs to one. Python's \\w leaves out the vowel signs of Hindi, Tamil and Bengali.
LETTER = r"[\w\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0900-\u0963\u0970-\u0dff]"
CLAUSE = re.compile("[^.!?;,\n\u0964\u060c\u061f\u061b]+")
TOOLS = ("notebook", "ledger", "calendar", "calculator", "phone", "computer", "invoice", "receipt", "paper", "pencil", "pen", "email", "table", "map")
PLACEHOLDER = re.compile(r"\[(?:REDACTED|[A-Z]+_\d+)\]")


@lru_cache(maxsize=1)
def _data() -> dict[str, dict[str, Any]]:
    return json.loads((Path(__file__).with_name("interview.json")).read_text(encoding="utf-8"))


def languages() -> list[str]:
    return list(_data())


def _word(w: str, code: str, stem: bool, but: tuple[str, ...] = ()) -> str:
    head = "(?:[\u0648\u0641]?(?:\u0627\u0644|\u0644\u0644|\u0628\u0627\u0644)|[\u0648\u0641\u0628\u0644\u0643])?" if code == "ar" else ""
    skip = f"(?!(?:{'|'.join(map(re.escape, but))})(?!{LETTER}))" if but else ""
    return f"(?<!{LETTER}){head}{skip}{re.escape(w)}" + (LETTER + ("{0,8}" if code == "ta" else "{0,4}") if stem else "") + f"(?!{LETTER})"


@lru_cache(maxsize=256)
def words_for(concept: str, code: str) -> tuple[str, ...]:
    """Patterns for every native word of one catalogue concept, with its endings."""
    d = le.lexicon()[code]
    mine = set(d["concepts"].get(concept, ()))
    # a stem also begins other words: सूच(ना) and सूची, par(ar) and para. Those that are words of their own do not count.
    other = ({w for ws in d["concepts"].values() for w in ws} | set(d["function"])) - mine
    out = []
    for w in mine:
        cuts = [] if " " in w else le.stem(w, code)
        out += [_word(c, code, True, tuple(sorted(o for o in other if o.startswith(c)))) for c in cuts] or [_word(w, code, False)]
    return tuple(out)


def denies(text: str, clause: str) -> bool:
    """True when this clause of a native text says no, wishes for it or is about somebody else. English text: always False."""
    code = _code(text)
    if code not in _data():
        return False
    d = le.lexicon()[code]
    words = {le._norm(w["core"]) for w in le.skimmer.tokenize(clause)}
    no = {le._norm(w) for g in (d["negation"], d["others"], _data()[code]["unreal"], _data()[code]["they"]) for w in g}
    if code == "ar":        # "my brother" is one word: أخي, زوجتي
        words |= {re.sub("\u062a$", "\u0629", cut) for w in words if len(cut := re.sub("(?:\u064a|\u0647\u0627|\u0647\u0645|\u0647|\u0646\u0627)$", "", w)) > 1}
    if words & no:
        return True
    # Tamil and Bengali join "not" to the verb
    tail = {"ta": "(?:வில்லை|மாட்டேன்|மாட்டோம்|மல்|தில்லை|யாது)$", "bn": "(?:িনি|িনা|নি)$"}.get(code)
    return bool(tail) and any(re.search(tail, w) for w in words)


@lru_cache(maxsize=512)
def _code(text: str) -> str | None:
    return le.detect(text)["code"]


class Pack:
    """One language for one interview."""

    def __init__(self, code: str) -> None:
        if code not in _data():
            raise ValueError(f"no interview in {le.language_name(code)} yet; there is one in: " + ", ".join(le.language_name(c) for c in _data()))
        self.code, self.name, self.say = code, le.language_name(code), _data()[code]
        self.leads, self.follow_ups, self.conflict = tuple(self.say["leads"]), (self.say["follow"],), self.say["conflict"]

    def _is(self, group: str, text: str, whole: bool) -> bool:
        words = "|".join(re.escape(le._norm(w)) for w in sorted(self.say[group], key=len, reverse=True))
        t = le._norm(text).strip(" .!?,\u0964\u061f\u060c\"")
        return bool(re.fullmatch(words, t) if whole else re.search(f"(?<!{LETTER})(?:{words})(?!{LETTER})", t))

    def yes(self, text: str) -> bool:
        return self._is("yes", text, False)

    def no(self, text: str) -> bool:
        return self._is("no", text, False)

    def skip(self, text: str) -> bool:
        return self._is("skip", text, True)

    def stop(self, text: str) -> bool:
        return self._is("stop", text, True)

    def wordings(self, topic_id: str, english: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """(plain, anchored) for a topic. It quotes the person exactly where RAID's English wording does."""
        plain = self.say["topics"][topic_id]
        lead = {"quote": self.say["said"], "tool": self.say["tool"], "term": self.say["term"]}
        slots = dict.fromkeys(re.search(r"\{(\w+)\}", a).group(1) for a in english)
        return (plain,), tuple(f"{lead[s]} {plain}" for s in slots)

    def rules(self, english: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
        """RAID's label rules plus the native words of every concept an English rule accepts on its own."""
        out: dict[str, dict[str, str]] = {}
        for kind, rows in english.items():
            out[kind] = {}
            for label, rule in rows.items():
                own = [p for c in le.lexicon()[self.code]["concepts"] if re.search(rule, c, re.I) for p in words_for(c, self.code)]
                # the English half stays off in Spanish, where "red" (network) and "once" (eleven) are different words
                parts = own if self.code == "es" else [rule, *own]
                out[kind][label] = "|".join(parts) or r"(?!)"
        return out

    def tools(self, text: str) -> list[tuple[int, int]]:
        found = sorted({m.span() for c in TOOLS for p in words_for(c, self.code) for m in re.finditer(p, text, re.I)})
        return [s for i, s in enumerate(found) if not i or s[0] >= found[i - 1][1]]

    def quote(self, text: str) -> tuple[int, int] | None:
        """The first clause of 3 to 12 words the person says about themselves, or None."""
        for m in CLAUSE.finditer(text):
            s, e = m.start() + len(m[0]) - len(m[0].lstrip()), m.start() + len(m[0].rstrip())
            if 3 <= len(text[s:e].split()) <= 12 and '"' not in text[s:e] and not PLACEHOLDER.search(text[s:e]) and not denies(text, text[s:e]):
                return s, e
        return None


def pack(code: str) -> Pack:
    return Pack(code)


def structured(text: str) -> bool | None:
    """For style-twin capture: does a native prompt set things out (two "label:" lines, or a list)? None: not a native text."""
    if _code(text) not in le.SUPPORTED or _code(text) == "en":
        return None
    return len(re.findall(r"(?m)^\s*(?:[-*\u2022]\s*)?[^\s:]+(?: [^\s:]+){0,3}\s*:", text)) >= 2 or len(re.findall(r"(?m)^\s*(?:[-*\u2022]|\d+[.)])\s", text)) >= 2
