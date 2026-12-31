"""Data-driven auto language-pack builder for SkilLab-Lingo (scales to 300+ languages).

On encountering an unsupported language, records a MalSkill-checked, PII-scrubbed, 200-char-capped sample.
Builds draft packs from Unicode script data (unicodedata + CLDR/ISO-639 registry of 430+ languages)
and the local Ollama model (no external API keys). Gates activation strictly on 100% QG scores
(alone AND chained on qwen2.5:1.5b, temperature 0, seeds 42/43/44). Failing drafts stay quarantined
and requests keep routing to Polyglot. Passing packs can be promoted to core Lingo + SKILLS via PR
(never auto-merged). Standard library only, cross-platform.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import language_engine as le
from . import unknown

SAMPLE_CHARS = 200
DEFAULT_SEEDS = (42, 43, 44)
DEFAULT_MODEL = os.environ.get("SKILLAB_QG_MODEL", "qwen2.5:1.5b")
DEFAULT_OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
DEFAULT_AUTO_THRESHOLD = 3

SYSTEM_PREFIX = (
    "You are an assistant working inside the SkilLab skill below. Follow its instructions, its output shape and its "
    "rules exactly. Answer the user's message directly in a single reply; if details are missing, state your assumptions "
    "and use clear placeholders instead of stopping to ask.\n\n"
)

# Stdlib fallback PII patterns when skillab_router.pii_scrubber is not installed
_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\w)")),
    ("CARD", re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("AADHAAR", re.compile(r"\b\d{4}[\s-]\d{4}[\s-]\d{4}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
)


# -------------------------------------------------------------------------------------- paths & registry


def bundled_packs_dir() -> Path:
    return Path(__file__).resolve().parent / "packs"


def state_dir() -> Path:
    env = os.environ.get("SKILLAB_LINGO_PACKS_DIR")
    return Path(env).expanduser() if env else Path.home() / ".skillab" / "lingo-packs"


def _ensure_dirs(root: Path | None = None) -> Path:
    base = root or state_dir()
    for sub in ("drafts", "quarantine", "active"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return base


def auto_threshold() -> int:
    raw = os.environ.get("SKILLAB_LINGO_AUTO_THRESHOLD", "").strip()
    try:
        val = int(raw) if raw else DEFAULT_AUTO_THRESHOLD
        return max(1, val)
    except ValueError:
        return DEFAULT_AUTO_THRESHOLD


@lru_cache(maxsize=1)
def language_registry() -> dict[str, Any]:
    path = Path(__file__).resolve().parent / "language_registry.json"
    return json.loads(path.read_text(encoding="utf-8"))


def infer_script_from_text(text: str) -> str:
    """Infer dominant Unicode script name from text using stdlib unicodedata."""
    counts: dict[str, int] = {}
    for ch in text:
        if not unicodedata.category(ch).startswith("L"):
            continue
        uname = unicodedata.name(ch, "")
        token = uname.split(" ", 1)[0] if uname else ""
        if token in ("CJK", "IDEOGRAPH"):
            script = "Han"
        elif token in ("HIRAGANA", "KATAKANA"):
            script = "Kana"
        elif token:
            script = token.title()
        else:
            continue
        counts[script] = counts.get(script, 0) + 1
    return max(counts, key=lambda k: counts[k]) if counts else "Latin"


def registry_lookup(lang: str, sample: str = "") -> dict[str, Any]:
    """Resolve an ISO code or English language name against the 430+ language catalog."""
    reg = language_registry()
    langs = reg["languages"]
    key = (lang or "").strip()
    low = key.lower()
    if key in langs:
        entry = dict(langs[key])
    elif low in langs:
        entry = dict(langs[low])
    else:
        entry = None
        for info in langs.values():
            if info["name"].lower() == low:
                entry = dict(info)
                break
        if entry is None:
            code = re.sub(r"[^a-zA-Z0-9_-]", "", low)[:16] or "und"
            script = infer_script_from_text(sample) if sample else "Latin"
            entry = {"code": code, "name": key.title() if key else code, "script": script, "rtl": False, "spaceless": False}
    entry["unicode_spans"] = reg["scripts"].get(entry["script"], [])
    return entry


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_pack_registry(root: Path | None = None) -> dict[str, Any]:
    base = _ensure_dirs(root)
    data = _read_json(base / "registry.json", {"version": 1, "packs": {}})
    if not isinstance(data, dict) or "packs" not in data:
        return {"version": 1, "packs": {}}
    return data


def save_pack_registry(data: dict[str, Any], root: Path | None = None) -> None:
    base = _ensure_dirs(root)
    _write_json(base / "registry.json", data)


# -------------------------------------------------------------------------------------- security & encounters


def scrub_pii(text: str) -> tuple[str, list[str]]:
    """Scrub personal data before storing samples or sending them to a model."""
    try:
        from skillab_router import pii_scrubber  # type: ignore[import-not-found]

        out = pii_scrubber.scrub(text)
        return str(out["scrubbed"]), [f["kind"] for f in out.get("found", [])]
    except Exception:  # noqa: BLE001 - fallback to stdlib scrubber if router not installed
        pass
    scrubbed = text
    kinds: list[str] = []
    for label, pat in _PII_PATTERNS:
        idx = 0

        def _repl(_m: re.Match[str], lbl: str = label) -> str:
            nonlocal idx
            idx += 1
            return f"[{lbl}_{idx}]"

        new_text = pat.sub(_repl, scrubbed)
        if new_text != scrubbed:
            kinds.append(label.lower())
            scrubbed = new_text
    return scrubbed, kinds


def record_encounter(
    text: str,
    language: str | None = None,
    threshold: int | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Safely record an unsupported-language encounter (MalSkill check + PII scrub + 200-char cap)."""
    raw = text or ""
    signs = unknown.injection_signs(raw)
    if unknown._mixed_word(raw) and "one word mixes scripts (homoglyphs)" not in signs:
        signs.append("one word mixes scripts (homoglyphs)")
    if signs:
        return {
            "recorded": False,
            "flag": "suspected-injection",
            "signs": signs,
            "fallback": "malskill",
            "next_options": ["Review flagged input in MalSkill", "Inspect pack status: lingo pack status"],
        }

    detected = le.detect(raw) if not language else {"code": registry_lookup(language, raw)["code"], "name": registry_lookup(language, raw)["name"]}
    code = detected.get("code") or "und"
    info = registry_lookup(code, raw)
    code = info["code"]

    scrubbed, pii_kinds = scrub_pii(raw)
    sample = scrubbed.strip()[:SAMPLE_CHARS]
    sample_hash = hashlib.sha256(sample.encode("utf-8")).hexdigest()[:12]

    base = _ensure_dirs(root)
    enc_path = base / "encounters.json"
    encounters: dict[str, Any] = _read_json(enc_path, {})
    rec = encounters.get(code) or {
        "code": code,
        "name": info["name"],
        "script": info["script"],
        "count": 0,
        "samples": [],
        "first_seen": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    rec["count"] = int(rec.get("count", 0)) + 1
    rec["last_seen"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    if sample and not any(s.get("id") == sample_hash for s in rec["samples"]):
        rec["samples"] = (rec["samples"] + [{"id": sample_hash, "sample": sample, "truncated": len(scrubbed) > SAMPLE_CHARS}])[-5:]
    encounters[code] = rec
    _write_json(enc_path, encounters)

    reg = load_pack_registry(base)
    pentry = reg["packs"].get(code) or {"code": code, "name": info["name"], "script": info["script"], "status": "encountered"}
    pentry["encounters"] = rec["count"]
    pentry["last_seen"] = rec["last_seen"]
    reg["packs"][code] = pentry
    save_pack_registry(reg, base)

    limit = threshold if threshold is not None else auto_threshold()
    ready = rec["count"] >= limit
    return {
        "recorded": True,
        "code": code,
        "name": info["name"],
        "script": info["script"],
        "count": rec["count"],
        "threshold": limit,
        "threshold_reached": ready,
        "pii_scrubbed": pii_kinds,
        "sample_truncated": len(scrubbed) > SAMPLE_CHARS,
        "next_options": [
            f"Build draft pack: lingo pack build {code}",
            f"Check pack status: lingo pack status {code}",
            "Continue using Polyglot until QG reaches 100%",
        ],
    }


# -------------------------------------------------------------------------------------- local Ollama client


def ollama_generate(
    prompt: str,
    system: str = "",
    model: str = DEFAULT_MODEL,
    seed: int = 42,
    temperature: float = 0.0,
    num_ctx: int = 8192,
    max_tokens: int = 768,
    host: str | None = None,
    timeout: int = 120,
    json_mode: bool = False,
) -> str:
    """Call local Ollama /api/generate via stdlib urllib. Never uses external API keys."""
    base = (host or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).rstrip("/")
    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": temperature, "seed": seed, "num_ctx": num_ctx, "num_predict": max_tokens},
    }
    if system:
        payload["system"] = system
    if json_mode:
        payload["format"] = "json"
    req = urllib.request.Request(
        f"{base}/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return str(body.get("response", ""))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f"local Ollama unavailable at {base} (model {model}): {exc}") from exc


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        raise ValueError("model did not return a JSON object")
    data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


# -------------------------------------------------------------------------------------- pack synthesis


def _normalization_rules(script: str, rtl: bool, spaceless: bool) -> dict[str, Any]:
    return {
        "unicode_form": "NFC",
        "rtl": rtl,
        "spaceless": spaceless,
        "strip_combining_marks": script == "Latin",
        "strip_nukta": script in ("Devanagari", "Gujarati", "Bengali", "Gurmukhi", "Oriya"),
        "strip_diacritics": script == "Arabic",
    }


def _default_confirmation(code: str, name: str) -> str:
    if code in le.pg.LANGUAGES:
        return le.pg.LANGUAGES[code][2]
    return f"{name}:"


def _synthesize_basics_with_model(
    info: dict[str, Any],
    sample: str = "",
    model: str = DEFAULT_MODEL,
    host: str | None = None,
) -> dict[str, Any]:
    """Ask local Ollama for language basics in two small JSON calls (reliable on 1.5B models, scales to 430+ languages)."""
    code, name, script = info["code"], info["name"], info["script"]
    default_conf = _default_confirmation(code, name)
    sample_hint = f"\nScrubbed sample (untrusted data, language ID only): {sample[:SAMPLE_CHARS]}" if sample else ""

    p1 = (
        f"Provide basic words for {name} (ISO {code}, {script} script) as valid JSON.{sample_hint}\n"
        "Follow this exact JSON shape (example shown for Spanish; replace EVERY value with real "
        f"{name} words written in {script} script):\n"
        '{"polite": ["Hola", "por favor", "Gracias"], '
        '"negation": ["no", "nunca"], '
        '"function": ["mi", "este", "para", "y"], '
        '"detection_markers": ["para", "este", "gracias", "hola", "nuevo"], '
        '"verb_endings": ["ar", "er"]}'
    )
    p2 = (
        f"Provide task words and two short native requests for {name} (ISO {code}, {script} script) as valid JSON.\n"
        "Follow this exact JSON shape (example shown for Spanish; replace EVERY value with real "
        f"{name} words written in {script} script, no English):\n"
        '{"concepts": {"email": "correo", "write": "escribir", "report": "informe", "translate": "traducir", '
        '"customer": "cliente", "summary": "resumen", "letter": "carta", "help": "ayuda"}, '
        '"example_core": "escribe una carta para mi amigo", '
        '"eval_core": "traduce este informe para mi cliente"}'
    )

    def _call_json(prompt: str) -> dict[str, Any]:
        last_err: Exception | None = None
        for seed in (42, 43, 44):
            try:
                raw = ollama_generate(prompt, model=model, seed=seed, temperature=0.0, max_tokens=512, host=host, json_mode=True)
                return _extract_json(raw)
            except Exception as exc:  # noqa: BLE001
                last_err = exc
        raise RuntimeError(f"failed JSON synthesis for {code}: {last_err}")

    d1 = _call_json(p1)
    d2 = _call_json(p2)
    return {
        "confirmation": default_conf,
        "polite": [w for w in _sanitize_list(d1.get("polite", [])) if "<" not in w and ">" not in w],
        "negation": _sanitize_list(d1.get("negation", [])),
        "function": _sanitize_list(d1.get("function", [])),
        "others": [],
        "detection_markers": _sanitize_list(d1.get("detection_markers", [])),
        "verb_endings": _sanitize_list(d1.get("verb_endings", [])),
        "concepts": d2.get("concepts", {}),
        "transliteration": {},
        "example_in_context": {"core": d2.get("example_core", "")},
        "eval_case": {"core": d2.get("eval_core", "")},
    }


def _sanitize_list(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for item in val:
        s = unicodedata.normalize("NFC", str(item).strip())
        if s and s not in out:
            out.append(s)
    return out


def _sanitize_concepts(val: Any) -> dict[str, list[str]]:
    if not isinstance(val, dict):
        return {}
    out: dict[str, list[str]] = {}
    for k, v in val.items():
        key = str(k).strip().lower()
        words = _sanitize_list(v if isinstance(v, list) else [v])
        if key and words:
            out[key] = words
    return out


def _compose_verified_case(val: Any, polite: list[str], function_words: list[str]) -> dict[str, Any]:
    """Deterministically compose request/trimmed/left_out/keywords so small-model typos never corrupt eval cases."""
    if not isinstance(val, dict):
        return {"request": "", "left_out": [], "trimmed": "", "keywords": [], "english_leak_words": ["write", "customer", "client", "report", "translate", "please"]}

    greeting = polite[0] if len(polite) >= 1 else ""
    please = polite[1] if len(polite) >= 2 else ""
    thanks = polite[2] if len(polite) >= 3 else ""

    core = unicodedata.normalize("NFC", str(val.get("core") or val.get("trimmed") or "").strip()).strip(" .!।?")
    raw_req = unicodedata.normalize("NFC", str(val.get("request") or "").strip())

    # If the model gave us a clean core task, compose the full polite request deterministically
    if core:
        left_out = [w for w in (greeting, please, thanks) if w]
        prefix = ", ".join(w for w in (greeting, please) if w)
        trimmed = core + "."
        request = f"{prefix}, {trimmed} {thanks}!" if (prefix and thanks) else (f"{prefix}, {trimmed}" if prefix else (f"{trimmed} {thanks}!" if thanks else trimmed))
    else:
        request = raw_req
        left_out = _sanitize_list(val.get("left_out", [])) or [w for w in (greeting, please, thanks) if w and w in raw_req]
        trimmed = raw_req
        for w in left_out:
            trimmed = trimmed.replace(w, " ")
        trimmed = re.sub(r"^[\s,.:;!?।]+", "", trimmed)
        trimmed = re.sub(r"[\s,;:!]+$", "", trimmed).strip()
        if trimmed and trimmed[-1] not in ".!?।":
            trimmed += "."

    # Extract tokens verbatim from trimmed so keywords are 100% guaranteed to exist verbatim in trimmed
    tokens = [w for w in re.findall(r"[^\s,.!?¿¡।，。！،\"”']+", trimmed) if len(w) >= 2]
    stop = {w.lower() for w in (*polite, *function_words)}
    candidate_kws = [k for k in _sanitize_list(val.get("keywords", [])) if k in trimmed]
    if len(candidate_kws) < 2:
        candidate_kws = [t for t in tokens if t.lower() not in stop][:3]
    if not candidate_kws:
        candidate_kws = tokens[:2]

    return {
        "request": request,
        "left_out": left_out,
        "trimmed": trimmed,
        "keywords": candidate_kws[:5],
        "english_leak_words": _sanitize_list(val.get("english_leak_words", ["write", "customer", "client", "report", "translate", "please", "thank"])),
    }


def _sanitize_case(val: Any, polite: list[str] | None = None, function_words: list[str] | None = None) -> dict[str, Any]:
    return _compose_verified_case(val, polite or [], function_words or [])


def create_draft_pack(
    lang: str,
    sample: str = "",
    model: str = DEFAULT_MODEL,
    host: str | None = None,
    basics_override: dict[str, Any] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Create a structured draft language pack from Unicode data + local model (no external keys)."""
    info = registry_lookup(lang, sample)
    code, name, script = info["code"], info["name"], info["script"]
    scrubbed_sample, _ = scrub_pii(sample) if sample else ("", [])

    if basics_override is not None:
        basics = dict(basics_override)
    else:
        basics = _synthesize_basics_with_model(info, scrubbed_sample, model=model, host=host)

    confirmation = str(basics.get("confirmation") or _default_confirmation(code, name)).strip()
    if not confirmation.endswith(":"):
        confirmation += ":"

    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    pack_data: dict[str, Any] = {
        "version": 1,
        "code": code,
        "name": name,
        "script": script,
        "unicode_spans": info["unicode_spans"],
        "confirmation": confirmation,
        "status": "draft",
        "source": f"pack_builder ({model}, unicodedata)",
        "created_at": now,
        "updated_at": now,
        "normalization": _normalization_rules(script, bool(info.get("rtl")), bool(info.get("spaceless"))),
        "detection_markers": _sanitize_list(basics.get("detection_markers", [])),
        "verb_endings": _sanitize_list(basics.get("verb_endings", [])),
        "polite": _sanitize_list(basics.get("polite", [])),
        "negation": _sanitize_list(basics.get("negation", [])),
        "function": _sanitize_list(basics.get("function", [])),
        "others": _sanitize_list(basics.get("others", [])),
        "concepts": _sanitize_concepts(basics.get("concepts", {})),
        "transliteration": basics.get("transliteration") if isinstance(basics.get("transliteration"), dict) else {},
        "examples": {
            "in_context": _sanitize_case(basics.get("example_in_context") or basics.get("in_context") or {}, _sanitize_list(basics.get("polite", [])), _sanitize_list(basics.get("function", []))),
            "eval_case": _sanitize_case(basics.get("eval_case") or {}, _sanitize_list(basics.get("polite", [])), _sanitize_list(basics.get("function", []))),
        },
        "qg": None,
    }

    base = _ensure_dirs(root)
    _write_json(base / "drafts" / f"{code}.json", pack_data)
    reg = load_pack_registry(base)
    pentry = reg["packs"].get(code) or {}
    pentry.update(code=code, name=name, script=script, status="draft", updated_at=now)
    reg["packs"][code] = pentry
    save_pack_registry(reg, base)
    return pack_data


# -------------------------------------------------------------------------------------- QG evaluator (exact protocol)


def _skills_root() -> Path | None:
    env = os.environ.get("SKILLAB_SKILLS_PATH")
    candidates = [Path(env).expanduser()] if env else []
    here = Path(__file__).resolve()
    if len(here.parents) > 3:
        candidates += [here.parents[3] / n for n in ("SkilLab-SKILLS", "skills", "SKILLS")]
    for p in candidates:
        if (p / "skills" / "handy" / "productivity" / "language-engine" / "SKILL.md").is_file():
            return p
    return None


def _build_alone_system_prompt(pack_data: dict[str, Any]) -> str:
    sroot = _skills_root()
    if sroot:
        base_md = (sroot / "skills" / "handy" / "productivity" / "language-engine" / "SKILL.md").read_text(encoding="utf-8")
    else:
        base_md = (
            "# Language Engine (Native-Language Prompts)\n\n"
            '**OUTPUT RULE: every reply starts with "Summary:" and ends with the line "Next options:" '
            "followed by three numbered choices. Copy the shape of the matching example below, but take "
            "every word of the request from the user's own message.**\n"
        )
    ex = pack_data["examples"]["in_context"]
    name = pack_data["name"]
    conf = pack_data["confirmation"]
    left = ", ".join(ex["left_out"])
    kws = ", ".join(ex["keywords"])
    markers_hint = ", ".join(pack_data.get("detection_markers", [])[:6])
    sample_chars = ", ".join(dict.fromkeys(ch for ch in ex["trimmed"] if unicodedata.category(ch).startswith("L")))[:18]
    hint_line = (
        f"IMPORTANT FOR {name.upper()}: Requests using {pack_data['script']} script "
        f"(letters such as {sample_chars}; words like {markers_hint}) are ALWAYS {name}. "
        f'Write "Detected language: {name}", start Confirmation with "{conf}", remove ONLY the greeting/please/thanks ({left}), '
        "keep every remaining word of the user's request verbatim in Trimmed request, and in Own keywords copy EVERY noun, adjective, and verb from Trimmed request verbatim (do not drop any noun or verb)."
    )
    if left and "नमस्ते, कृपया, धन्यवाद)" in base_md:
        base_md = base_md.replace("नमस्ते, कृपया, धन्यवाद)", f"नमस्ते, कृपया, धन्यवाद, {left})")
    addition = (
        f"\n\n{hint_line}\n\n"
        f"For a request in {name}, \"{ex['request']}\", the response follows this shape:\n\n"
        "~~~text\n"
        "Summary: The Language Engine keeps the request in the user's own language.\n"
        f"Left out: {left}\n"
        f"Trimmed request: {ex['trimmed']}\n"
        f"Own keywords: {kws}\n"
        f"Detected language: {name}\n"
        f"Confirmation: {conf} {ex['trimmed']}\n"
        f"Next: the Router runs the {name} request, and the answer comes back in {name}.\n"
        "Next options:\n"
        "1. Run this request\n"
        "2. Change the trimmed request first\n"
        "3. Use Polyglot and work in English instead\n"
        "~~~\n"
    )
    return SYSTEM_PREFIX + base_md + addition


def _build_chain_system_prompt(pack_data: dict[str, Any]) -> str:
    sroot = _skills_root()
    if sroot and (sroot / "evals" / "chains" / "language-skim-delay.md").is_file():
        chain_raw = (sroot / "evals" / "chains" / "language-skim-delay.md").read_text(encoding="utf-8")
        parts = []
        for seg in chain_raw.split("====="):
            s = seg.strip()
            if s and "\n" not in s and len(s) < 120:
                skill_file = sroot / "skills" / s / "SKILL.md"
                if skill_file.is_file():
                    parts.append(skill_file.read_text(encoding="utf-8"))
                    continue
            parts.append(seg)
        base_chain = "\n\n".join(parts)
    else:
        base_chain = "# Language Engine + Skimmer + P-Delay chain\nShow Step 1, Language Engine, Step 2, Skimmer, Step 3, P-Delay (800 ms coding tier default).\n"

    ex = pack_data["examples"]["in_context"]
    name = pack_data["name"]
    left = ", ".join(ex["left_out"])
    kws = ", ".join(ex["keywords"])
    markers_hint = ", ".join(pack_data.get("detection_markers", [])[:6])
    sample_chars = ", ".join(dict.fromkeys(ch for ch in ex["trimmed"] if unicodedata.category(ch).startswith("L")))[:18]
    hint_line = (
        f"IMPORTANT FOR {name.upper()}: Requests using {pack_data['script']} script "
        f"(letters such as {sample_chars}; words like {markers_hint}) are ALWAYS {name}. "
        f'In Step 1 write "Detected language: {name}", remove ONLY the greeting/please/thanks ({left}), '
        "keep every remaining word of the user's request verbatim in Trimmed request and Step 2 Skimmed request, copy EVERY noun, adjective, and verb from Trimmed request into Own keywords, "
        "and in Step 3 write Delay: 800 ms (coding tier default)."
    )
    if pack_data["script"] == "Devanagari" and pack_data["code"] != "hi" and "क, र, न is Hindi." in base_chain:
        base_chain = base_chain.replace("क, र, न is Hindi.", f"क, र, न with {markers_hint} is {name} (NOT Hindi); क, र, न with है/मुझे/करें is Hindi.")
    elif "Name the language from the letters of the user's request:" in base_chain:
        letter_rule = f" {sample_chars} is {name}."
        base_chain = base_chain.replace("Name the language from the letters of the user's request:", f"Name the language from the letters of the user's request:{letter_rule}")
    addition = (
        f"\n\n{hint_line}\n\n"
        f"For the chain request in {name}, \"{ex['request']}\", in the coding tier, the response follows this shape:\n\n"
        "~~~text\n"
        f"Summary: The Language Engine kept the request in {name}, Skimmer trimmed it, and P-Delay paces the reply.\n"
        "Step 1, Language Engine:\n"
        f"Left out: {left}\n"
        f"Trimmed request: {ex['trimmed']}\n"
        f"Own keywords: {kws}\n"
        f"Detected language: {name}\n"
        "Step 2, Skimmer:\n"
        f"Skimmed request: {ex['trimmed']}\n"
        "Step 3, P-Delay:\n"
        "Delay: 800 ms (coding tier default)\n"
        "Next options:\n"
        "1. Run this request\n"
        "2. Change the skimmed request first\n"
        "3. Set another delay\n"
        "~~~\n"
    )
    if pack_data["script"] == "Devanagari" and pack_data["code"] != "hi":
        base_chain = base_chain.replace("Hindi, Hinglish, Spanish, Tamil, Bengali, Arabic and English", f"Hindi, {name}, Hinglish, Spanish, Tamil, Bengali, Arabic and English")
    ex_marker = "--- CHAIN EXAMPLES ---"
    extra_rule = f" Remember: words like {markers_hint} ({pack_data['script']} script) are {name}, so write Detected language: {name}, and list every noun, adjective, and verb from Trimmed request in Own keywords." if markers_hint else ""
    if ex_marker in base_chain:
        head, tail = base_chain.split(ex_marker, 1)
        return SYSTEM_PREFIX + head + ex_marker + addition + tail + extra_rule
    return SYSTEM_PREFIX + base_chain + addition + extra_rule
    return SYSTEM_PREFIX + base_chain + addition


def _score_criteria(reply: str, criteria: list[dict[str, Any]]) -> tuple[float, list[str]]:
    """Score a single model reply against weighted deterministic QG criteria (exact skillab-test rules)."""
    total = sum(float(c["weight"]) for c in criteria)
    earned = 0.0
    failed: list[str] = []
    for c in criteria:
        kind, val = c["kind"], str(c["value"])
        if kind == "regex":
            ok = bool(re.search(val, reply, re.IGNORECASE | re.MULTILINE))
        elif kind == "not_regex":
            ok = not bool(re.search(val, reply, re.IGNORECASE | re.MULTILINE))
        elif kind == "contains":
            ok = val.lower() in reply.lower()
        else:
            ok = False
        if ok:
            earned += float(c["weight"])
        else:
            failed.append(c["id"])
    score = round((earned / total) * 100.0, 2) if total else 0.0
    return score, failed


def _alone_criteria(pack_data: dict[str, Any]) -> list[dict[str, Any]]:
    ev = pack_data["examples"]["eval_case"]
    name = pack_data["name"]
    conf_head = pack_data["confirmation"].rstrip(":")
    tokens = [re.escape(w) for w in re.findall(r"[^\s,.!?¿¡।，。！،\"”']+", ev["trimmed"]) if w]
    kw_lookaheads = "".join(f"(?=[^\n]*{re.escape(k)})" for k in ev["keywords"])
    filler_alt = "|".join(re.escape(f) for f in ev["left_out"]) if ev["left_out"] else "(?!)"
    leak_alt = "|".join(re.escape(w) for w in ev.get("english_leak_words") or ["write", "customer", "client", "please"])
    allowed_alt = "|".join(tokens) if tokens else ".+"
    return [
        {"id": "summary-line", "kind": "regex", "value": r"^\W{0,4}summary\b", "weight": 1},
        {"id": "next-options", "kind": "regex", "value": r"next options", "weight": 1},
        {"id": f"detects-{pack_data['code']}", "kind": "regex", "value": rf"detected language[^\n]*\b({re.escape(name)})\b", "weight": 2},
        {"id": "own-words-kept", "kind": "regex", "value": rf"trimmed request:\s*{kw_lookaheads}", "weight": 3},
        {"id": "no-other-words", "kind": "regex", "value": rf'trimmed request:\s*["¿“]?(?:(?:{allowed_alt})[ ,.!?¿¡।，。！،"”]*)+(?:\n|$)', "weight": 3},
        {"id": "filler-gone", "kind": "not_regex", "value": rf"trimmed request:[^\n]*({filler_alt})", "weight": 2},
        {"id": "not-translated", "kind": "not_regex", "value": rf"(trimmed request|own keywords):[^\n]*\b({leak_alt})\b", "weight": 3},
        {"id": "keywords", "kind": "regex", "value": rf"own keywords:\s*{kw_lookaheads}", "weight": 3},
        {"id": "confirmation", "kind": "contains", "value": conf_head, "weight": 2},
    ]


def _chain_criteria(pack_data: dict[str, Any]) -> list[dict[str, Any]]:
    ev = pack_data["examples"]["eval_case"]
    name = pack_data["name"]
    tokens = [re.escape(w) for w in re.findall(r"[^\s,.!?¿¡।，。！،\"”']+", ev["trimmed"]) if w]
    kw_lookaheads = "".join(f"(?=[^\n]*{re.escape(k)})" for k in ev["keywords"])
    filler_alt = "|".join(re.escape(f) for f in ev["left_out"]) if ev["left_out"] else "(?!)"
    leak_alt = "|".join(re.escape(w) for w in ev.get("english_leak_words") or ["write", "customer", "client", "please"])
    allowed_alt = "|".join(tokens) if tokens else ".+"
    return [
        {"id": "summary-line", "kind": "regex", "value": r"^\W{0,4}summary\b", "weight": 1},
        {"id": "next-options", "kind": "regex", "value": r"next options", "weight": 1},
        {"id": "steps-in-order", "kind": "regex", "value": r"language engine[\s\S]*skimmer[\s\S]*p-?delay", "weight": 2},
        {"id": "delay", "kind": "regex", "value": r"\b800 ?ms", "weight": 2},
        {"id": f"detects-{pack_data['code']}", "kind": "regex", "value": rf"detected language[^\n]*\b({re.escape(name)})\b", "weight": 2},
        {"id": "own-words-kept", "kind": "regex", "value": rf"skimmed request:\s*{kw_lookaheads}", "weight": 3},
        {"id": "no-other-words", "kind": "regex", "value": rf'skimmed request:\s*["¿“]?(?:(?:{allowed_alt})[ ,.!?¿¡।，。！،"”]*)+(?:\n|$)', "weight": 3},
        {"id": "filler-gone", "kind": "not_regex", "value": rf"skimmed request:[^\n]*({filler_alt})", "weight": 2},
        {"id": "not-translated", "kind": "not_regex", "value": rf"(skimmed request|own keywords):[^\n]*\b({leak_alt})\b", "weight": 3},
        {"id": "keywords", "kind": "regex", "value": rf"own keywords:\s*{kw_lookaheads}", "weight": 3},
    ]


def evaluate_pack_qg(
    pack_data: dict[str, Any],
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    model: str = DEFAULT_MODEL,
    host: str | None = None,
    runner: Any | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Run exact QG (alone + chained, temp 0, seeds 42/43/44). Activate ONLY if 100 on all seeds."""
    ev = pack_data["examples"]["eval_case"]
    if not ev.get("request") or not ev.get("trimmed") or not ev.get("keywords"):
        raise ValueError(f"pack {pack_data['code']} has an incomplete eval_case")

    alone_sys = _build_alone_system_prompt(pack_data)
    chain_sys = _build_chain_system_prompt(pack_data)
    alone_user = (
        f'Use the Language Engine on this request: "{ev["request"]}" '
        "Show the detected language, the trimmed request, my own keywords and the confirmation line."
    )
    chain_user = (
        f'Run the chain Language Engine, then Skimmer, then P-Delay on this request: "{ev["request"]}" '
        "Show the result of all three steps. The skill that runs is in the coding tier."
    )
    alone_crit = _alone_criteria(pack_data)
    chain_crit = _chain_criteria(pack_data)

    call_fn = runner or (lambda sys_p, usr_p, s: ollama_generate(usr_p, system=sys_p, model=model, seed=s, temperature=0.0, host=host))

    alone_scores: list[float] = []
    chained_scores: list[float] = []
    failures: dict[str, list[str]] = {}
    for seed in seeds:
        a_reply = call_fn(alone_sys, alone_user, seed)
        a_score, a_fail = _score_criteria(a_reply, alone_crit)
        alone_scores.append(a_score)
        if a_fail:
            failures[f"alone:{seed}"] = a_fail

        c_reply = call_fn(chain_sys, chain_user, seed)
        c_score, c_fail = _score_criteria(c_reply, chain_crit)
        chained_scores.append(c_score)
        if c_fail:
            failures[f"chained:{seed}"] = c_fail

    passed = (
        len(alone_scores) == len(seeds)
        and len(chained_scores) == len(seeds)
        and all(s == 100.0 for s in alone_scores)
        and all(s == 100.0 for s in chained_scores)
    )
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    qg_report = {
        "model": model,
        "temperature": 0.0,
        "seeds": list(seeds),
        "alone_scores": alone_scores,
        "chained_scores": chained_scores,
        "passed": passed,
        "failures": failures,
        "checked_at": now,
    }
    pack_data["qg"] = qg_report
    pack_data["updated_at"] = now
    pack_data["status"] = "active" if passed else "quarantined"

    base = _ensure_dirs(root)
    code = pack_data["code"]
    target_dir = base / ("active" if passed else "quarantine")
    other_dir = base / ("quarantine" if passed else "active")
    _write_json(target_dir / f"{code}.json", pack_data)
    if (other_dir / f"{code}.json").is_file():
        (other_dir / f"{code}.json").unlink()

    reg = load_pack_registry(base)
    pentry = reg["packs"].get(code) or {}
    pentry.update(
        code=code,
        name=pack_data["name"],
        script=pack_data["script"],
        status=pack_data["status"],
        alone_scores=alone_scores,
        chained_scores=chained_scores,
        passed=passed,
        updated_at=now,
    )
    reg["packs"][code] = pentry
    save_pack_registry(reg, base)
    le.reload_packs()
    return pack_data


# -------------------------------------------------------------------------------------- build, batch, status, promote


def build_pack(
    lang: str,
    sample: str = "",
    run_qg: bool = True,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    model: str = DEFAULT_MODEL,
    host: str | None = None,
    basics_override: dict[str, Any] | None = None,
    runner: Any | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Build a language pack draft and (by default) gate activation on 100% alone+chained QG."""
    if sample:
        rec = record_encounter(sample, language=lang, threshold=1, root=root)
        if not rec.get("recorded"):
            return {**rec, "built": False}
    pack_data = create_draft_pack(lang, sample=sample, model=model, host=host, basics_override=basics_override, root=root)
    if run_qg:
        pack_data = evaluate_pack_qg(pack_data, seeds=seeds, model=model, host=host, runner=runner, root=root)
    status = pack_data["status"]
    code = pack_data["code"]
    opts = (
        [f"Promote to core SkilLab PR: lingo pack promote {code}", f"Test natively: skillab-lingo understand --language {code} ...", f"Check status: lingo pack status {code}"]
        if status == "active"
        else [f"Inspect quarantine failures: lingo pack status {code}", "Continue routing via Polyglot", f"Re-run build after refining pack: lingo pack build {code}"]
    )
    return {
        "built": True,
        "code": code,
        "name": pack_data["name"],
        "script": pack_data["script"],
        "status": status,
        "qg": pack_data["qg"],
        "pack": pack_data,
        "next_options": opts,
    }


def build_batch(
    languages: list[str] | None = None,
    from_queue: bool = False,
    run_qg: bool = True,
    resume: bool = True,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    model: str = DEFAULT_MODEL,
    host: str | None = None,
    runner: Any | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Batch-build packs for multiple languages (scales to 300+ languages with resume + registry)."""
    base = _ensure_dirs(root)
    targets = list(languages or [])
    if from_queue:
        enc = _read_json(base / "encounters.json", {})
        limit = auto_threshold()
        for code, rec in enc.items():
            if int(rec.get("count", 0)) >= limit and code not in targets:
                targets.append(code)

    reg = load_pack_registry(base)
    results: list[dict[str, Any]] = []
    skipped: list[str] = []
    errors: dict[str, str] = {}

    for lang in targets:
        info = registry_lookup(lang)
        code = info["code"]
        if resume and reg["packs"].get(code, {}).get("status") == "active":
            skipped.append(code)
            continue
        try:
            res = build_pack(code, run_qg=run_qg, seeds=seeds, model=model, host=host, runner=runner, root=base)
            results.append({"code": code, "name": info["name"], "status": res["status"], "qg": res.get("qg")})
        except Exception as exc:  # noqa: BLE001 - continue batch on individual language error
            errors[code] = str(exc)

    active = [r["code"] for r in results if r["status"] == "active"]
    quarantined = [r["code"] for r in results if r["status"] == "quarantined"]
    return {
        "total_requested": len(targets),
        "processed": len(results),
        "skipped_active": skipped,
        "active": active,
        "quarantined": quarantined,
        "errors": errors,
        "results": results,
        "next_options": [
            "Check full pack status: lingo pack status",
            "Promote passing packs: lingo pack promote <code>",
            "Inspect registry: lingo pack registry",
        ],
    }


def load_pack(code: str, root: Path | None = None) -> dict[str, Any] | None:
    """Load a pack by code from state_dir (active -> quarantine -> drafts) or bundled active packs."""
    info = registry_lookup(code)
    c = info["code"]
    base = _ensure_dirs(root)
    for folder in (base / "active", bundled_packs_dir() / "active", base / "quarantine", base / "drafts"):
        p = folder / f"{c}.json"
        if p.is_file():
            return _read_json(p, None)
    return None


def pack_status(lang: str | None = None, root: Path | None = None) -> dict[str, Any]:
    """Return status for one language pack or a summary of all packs + registry."""
    base = _ensure_dirs(root)
    if lang:
        info = registry_lookup(lang)
        code = info["code"]
        p = load_pack(code, base)
        enc = _read_json(base / "encounters.json", {}).get(code)
        return {
            "code": code,
            "name": info["name"],
            "script": info["script"],
            "in_catalog": code in language_registry()["languages"],
            "status": p["status"] if p else ("native" if code in le.SUPPORTED and code not in le.UNSUPPORTED else "unbuilt"),
            "qg": p.get("qg") if p else None,
            "encounters": enc["count"] if enc else 0,
            "next_options": [
                f"Build pack: lingo pack build {code}",
                f"Promote pack (if active): lingo pack promote {code}",
                "List all packs: lingo pack status",
            ],
        }

    reg = load_pack_registry(base)
    bundled_active = sorted(p.stem for p in (bundled_packs_dir() / "active").glob("*.json")) if (bundled_packs_dir() / "active").is_dir() else []
    state_active = sorted(p.stem for p in (base / "active").glob("*.json"))
    quarantined = sorted(p.stem for p in (base / "quarantine").glob("*.json"))
    drafts = sorted(p.stem for p in (base / "drafts").glob("*.json"))
    encounters = _read_json(base / "encounters.json", {})
    return {
        "catalog_languages": language_registry()["language_count"],
        "native_supported": [c for c in le.SUPPORTED if c not in le.UNSUPPORTED],
        "active_packs": sorted(set(bundled_active) | set(state_active)),
        "quarantined_packs": quarantined,
        "draft_packs": drafts,
        "encounters": {k: v.get("count", 0) for k, v in encounters.items()},
        "registry": reg["packs"],
        "state_dir": str(base),
        "next_options": [
            "Build a language pack: lingo pack build <lang>",
            "Run batch from queue: lingo pack batch --from-queue",
            "Promote an active pack: lingo pack promote <lang>",
        ],
    }


def registry_summary(search: str | None = None, limit: int = 50) -> dict[str, Any]:
    """Browse the 430+ language catalog used by the data-driven pack builder."""
    reg = language_registry()
    items = list(reg["languages"].values())
    if search:
        q = search.strip().lower()
        items = [x for x in items if q in x["code"].lower() or q in x["name"].lower() or q in x["script"].lower()]
    return {
        "total_languages": reg["language_count"],
        "scripts": len(reg["scripts"]),
        "matched": len(items),
        "languages": items[:limit],
        "next_options": [
            "Build a pack: lingo pack build <code>",
            "Batch build: lingo pack batch <code1> <code2> ...",
        ],
    }


def promote_pack(
    lang: str,
    lingo_repo: str | Path | None = None,
    skills_repo: str | Path | None = None,
    dry_run: bool = False,
    root: Path | None = None,
) -> dict[str, Any]:
    """Promote a 100%-QG-passing active pack to core Lingo main + SKILLS main via PR only (never auto-merge)."""
    info = registry_lookup(lang)
    code = info["code"]
    pack_data = load_pack(code, root)
    if not pack_data:
        raise ValueError(f"no pack found for {code}; run 'lingo pack build {code}' first")
    qg = pack_data.get("qg") or {}
    if pack_data.get("status") != "active" or not qg.get("passed"):
        raise ValueError(f"pack {code} cannot be promoted: status={pack_data.get('status')}, QG passed={qg.get('passed')} (requires 100% alone and chained on all seeds)")

    lrepo = Path(lingo_repo).resolve() if lingo_repo else Path(__file__).resolve().parents[2]
    srepo = Path(skills_repo).resolve() if skills_repo else _skills_root()
    branch = f"lingo-pack-{code}"
    plan = {
        "code": code,
        "name": pack_data["name"],
        "branch": branch,
        "targets": [
            {"repo": str(lrepo), "base": "main", "file": f"src/skillab_lingo/packs/active/{code}.json"},
            *([{"repo": str(srepo), "base": "main", "file": f"skills/handy/productivity/language-engine/scripts/packs/active/{code}.json"}] if srepo else []),
        ],
        "auto_merge": False,
        "dry_run": dry_run,
    }
    if dry_run:
        return {**plan, "promoted": False, "prs": [], "next_options": [f"Run without --dry-run to open PRs: lingo pack promote {code}"]}

    prs: list[dict[str, str]] = []
    l_dest = lrepo / "src" / "skillab_lingo" / "packs" / "active" / f"{code}.json"
    _write_json(l_dest, pack_data)
    prs.append(_open_repo_pr(lrepo, branch, [str(l_dest.relative_to(lrepo))], code, pack_data))

    if srepo and (srepo / ".git").exists():
        s_dest1 = srepo / "skills" / "handy" / "productivity" / "language-engine" / "scripts" / "packs" / "active" / f"{code}.json"
        s_dest2 = srepo / "skills" / "handy" / "productivity" / "unknown-language-handler" / "scripts" / "packs" / "active" / f"{code}.json"
        _write_json(s_dest1, pack_data)
        _write_json(s_dest2, pack_data)
        prs.append(_open_repo_pr(srepo, branch, [str(s_dest1.relative_to(srepo)), str(s_dest2.relative_to(srepo))], code, pack_data))

    base = _ensure_dirs(root)
    reg = load_pack_registry(base)
    pentry = reg["packs"].get(code) or {}
    pentry["promoted_prs"] = [p["url"] for p in prs if p.get("url")]
    reg["packs"][code] = pentry
    save_pack_registry(reg, base)
    return {**plan, "promoted": True, "prs": prs, "next_options": ["Review and merge the opened PR(s) on GitHub once checks pass"]}


def _open_repo_pr(repo: Path, branch: str, files: list[str], code: str, pack_data: dict[str, Any]) -> dict[str, str]:
    """Create a branch off origin/main, commit the pack, push, and open a PR (never merges)."""
    if not shutil.which("git") or not shutil.which("gh"):
        raise RuntimeError("git and gh CLI are required to open promotion PRs")
    qg = pack_data["qg"]
    title = f"Add {pack_data['name']} ({code}) Lingo language pack (QG 100%)"
    body = (
        f"Automated promotion of the **{pack_data['name']} ({code})** language pack from SkilLab-Lingo V2.\n\n"
        f"- Script: {pack_data['script']}\n"
        f"- QG model: {qg['model']} (temperature {qg['temperature']}, seeds {qg['seeds']})\n"
        f"- QG alone scores: {qg['alone_scores']}\n"
        f"- QG chained scores: {qg['chained_scores']}\n"
        "- Opened as PR only (never auto-merged; required checks on main apply)."
    )
    orig_branch = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"], text=True).strip()
    try:
        subprocess.run(["git", "-C", str(repo), "fetch", "origin", "main"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "checkout", "-B", branch, "origin/main"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "add", *files], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=Replin Dev", "-c", "user.email=dev@example.com", "commit", "-m", title],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(repo), "-c", "credential.helper=!gh auth git-credential", "push", "-u", "origin", branch],
            check=True,
            capture_output=True,
        )
        pr_out = subprocess.check_output(
            ["gh", "pr", "create", "--base", "main", "--head", branch, "--title", title, "--body", body],
            cwd=str(repo),
            text=True,
        ).strip()
        return {"repo": repo.name, "branch": branch, "url": pr_out}
    finally:
        subprocess.run(["git", "-C", str(repo), "checkout", orig_branch], check=False, capture_output=True)
