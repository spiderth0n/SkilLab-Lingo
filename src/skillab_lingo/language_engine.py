#!/usr/bin/env python3
"""Language Engine: understand and trim a request in the user's own language, without turning it into English.

It detects the language (Polyglot's rules, plus Hindi in Latin letters), removes only greetings and polite words with
Skimmer's own trimmer, and keeps every other word as the user wrote it. For the skill catalogue, which is written in
English, it looks single words up in a word list built from Wiktionary (lexicon.json). Those lookup words only find a
skill: they are never put into the request. Standard library only, offline, deterministic.

    python language_engine.py understand "कृपया मुझे एक नए ग्राहक के लिए ईमेल लिखने में मदद करें। धन्यवाद!"
    python language_engine.py detect "mera Python function check karo"
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import inspect
import json
import os
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

try:
    from . import translit
except ImportError:      # run as a script, as the skill does
    import translit

HINT = ("The Language Engine uses Polyglot's language detection and Skimmer's trimmer. Install SkilLab-Router, or set SKILLAB_SKILLS_PATH "
        "to a checkout of https://github.com/spiderth0n/SkilLab-SKILLS (branch SkilLab-SKILLS-V1).")


class PartsMissing(ImportError):
    pass


def _parts() -> tuple[Any, Any]:
    """Polyglot and Skimmer from where they already live. There is no copy of either here.

    The SkilLab-SKILLS checkout this file is in, an installed SkilLab-Router, then $SKILLAB_SKILLS_PATH or a checkout next to this one.
    """
    here = Path(__file__).resolve()
    near = [Path(os.environ["SKILLAB_SKILLS_PATH"]).expanduser()] if os.environ.get("SKILLAB_SKILLS_PATH") else []
    if len(here.parents) > 3:
        near += [here.parents[3] / n for n in ("skills", "SKILLS", "SkilLab-SKILLS")]
    inside = [here.parents[5]] if len(here.parents) > 5 and here.parent.name == "scripts" else []
    for root in [*inside, None, *near]:
        try:
            if root is None:
                found = [importlib.import_module("skillab_router." + n) for n in ("polyglot", "skimmer")]
            else:
                found = [_file(root / "skills" / rel) for rel in ("handy/productivity/polyglot/scripts/polyglot.py", "sentinel/meta/skimmer/scripts/skimmer.py")]
        except (ImportError, OSError):
            continue
        if "pack" in inspect.signature(found[1].skim).parameters:      # an older Skimmer only knows English
            return found[0], found[1]
    raise PartsMissing(HINT)


def _file(path: Path) -> Any:
    if not path.is_file():
        raise OSError(path)
    spec = importlib.util.spec_from_file_location("skillab_part_" + path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod



pg, skimmer = _parts()

HINGLISH = "hi-Latn"
# Languages that scored 100 in the Quality Gate. Any other language goes to Polyglot. Chinese has a word list too but did not
# reach 100, so it only runs when the caller names it.
SUPPORTED = ("en", "hi", HINGLISH, "es", "ta", "bn", "ar")
# Recognized, but not routed natively until they pass the Quality Gate: the word lists and the transliteration stay, routing goes to Polyglot.
UNSUPPORTED = (HINGLISH,)
EXTRA = {HINGLISH: ("Hinglish", "Latin", "Yeh prompt istemal kiya jayega:")}     # Polyglot's Hindi line in Latin letters
SPACELESS = ("zh",)
VERB_END = {"hi": ("ना",), HINGLISH: ("na",), "es": ("ar", "er", "ir"), "bn": ("ানো", "ান", "া")}
AR_HEAD = re.compile("^(?:[وف]?(?:ال|لل|بال|كال)|[وفبلك](?=....)|[اأيتن](?=...$))")
LATIN_RUN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_+#./-]*")
SAME = {"customer": "client"}        # one native word, two catalogue words
ON, OFF = ("1", "on", "true", "yes"), ("0", "off", "false", "no")
NEXT = ["Run this request", "Change the trimmed request first", "Use Polyglot and work in English instead"]


def config_path() -> Path:
    env = os.environ.get("SKILLAB_LANGUAGE_ENGINE_CONFIG")
    return Path(env).expanduser() if env else Path.home() / ".skillab" / "language-engine.json"


def load_config() -> dict[str, Any]:
    """Off by default. The config file first, then SKILLAB_LANGUAGE_ENGINE=on|off."""
    cfg: dict[str, Any] = {"enabled": False, "language": "auto", "show_confirmation": True}
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in cfg})
    except (OSError, ValueError):
        pass
    env = os.environ.get("SKILLAB_LANGUAGE_ENGINE", "").strip().lower()
    if env in ON + OFF:
        cfg["enabled"] = env in ON
    return cfg



@lru_cache(maxsize=1)
def active_packs() -> dict[str, dict[str, Any]]:
    """Load dynamically built, 100%-QG-passing active packs from bundled dir and state dir."""
    out: dict[str, dict[str, Any]] = {}
    here = Path(__file__).resolve().parent / "packs" / "active"
    env = os.environ.get("SKILLAB_LINGO_PACKS_DIR")
    user_dir = (Path(env).expanduser() if env else Path.home() / ".skillab" / "lingo-packs") / "active"
    for folder in (here, user_dir):
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("status") == "active" and (data.get("qg") or {}).get("passed") and data.get("code"):
                    out[str(data["code"])] = data
            except (OSError, ValueError):
                continue
    return out


def reload_packs() -> None:
    """Clear pack and lexicon caches after a pack is activated or quarantined."""
    active_packs.cache_clear()
    lexicon.cache_clear()
    _index.cache_clear()
    _vocab.cache_clear()


def supported_codes() -> tuple[str, ...]:
    """Built-in supported codes plus any dynamically activated 100%-QG language packs."""
    return tuple(dict.fromkeys([*SUPPORTED, *active_packs().keys()]))


def language_code(value: str | None) -> str | None:
    """Polyglot's codes and names, plus hi-Latn/Hinglish and active dynamic packs."""
    low = (value or "").strip().lower()
    if low in ("hi-latn", "hinglish"):
        return HINGLISH
    for code, pdata in active_packs().items():
        if low in (code.lower(), str(pdata.get("name", "")).lower()):
            return code
    return pg.language_code(value)


