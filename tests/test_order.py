"""The order of the pipeline: the Router asks Lingo for the language, the style-twin profile is handed to Lingo and Skimmer,
and Skimmer trims after Lingo, before P-Delay."""

import pytest

lingo = pytest.importorskip("skillab_lingo")
router_mod = pytest.importorskip("skillab_router")

from skillab_router import Router, RouterConfig  # noqa: E402
from skillab_router.providers import FakeProvider  # noqa: E402

HI = "कृपया मेरे ग्राहक के लिए इनवॉइस बनाओ। धन्यवाद!"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    for k in ("SKILLAB_LANGUAGE_ENGINE", "SKILLAB_POLYGLOT", "SKILLAB_CHAIN_SKIMMER_PDELAY", "SKILLAB_SKIMMER", "SKILLAB_PDELAY"):
        monkeypatch.delenv(k, raising=False)
    for k in ("LANGUAGE_ENGINE", "POLYGLOT", "SKIMMER", "PDELAY"):
        monkeypatch.setenv(f"SKILLAB_{k}_CONFIG", str(tmp_path / f"{k.lower()}.json"))


def test_router_lingo_styletwin_skimmer_order(monkeypatch):
    from skillab_router import languaging, skimmer

    order: list[str] = []
    seen: dict[str, object] = {}
    profile = {"style_profile": {"profile_id": "sp-test", "traits": []}, "personal_keywords": []}

    real_understand, real_skim = lingo.understand, skimmer.skim

    def understand(*a, **k):
        order.append("lingo")
        seen["lingo_profile"] = a[2] if len(a) > 2 else k.get("profile")
        return real_understand(*a, **k)

    def skim(*a, **k):
        order.append("skimmer")
        seen["skimmer_profile"] = a[1] if len(a) > 1 else k.get("profile")
        seen["skimmer_input"] = a[0]
        seen["pack"] = k.get("pack")
        return real_skim(*a, **k)

    monkeypatch.setattr(lingo, "understand", understand)
    monkeypatch.setattr(skimmer, "skim", skim)
    monkeypatch.setattr(Router, "_style_profile", lambda self: profile)
    r = Router(RouterConfig(), provider=FakeProvider())
    r.sleeper = lambda s: None
    res = r.route(HI, clarify=False, language_engine=True, chain=True)

    assert order[:2] == ["lingo", "skimmer"], order                       # Lingo first, Skimmer downstream
    assert languaging.engine() is not None
    assert seen["lingo_profile"] == profile and seen["skimmer_profile"] == profile   # style-twin reaches both
    assert seen["skimmer_input"] == "मेरे ग्राहक के लिए इनवॉइस बनाओ।"            # Skimmer gets Lingo's trimmed output
    assert seen["pack"]                                                  # with Lingo's word list for Hindi
    assert res.language_engine["order"] == ["language_engine", "skimmer", "p_delay"]
    assert res.polyglot is None
