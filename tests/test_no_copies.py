"""No second copy: detection and trimming come from Polyglot and Skimmer, and the skill's script is this engine, byte for byte."""

import os
from pathlib import Path

import pytest

from skillab_lingo import language_engine as le

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "skillab_lingo"


def test_the_parts_come_from_elsewhere():
    for part in (le.pg, le.skimmer):
        assert SRC not in Path(part.__file__).resolve().parents
    text = "\n".join(p.read_text(encoding="utf-8") for p in SRC.glob("*.py"))
    assert "def skim(" not in text and "def tokenize(" not in text and "RANGES" not in text and "COMMON" not in text
    assert le.confirmation("hi", "x") == le.pg.confirmation("hi", "x")


@pytest.mark.parametrize("name", ["language_engine.py", "lexicon.json", "translit.py"])
def test_the_skill_has_the_same_file(name):
    places = [Path(os.environ["SKILLAB_SKILLS_PATH"])] if os.environ.get("SKILLAB_SKILLS_PATH") else [ROOT.parent / f for f in ("skills", "SKILLS", "SkilLab-SKILLS")]
    found = [f for p in places if (f := p / "skills/handy/productivity/language-engine/scripts" / name).is_file()]
    if not found:
        if os.environ.get("SKILLAB_LINGO_REQUIRE_CHAIN"):
            pytest.fail("no checkout with the language-engine skill")
        pytest.skip("no SkilLab-SKILLS checkout with this skill (set SKILLAB_SKILLS_PATH)")
    assert found[0].read_bytes().replace(b"\r\n", b"\n") == (SRC / name).read_bytes().replace(b"\r\n", b"\n")


def test_unknown_language_handler_copies_agree():
    places = [Path(os.environ["SKILLAB_SKILLS_PATH"])] if os.environ.get("SKILLAB_SKILLS_PATH") else [ROOT.parent / f for f in ("skills", "SKILLS", "SkilLab-SKILLS")]
    rel = Path("skills/handy/productivity/unknown-language-handler")
    found = [p / rel for p in places if (p / rel / "SKILL.md").is_file()]
    if not found:
        if os.environ.get("SKILLAB_LINGO_REQUIRE_CHAIN"):
            pytest.fail("no checkout with the unknown-language-handler skill")
        pytest.skip("no SkilLab-SKILLS checkout with this skill (set SKILLAB_SKILLS_PATH)")
    skill = found[0]

    def read(p):
        return p.read_bytes().replace(b"\r\n", b"\n")

    for name in ("language_engine.py", "lexicon.json", "translit.py"):
        assert read(skill / "scripts" / name) == read(SRC / name), name
    assert read(skill / "SKILL.md") == read(ROOT / "skills/unknown-language-handler/SKILL.md")
    # The skill's copy can also run as a script; everything after that import is the same.
    marker = b"SAMPLE_CHARS = "
    assert read(skill / "scripts/unknown.py").split(marker, 1)[1] == read(SRC / "unknown.py").split(marker, 1)[1]
    rubric = skill.parents[3] / "evals/rubrics/unknown-language-handler.yaml"
    assert read(rubric) == read(ROOT / "evals/unknown-language-handler.yaml")