def language_name(code: str) -> str:
    if code in EXTRA:
        return EXTRA[code][0]
    if code in active_packs():
        return str(active_packs()[code].get("name", code))
    return pg.language_name(code)


def confirmation(code: str, prompt: str) -> str:
    if code in EXTRA:
        return f"{EXTRA[code][2]} {prompt}"
    if code in active_packs() and active_packs()[code].get("confirmation"):
        return f"{active_packs()[code]['confirmation']} {prompt}"
    return pg.confirmation(code, prompt)


@lru_cache(maxsize=1)
def lexicon() -> dict[str, dict[str, Any]]:
    here = Path(__file__).resolve().parent
    langs = dict(json.loads((here / "lexicon.json").read_text(encoding="utf-8"))["languages"])
    for code, pdata in active_packs().items():
        if code not in langs:
            langs[code] = {
                "concepts": pdata.get("concepts", {}),
                "polite": pdata.get("polite", []),
                "negation": pdata.get("negation", []),
                "function": pdata.get("function", []),
                "others": pdata.get("others", []),
                "markers": pdata.get("detection_markers", []),
            }
    return langs


def _norm(word: str) -> str:
    w = unicodedata.normalize("NFC", word).lower().replace("\u2019", "'")
    if re.search("[\u0600-\u06ff]", w):
        return re.sub("[إآ]", "أ", re.sub("[\u064b-\u0652\u0670\u0640]", "", w))
    if re.search("[a-z]", w):       # función and funciones share a stem only without the accent
        return "".join(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) != "Mn")
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", w).replace("\u093c", ""))       # ज़ and ज are typed for the same word


ARABIC_WORDS = {"من", "في", "على", "إلى", "الى", "هذا", "هذه", "التي", "الذي", "مع", "عن", "أن", "لا", "ما", "هل", "ثم", "كان", "هو", "هي",
                "من فضلك", "شكرا", "مرحبا", "اكتب", "رسالة"}
PERSIAN_URDU = re.compile("[پچژگٹڈڑںےھہ]")      # letters Persian or Urdu use and Arabic does not
PERSIAN_URDU_WORDS = {"این", "است", "را", "برای", "که", "می", "یک", "با", "از", "به", "کنید", "کن", "های", "لطفا",
                      "ہے", "ہیں", "کا", "کی", "کے", "کو", "میں", "اور", "یہ", "وہ", "کیا", "نہیں", "براہ", "کرم", "کر", "کریں"}


def arabic_despite_letters(text: str) -> bool:
    """ک and ی are the Persian and Urdu shapes of Arabic ك and ي, and Arabic keyboards and fonts use them too.
    Text with those two letters but no letter or word that only Persian or Urdu uses, and with Arabic words, is Arabic."""
    if PERSIAN_URDU.search(text):
        return False
    words = set(re.findall(r"[^\s,.!?।\"'()]+", unicodedata.normalize("NFC", text)))
    if words & PERSIAN_URDU_WORDS:
        return False
    return bool(words & ARABIC_WORDS) or any(w.startswith("ال") for w in words)


