"""The engine itself: nothing is invented, nothing is translated, and every language is trimmed by its own words."""

import re

import pytest

from skillab_lingo import detect, search_words, understand
from skillab_lingo import language_engine as le

ASKS = {
    "hi": ("कृपया मुझे एक नए ग्राहक के लिए ईमेल लिखने में मदद करें। धन्यवाद!", "मुझे एक नए ग्राहक के लिए ईमेल लिखने में मदद करें।", {"customer", "email", "write"}),
    "es": ("Hola, ¿podrías revisar mi función de Python para encontrar errores? ¡Gracias!", None, {"function", "Python", "error"}),
    "ta": ("வணக்கம், தயவுசெய்து ஒரு புதிய வாடிக்கையாளருக்கு மின்னஞ்சல் எழுத உதவுங்கள். நன்றி!", None, {"customer", "email"}),
    "bn": ("নমস্কার, দয়া করে একজন নতুন গ্রাহকের জন্য একটি ইমেল লিখতে সাহায্য করুন। ধন্যবাদ!", None, {"customer", "email", "write"}),
    "ar": ("مرحبا، من فضلك اكتب رسالة إلى عميل جديد. شكرا!", "اكتب رسالة إلى عميل جديد.", {"write", "customer"}),
    "hi-Latn": ("Hi, please mera Python function check karo, isme error aa raha hai. Thanks!", None, {"Python", "function", "check", "error"}),
}
POLITE = {"hi": "कृपया|धन्यवाद", "es": "Hola|Gracias", "ta": "வணக்கம்|தயவு|நன்றி", "bn": "নমস্কার|দয়া|ধন্যবাদ", "ar": "مرحبا|فضلك|شكرا", "hi-Latn": "Hi,|please|Thanks"}


@pytest.mark.parametrize("code", ASKS)
def test_trims_in_its_own_language(code):
    text, want, find = ASKS[code]
    res = understand(text)
    if code in le.UNSUPPORTED:      # recognized, but routing goes to Polyglot until it passes the Quality Gate
        assert not res["ok"] and res["fallback"] == "polyglot" and res["language"]["code"] == code and res["trimmed"] == text
        assert "Polyglot" in res["note"]
        return
    assert res["ok"] and res["language"]["code"] == code
    assert want is None or res["trimmed"] == want
    assert not re.search(POLITE[code], res["trimmed"])
    assert find <= set(search_words(res).split())
    assert res["confirmation"].endswith(res["trimmed"])


@pytest.mark.parametrize("code", ASKS)
def test_every_word_comes_from_the_user(code):
    text, _, _ = ASKS[code]
    res = understand(text)
    if code in le.UNSUPPORTED:
        assert res["fallback"] == "polyglot" and res["keywords"] == [] and res["lookup"] == []
        return
    left = iter(text)       # the trimmed request is the text with pieces taken out, in the same order
    assert all(c in left for c in re.sub(r"\s", "", res["trimmed"]))
    for k in res["keywords"]:
        assert text[k["start"]:k["end"]] == k["text"]
    for row in res["lookup"]:       # a catalogue word always says which of the user's words it stands for
        assert text[row["start"]:row["end"]] == row["word"] and set(row["find"]) <= {row["word"], *le.lexicon()[code]["concepts"]}
    looked_up = {f for r in res["lookup"] for f in r["find"]} - {r["word"] for r in res["lookup"]}
    assert not any(re.search(rf"\b{f}\b", res["trimmed"]) for f in looked_up)


@pytest.mark.parametrize("text, find", [
    ("இந்த ஒப்பந்தத்தைச் சரிபார்க்கவும்", {"contract", "check"}), ("இந்தக் கூட்டத்தின் சுருக்கம் எழுது", {"meeting", "summary", "write"}),
("Revisa este contrato", {"contract"}), ("राजू के लिए अनुबंध की समीक्षा करें", {"contract", "review"}),
])
def test_word_endings(text, find):
    assert find <= set(search_words(understand(text)).split())


def test_spanish_words_are_not_searched_as_english():
    assert not {"nuevo", "Escribe"} & set(search_words(understand("Escribe un correo para un nuevo cliente con Python")).split())


def test_code_links_and_numbers_stay():
    res = understand("कृपया ~parse_v2()~ को https://example.com/a?b=1 के लिए 3 बार जाँचें। धन्यवाद".replace("~", chr(96)))
    assert "parse_v2()" in res["trimmed"] and "https://example.com/a?b=1" in res["trimmed"] and "3" in res["trimmed"]


def test_personal_words_are_never_trimmed():
    assert "धन्यवाद" in understand("कृपया धन्यवाद कार्ड बनाएं", personal=["धन्यवाद"])["trimmed"]


def test_other_languages_go_to_polyglot_untouched():
    for text in ("请帮我检查这份合同", "Bonjour, pouvez-vous vérifier mon contrat pour les erreurs ?", "この契約を確認してください"):
        res = understand(text)
        assert not res["ok"] and res["fallback"] == "polyglot" and res["trimmed"] == text and res["keywords"] == []


def test_chinese_runs_only_when_named_and_says_so():
    res = understand("你好，请帮我检查这份合同的错误，谢谢！", "zh")
    assert res["ok"] and "Quality Gate" in res["note"]
    assert "合同" in res["trimmed"] and "谢谢" not in res["trimmed"] and "你好" not in res["trimmed"]


def test_english_and_nothing():
    assert detect("Write a cold email to a new sales lead")["code"] == "en"
    assert detect("The man in the bus can check the map")["code"] == "en"
    assert understand("2")["language"]["code"] is None and understand("")["trimmed"] == ""


def test_only_politeness_is_left_alone():
    assert understand("धन्यवाद!")["trimmed"]


def test_unknown_language():
    with pytest.raises(ValueError):
        understand("hola", "klingon")


def test_off_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLAB_LANGUAGE_ENGINE_CONFIG", str(tmp_path / "c.json"))
    monkeypatch.delenv("SKILLAB_LANGUAGE_ENGINE", raising=False)
    assert le.load_config()["enabled"] is False
    (tmp_path / "c.json").write_text('{"enabled": true}')
    assert le.load_config()["enabled"] is True
    monkeypatch.setenv("SKILLAB_LANGUAGE_ENGINE", "off")
    assert le.load_config()["enabled"] is False


def test_bengali_word_lists_are_kept_while_routing_is_off():
    # the lists stay, so Bengali can come back once it passes; only routing is gated
    assert le.pack("bn") and le.lexicon()["bn"]["concepts"]
    assert le.concepts("চুক্তি", "bn") or le.concepts("পরীক্ষা", "bn")
