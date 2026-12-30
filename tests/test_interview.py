"""The interview pack RAID uses."""

import re

import pytest

from skillab_lingo import interview as iv
from skillab_lingo import language_engine as le

CODES = iv.languages()
RULES = {"error_handling": {"stop-and-ask": r"\b(?:ask|call)\b"}, "test_style": {"recount": r"\b(?:twice|again)\b"}, "comments": {"symbol-marks": r"\b(?:circle|red)\b"}}


def test_the_same_languages_as_the_engine():
    assert set(CODES) == set(le.SUPPORTED) - {"en"}


@pytest.mark.parametrize("code", CODES)
def test_lines_are_complete_and_in_the_language(code):
    p, first = iv.pack(code), iv.pack(CODES[0])
    assert p.say.keys() == first.say.keys() and p.say["topics"].keys() == first.say["topics"].keys() and len(p.say["topics"]) == 28
    for t in [p.say["hello"], *p.say["topics"].values()]:
        assert le.detect(t)["code"] == code, t
    assert p.say["said"].count("{quote}") == p.say["tool"].count("{tool}") == p.say["term"].count("{term}") == p.say["follow"].count("{ask}") == 1
    assert p.yes(p.say["yes"][0]) and p.no(p.say["no"][0]) and p.skip(p.say["skip"][0] + ".") and p.stop(p.say["stop"][0]) and not p.stop(p.say["hello"])


@pytest.mark.parametrize("text, part, bad", [
    ("मैं ग्राहक का नाम लिखता हूँ।", "ग्राहक", False), ("मैं कैलकुलेटर नहीं चलाता।", "कैलकुलेटर", True), ("मेरी पत्नी बही लिखती है।", "बही", True),
    ("No uso la calculadora.", "calculadora", True), ("Uso la calculadora cada día.", "calculadora", False), ("Mi hermana usa la calculadora.", "calculadora", True),
    ("நான் கணிப்பான் பயன்படுத்தவில்லை.", "கணிப்பான்", True), ("আমি ক্যালকুলেটর ব্যবহার করি না।", "ক্যালকুলেটর", True), ("لا أستخدم الآلة الحاسبة.", "الآلة", True),
    ("Main calculator nahi chalata, mera kaam alag hai.", "calculator", True), ("शायद मैं ग्राहक को फ़ोन करूँ।", "ग्राहक", True), ("أخي يستخدم الآلة الحاسبة.", "الآلة", True), ("Ella usa la calculadora.", "calculadora", True), ("I do not use Excel.", "Excel", False),
])
def test_denied_or_about_somebody_else(text, part, bad):
    clause = next(m[0] for m in iv.CLAUSE.finditer(text) if part in m[0])
    assert iv.denies(text, clause) is bad


def test_rules_match_native_words_and_not_parts_of_words():
    rules = iv.pack("hi").rules(RULES)
    assert re.search(rules["error_handling"]["stop-and-ask"], "मैं मालिक से पूछता हूँ")
    assert re.search(rules["comments"]["symbol-marks"], "मैं लाल पेन से निशान लगाता हूँ")
    assert not re.search(rules["comments"]["symbol-marks"], "मैं गुलाल बेचता हूँ")
    es = iv.pack("es").rules({"x": {"y": r"\b(?:red)\b"}})["x"]["y"]
    assert re.search(es, "lo marco en rojo") and not re.search(es, "la red de la empresa")


def test_quotes_are_the_persons_own_words():
    p = iv.pack("hi")
    text = "मेरा भाई हिसाब लिखता है। मैं हर ग्राहक का नाम लिखता हूँ।"
    s, e = p.quote(text)
    assert text[s:e] == "मैं हर ग्राहक का नाम लिखता हूँ"
    assert p.quote("मुझे [EMAIL_1] पर लिखें ज़रूर") is None


def test_no_pack_for_a_language_it_does_not_have():
    with pytest.raises(ValueError):
        iv.pack("ja")


def test_structured():
    assert iv.structured("काम: रिपोर्ट लिखना\nसीमा: दो पन्ने") is True
    assert iv.structured("मेरे लिए रिपोर्ट लिखो") is False and iv.structured("Write a report") is None
