"""A transliteration pre-processor ahead of the engine, for Bengali and Hindi written in Latin letters.

Romanized Bengali ("amar notun grahoker jonno") used to look like English. Here it is turned into Bengali script so the
engine can detect and understand it. Hinglish ("mera kaam karo") is turned into Devanagari only for understanding and the
catalogue lookup; the request itself stays in Latin letters, because that is how the person wrote it.

The spelling is a small rule set of mine, not a reviewed transliteration standard. Words it does not know well come out
approximate, which is fine for matching words but not for showing to the person.
"""

from __future__ import annotations

import re

BN_MARKS = {"amar", "amake", "ami", "apnar", "apni", "jonno", "jonne", "koro", "korun", "korben", "likhun", "likho", "likhe",
            "ekta", "akti", "doya", "dhonnobad", "nomoskar", "bangla", "banglay", "grahok", "grahoker", "notun", "ei", "eta",
            "korte", "hobe", "chai", "dao", "din", "bolun", "dekho", "porun", "onubad", "chukti", "bondhu", "bondhur"}
# romanized Bengali words I spell out, because the rules alone get them wrong
BN_WORDS = {
    "amar": "আমার", "amake": "আমাকে", "ami": "আমি", "apnar": "আপনার", "apni": "আপনি", "jonno": "জন্য", "jonne": "জন্যে",
    "koro": "করো", "korun": "করুন", "korben": "করবেন", "korte": "করতে", "likhun": "লিখুন", "likho": "লিখো", "likhe": "লিখে",
    "ekta": "একটা", "akti": "একটি", "doya": "দয়া", "kore": "করে", "dhonnobad": "ধন্যবাদ", "nomoskar": "নমস্কার",
    "bangla": "বাংলা", "banglay": "বাংলায়", "grahok": "গ্রাহক", "grahoker": "গ্রাহকের", "notun": "নতুন", "ei": "এই",
    "eta": "এটা", "hobe": "হবে", "chai": "চাই", "dao": "দাও", "din": "দিন", "bolun": "বলুন", "dekho": "দেখো",
    "porun": "পড়ুন", "onubad": "অনুবাদ", "chukti": "চুক্তি", "bondhu": "বন্ধু", "bondhur": "বন্ধুর", "email": "ইমেইল",
    "ar": "আর", "ebong": "এবং", "theke": "থেকে", "sathe": "সাথে", "kaj": "কাজ", "chithi": "চিঠি", "protibedon": "প্রতিবেদন",
}
HI_WORDS = {
    "mera": "मेरा", "meri": "मेरी", "mere": "मेरे", "mujhe": "मुझे", "karo": "करो", "karna": "करना", "karne": "करने",
    "hai": "है", "hain": "हैं", "nahi": "नहीं", "nahin": "नहीं", "kya": "क्या", "kaise": "कैसे", "aur": "और", "ke": "के",
    "ki": "की", "ka": "का", "ko": "को", "mein": "में", "isme": "इसमें", "liye": "लिए", "likho": "लिखो", "likhne": "लिखने",
    "banao": "बनाओ", "kripya": "कृपया", "dhanyavaad": "धन्यवाद", "madad": "मदद", "kaam": "काम", "theek": "ठीक",
    "raha": "रहा", "rahi": "रही", "check": "चेक", "error": "एरर", "aap": "आप", "yeh": "यह", "ek": "एक",
}

_BN_C = [("kh", "খ"), ("gh", "ঘ"), ("chh", "ছ"), ("ch", "চ"), ("jh", "ঝ"), ("th", "থ"), ("dh", "ধ"), ("ph", "ফ"), ("bh", "ভ"),
         ("sh", "শ"), ("ng", "ং"), ("k", "ক"), ("g", "গ"), ("c", "চ"), ("j", "জ"), ("t", "ত"), ("d", "দ"), ("n", "ন"),
         ("p", "প"), ("f", "ফ"), ("b", "ব"), ("m", "ম"), ("r", "র"), ("l", "ল"), ("s", "স"), ("h", "হ"), ("y", "য়"),
         ("v", "ভ"), ("w", "ও"), ("z", "জ"), ("x", "ক্স"), ("q", "ক")]
_BN_V = [("aa", "আ", "া"), ("ee", "ই", "ি"), ("oo", "উ", "ু"), ("oi", "ঐ", "ৈ"), ("ou", "ঔ", "ৌ"), ("a", "আ", "া"),
         ("i", "ই", "ি"), ("u", "উ", "ু"), ("e", "এ", "ে"), ("o", "ও", "ো")]
_HI_C = [("kh", "ख"), ("gh", "घ"), ("chh", "छ"), ("ch", "च"), ("jh", "झ"), ("th", "थ"), ("dh", "ध"), ("ph", "फ"), ("bh", "भ"),
         ("sh", "श"), ("k", "क"), ("g", "ग"), ("c", "क"), ("j", "ज"), ("t", "त"), ("d", "द"), ("n", "न"), ("p", "प"),
         ("f", "फ"), ("b", "ब"), ("m", "म"), ("r", "र"), ("l", "ल"), ("s", "स"), ("h", "ह"), ("y", "य"), ("v", "व"),
         ("w", "व"), ("z", "ज़"), ("x", "क्स"), ("q", "क")]
_HI_V = [("aa", "आ", "ा"), ("ee", "ई", "ी"), ("oo", "ऊ", "ू"), ("ai", "ऐ", "ै"), ("au", "औ", "ौ"), ("a", "अ", ""),
         ("i", "इ", "ि"), ("u", "उ", "ु"), ("e", "ए", "े"), ("o", "ओ", "ो")]
_WORD = re.compile(r"[A-Za-z]+|[^A-Za-z]+")


def _word(w: str, cons: list, vows: list, virama: str, table: dict[str, str]) -> str:
    if w.lower() in table:
        return table[w.lower()]
    s, i, out, after_cons = w.lower(), 0, "", False
    while i < len(s):
        c = next(((r, n) for r, n in cons if s.startswith(r, i)), None)
        if c:
            if after_cons:
                out += virama
            out += c[1]
            i += len(c[0])
            after_cons = True
            continue
        v = next(((r, a, m) for r, a, m in vows if s.startswith(r, i)), None)
        if v:
            out += v[2] if after_cons else v[1]
            i += len(v[0])
            after_cons = False
            continue
        out += s[i]
        i += 1
    return out


def to_bengali(text: str) -> str:
    return "".join(_word(t, _BN_C, _BN_V, "্", BN_WORDS) if t.isascii() and t.isalpha() else t for t in _WORD.findall(text))


def to_devanagari(text: str) -> str:
    return "".join(_word(t, _HI_C, _HI_V, "्", HI_WORDS) if t.isascii() and t.isalpha() else t for t in _WORD.findall(text))


def romanized_bengali(text: str) -> bool:
    """Latin letters with at least two words that are common in romanized Bengali and not in Hinglish."""
    words = re.findall(r"[a-z]+", text.lower())
    if not words or not text.isascii():
        return False
    hits = [w for w in words if w in BN_MARKS]
    return len(set(hits)) >= 2