MARATHI_LETTER = re.compile("\u0933")
MARATHI_WORDS = {"आहे", "आहेत", "माझ्या", "माझा", "माझी", "तुमच्या", "तुमचा", "तुमची", "लिहा", "करा", "पाठवा", "तपासा",
                 "आभार", "तुम्ही", "आम्ही", "नाही", "नाहीत", "होते", "होता", "होती", "कसे", "कसा", "कशी", "माहिती", "नवीन"}
MARATHI_SUFFIXES = ("साठी", "मध्ये", "बद्दल", "पर्यंत", "कडून")
HINDI_WORDS = {"है", "हैं", "मुझे", "मेरा", "मेरी", "मेरे", "करें", "लिखें", "हूँ", "था", "थी", "थे", "नहीं", "लिए", "आपका", "बताएं", "दीजिए"}


def marathi_in_devanagari(text: str) -> bool:
    """Distinguish Marathi from Hindi in Devanagari using ळ and Marathi-exclusive markers/postpositions."""
    if MARATHI_LETTER.search(text):
        return True
    words = set(re.findall(r"[^\s,.!?।\"'()]+", unicodedata.normalize("NFC", text)))
    if words & HINDI_WORDS:
        return False
    mr_hits = len(words & MARATHI_WORDS)
    suf_hits = sum(1 for w in words if len(w) > 4 and w.endswith(MARATHI_SUFFIXES))
    return mr_hits >= 1 or suf_hits >= 1


def detect(text: str) -> dict[str, Any]:
    found = pg.detect(text)
    if found["code"] in ("fa", "ur") and arabic_despite_letters(text):
        return {**found, "code": "ar", "name": "Arabic", "method": "arabic-letters"}
    if found["code"] == "hi" and marathi_in_devanagari(text):
        return {**found, "code": "mr", "name": "Marathi", "method": "devanagari-marathi"}
    if found["script"] != "Latin":
        return found
    if translit.romanized_bengali(text):
        return {"code": "bn", "name": "Bengali", "script": "Latin", "confidence": 0.8, "method": "romanized"}
    words = re.findall(r"[^\W\d_]+", pg._strip(text).lower())
    marks = set(lexicon()[HINGLISH]["markers"])
    hits = [w for w in words if w in marks]
    own = [w for w in hits if w not in pg._DF]      # a word no other language on Polyglot's lists uses
    if len(hits) >= 2 and own and len(hits) / len(words) >= 0.2:
        return {"code": HINGLISH, "name": "Hinglish", "script": "Latin", "confidence": round(min(0.99, 0.5 + len(hits) / len(words)), 2), "method": "words"}
    return found


# ---------------------------------------------------------------------------------------------- one language's rules
@lru_cache(maxsize=16)
def _index(code: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(whole word or phrase -> concepts, stem -> concepts)."""
    whole: dict[str, list[str]] = {}
    stems: dict[str, list[str]] = {}
    for concept, words in lexicon().get(code, {}).get("concepts", {}).items():
        for w in words:
            n = _norm(w)
            whole.setdefault(n, []).append(concept)
            if " " in n or code in SPACELESS:
                continue
            for s in stem(n, code):
                stems.setdefault(s, []).append(concept)
    return whole, stems


def stem(word: str, code: str) -> list[str]:
    """What stays of a word when an ending is added, in each form it can take. Empty when too little is left to be sure."""
    _ends = tuple(VERB_END.get(code, ())) or tuple(active_packs().get(code, {}).get("verb_endings", ()))
    s = next((word[: -len(_norm(e))] for e in _ends if word.endswith(_norm(e))), word)
    if code == "es" and s == word and len(word) >= 5:
        s = word.rstrip("aeos") if len(word.rstrip("aeos")) >= 4 else word
    out = [s]
    if code == "ta":        # the vowel killer goes: வாடிக்கையாளர், வாடிக்கையாளருக்கு. And ம் turns into த்த: கூட்டம், கூட்டத்தின்
        out = [s.removesuffix("\u0bcd")] + ([s[:-2] + "\u0ba4\u0bcd\u0ba4"] if s.endswith("\u0bae\u0bcd") else [])
    if code == "bn" and s != word:      # Bengali verbs raise their first vowel: লেখা, লিখুন
        out.append(re.sub("^([^\u09c7\u09cb]{1,2})([\u09c7\u09cb])", lambda m: m[1] + {"\u09c7": "\u09bf", "\u09cb": "\u09c1"}[m[2]], s))
    return [x for x in dict.fromkeys(out) if len(x) >= 3]


def concepts(phrase: str, code: str) -> list[str]:
    """Catalogue words for one word of the user's (at most two), or none. A word form matches through its stem."""
    whole, stems = _index(code)
    n = _norm(phrase)
    forms = [n]
    if code == "ar":
        cut = AR_HEAD.sub("", n)
        forms += [cut, re.sub("(?:ات|ون|ين|ها|هم|ه|ي|ة|ا)$", "", cut)]
    for f in forms:
        if f in whole:
            return list(dict.fromkeys(whole[f]))[:2]
    if " " in n or code in SPACELESS:
        return []
    room = {"ta": 8, "ar": 2}.get(code, 4)
    for f in forms:
        for end in range(len(f), 2, -1):
            if len(f) - end <= room and f[:end] in stems:
                return list(dict.fromkeys(stems[f[:end]]))[:2]
    return []


@lru_cache(maxsize=16)
def _vocab(code: str) -> tuple[frozenset[str], int]:
    d = lexicon().get(code, {})
    words = {w for ws in d.get("concepts", {}).values() for w in ws} | {w for g in ("polite", "function", "negation", "others") for w in d.get(g, ())}
    return frozenset(words), max((len(w) for w in words), default=1)


def _split(code: str) -> Any:
    """For text without spaces: known words, longest first; what lies between them stays one piece. Nothing is lost."""
    words, longest = _vocab(code)

    def split(raw: str) -> list[str]:
        out, buf, i = [], "", 0
        while i < len(raw):
            m = LATIN_RUN.match(raw, i)
            hit = m.group(0) if m else next((raw[i:i + n] for n in range(min(longest, len(raw) - i), 0, -1) if raw[i:i + n] in words), "")
            if not hit and unicodedata.category(raw[i])[0] not in "LNM":
                hit = raw[i]
            if hit:
                out += [buf, hit] if buf else [hit]
                buf, i = "", i + len(hit)
            else:
                buf += raw[i]
                i += 1
        return out + [buf] if buf else out

    return split


def pack(code: str | None) -> dict[str, Any] | None:
    """The language's words for Skimmer: what is polite filler, what is no keyword and how to cut text without spaces."""
    d = lexicon().get(code or "")
    if not d:
        return None
    return {"filler": d["polite"], "stop": [*d["function"], *d["negation"], *(m for m in d.get("markers", ()) if not concepts(m, code))],
            **({"split": _split(code)} if code in SPACELESS else {})}


def stopwords(code: str) -> set[str]:
    p = pack(code)
    return {_norm(w) for w in p["stop"]} if p else set(pg._WORDS.get(code, ()))


# ---------------------------------------------------------------------------------------------------- the pipeline
def lookup(text: str, keywords: list[dict[str, Any]], code: str) -> list[dict[str, Any]]:
    """Where each catalogue word comes from: [{"word", "start", "end", "find": [...]}]. Two and three word phrases first."""
    out, i = [], 0
    while i < len(keywords):
        for n in (3, 2, 1):
            run = keywords[i:i + n]
            if len(run) < n or (n > 1 and code in SPACELESS):
                continue
            s, e = run[0]["start"], run[-1]["end"]
            found = concepts(text[s:e], code) if len(text[s:e].split()) == n or n == 1 else []
            # already in Latin letters (Python, email): the catalogue can read it as it is. In Spanish only names qualify.
            if n == 1 and not found and LATIN_RUN.fullmatch(text[s:e]) and (code != "es" or (s and re.search("[A-Z0-9_#]", text[s:e]))):
                found = [text[s:e]]
            if found:
                out.append({"word": text[s:e], "start": s, "end": e, "find": found})
                break
        i += n if found else 1
    return out


def understand(text: str, language: str | None = None, profile: Any = None, personal: list[str] | None = None,
               drop_repeats: bool = True) -> dict[str, Any]:
    """Understand and trim one request in its own language.

    "trimmed" is the request without greetings and polite words. "keywords" are the user's own words with their place in
    the text. "lookup" says which catalogue words belong to which of them. "ok" is False for a language that has not
    passed the Quality Gate: then "trimmed" is the text as it came and "fallback" is "polyglot".
    """
    text = unicodedata.normalize("NFC", (text or "").strip())
    given = language_code(language)
    found = detect(text)
    if given:
        _script = EXTRA[given][1] if given in EXTRA else (active_packs()[given].get("script", "Latin") if given in active_packs() else pg.LANGUAGES[given][1])
        found = {"code": given, "name": language_name(given), "script": _script, "confidence": 1.0, "method": "given"}
    code = found["code"]
    if code in UNSUPPORTED:
        return {"ok": False, "language": found, "original": text, "trimmed": text, "keywords": [], "removed": [], "personal_kept": [], "lookup": [],
                "confirmation": "", "fallback": "polyglot", "unsupported": True,
                "note": f"{found['name']} is recognized but not supported by the Language Engine until it passes the Quality Gate. Polyglot handles it.",
                "next_options": NEXT}
    if found.get("method") == "romanized":
        return _romanized(text, found, profile, personal, drop_repeats)
    res: dict[str, Any] = {"ok": True, "language": found, "original": text, "trimmed": text, "keywords": [], "removed": [], "personal_kept": [],
                           "lookup": [], "confirmation": "", "fallback": None, "note": "", "next_options": NEXT}
    if code is None:
        return {**res, "note": "no letters to detect a language from"}
    if code not in supported_codes() and not (given and code in lexicon()):
        return {**res, "ok": False, "fallback": "polyglot", "note": f"{found['name']} has not passed the Quality Gate for the Language Engine. Polyglot handles it."}
    sk = skimmer.skim(text, profile, personal=personal, drop_repeats=drop_repeats, pack=pack(code) or {"stop": pg._WORDS["en"]})
    words = [{"text": k, "start": s, "end": e} for k, (s, e) in zip(sk["keywords"], sk["spans"], strict=True)]
    res.update(trimmed=sk["skimmed"], keywords=words, removed=sk["removed"], personal_kept=sk["personal_kept"], confirmation=confirmation(code, sk["skimmed"]))
    res["lookup"] = lookup(text, words, code) if code != "en" else []
    if code not in supported_codes():
        res["note"] = f"{found['name']} has not passed the Quality Gate for the Language Engine. It ran because you named it."
    return res


def _romanized(text: str, found: dict[str, Any], profile: Any, personal: list[str] | None, drop_repeats: bool) -> dict[str, Any]:
    """Romanized Bengali: comprehend the Bengali-script form, then give back the person's own Latin words."""
    native = translit.to_bengali(text)
    res = understand(native, "bn", profile, personal, drop_repeats)
    words = text.split()
    keep = [w for w in words if translit.to_bengali(w).strip("।,.!?") not in {r.strip("।,.!?") for r in res["removed"]}]
    return {**res, "original": text, "trimmed": " ".join(keep), "removed": [w for w in words if w not in keep],
            "keywords": [], "lookup": res["lookup"], "confirmation": confirmation("bn", " ".join(keep)),
            "note": "Romanized Bengali, read in Bengali script: " + res["trimmed"]}


def fingerprint(profile: dict[str, Any] | None, text: str = "") -> dict[str, Any]:
    """Linguistic fingerprint: the style the style-twin modulator captured, plus the language this text is in."""
    prof = (profile or {}).get("style_profile", profile) or {}
    traits = prof.get("traits") or {}
    lang = detect(text) if text else {"code": None, "name": None}
    return {"profile_id": prof.get("profile_id"), "traits": traits, "language": {"code": lang["code"], "name": lang["name"]},
            "script": "Latin" if text and text.isascii() else (lang.get("script") if text else None)}


def search_words(res: dict[str, Any]) -> str:
    """The catalogue query for a request: only used to find a skill, never sent on."""
    return " ".join(dict.fromkeys(w for x in res["lookup"] for f in x["find"] for w in (f, SAME.get(f, f)))) if res["language"]["code"] != "en" else res["trimmed"]


def in_language(text: str, code: str) -> bool:
    """True when this text is already written in the language."""
    return detect(text)["code"] in (code, None)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Language Engine: understand and trim a request in its own language.")
    ap.add_argument("action", choices=["understand", "detect", "languages", "config"])
    ap.add_argument("text", nargs="*", help="The request (or read from stdin)")
    ap.add_argument("--language", help="Language code or name instead of detection")
    a = ap.parse_args(argv)
    if a.action == "config":
        res: Any = {**load_config(), "config_path": str(config_path())}
    elif a.action == "languages":
        res = {"supported": {c: language_name(c) for c in SUPPORTED},
               "polyglot": {c: n for c, (n, _, _) in pg.LANGUAGES.items() if c not in SUPPORTED}}
    else:
        text = " ".join(a.text) if a.text else sys.stdin.read()
        res = detect(text) if a.action == "detect" else understand(text, a.language)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
