"""A Hindi speaker from the first question to the VM: Ved -> RAID -> modulator -> Router (engine, Skimmer, P-Delay) -> Firebox.

Real code and real HTTP at every step. Not real: the person (scripted), the sound (plain functions), the model (the Router's
fake provider) and the VM (skillab_firebox.testing.FakePyro). Skipped unless Ved, RAID, Router, Firebox and root SkilLab are there.
"""

import importlib.util
import json
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

import skillab_lingo as lingo

ROOT = Path(__file__).resolve().parents[1]
SAYS = ["पहले मैं तारीख लिखता हूँ, फिर ग्राहक का नाम लिखता हूँ।", "मैं हर ग्राहक के लिए बही में अलग पन्ना रखता हूँ।", "मैं लाल पेन से गोला बनाता हूँ।",
        "मैं रसीद से दो बार मिलाता हूँ और जोड़ता हूँ।", "मेरी पत्नी कैलकुलेटर चलाती है।", "मैं छोटा संदेश भेजता हूँ कि काम तैयार है।", "मैं सूची बनाता हूँ और एक एक करके करता हूँ।"]
REQUEST = "कृपया मेरे ग्राहक के लिए इनवॉइस बनाओ। धन्यवाद!"


def need(name):
    return importlib.import_module(name) if os.environ.get("SKILLAB_LINGO_REQUIRE_CHAIN") else pytest.importorskip(name)


def _ved():
    for p in (os.environ.get("SKILLAB_VED_PATH"), ROOT.parent / "SkilLab-Ved", ROOT.parent / "Ved"):
        f = Path(p or "missing") / "src" / "ultron" / "speech" / "raid_interview.py"
        if f.is_file():
            src = str(f.parents[2])
            if src not in sys.path:
                sys.path.append(src)  # the module imports other ultron modules
            spec = importlib.util.spec_from_file_location("ved_raid_interview", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    if os.environ.get("SKILLAB_LINGO_REQUIRE_CHAIN"):
        pytest.fail("no SkilLab-Ved checkout")
    pytest.skip("no SkilLab-Ved checkout (set SKILLAB_VED_PATH)")


def _call(url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def test_a_hindi_speaker_from_the_interview_to_the_vm(monkeypatch, tmp_path):
    need("skillab_router")
    need("skillab_firebox")
    need("skillab_raid")
    ved = _ved()
    monkeypatch.setenv("SKILLAB_STYLETWIN_HOME", str(tmp_path / "styletwin"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SKILLAB_LANGUAGE_ENGINE", raising=False)
    import uvicorn
    from skillab_firebox import FireboxBlocked, FireboxConfig, FireboxError, FireboxRuntime, SecretProxy
    from skillab_firebox.testing import FakePyro
    from skillab_raid import Service
    from skillab_raid.http_api import make_server
    from skillab_router import Router, RouterConfig, runtimes
    from skillab_router.api import create_app
    from skillab_router.firebox_runtime import FireboxRouterRuntime
    from skillab_router.styletwin import REVIEW

    pyro = FakePyro()
    proxy = SecretProxy("127.0.0.1", 0).start()
    config = FireboxConfig(pyro_url="http://pyro.invalid", pyro_api_key="pk_test", image="minimal", ttl=60, proxy_bind="127.0.0.1", proxy_port=0,
                           proxy_guest_host="127.0.0.1", malskill="stub", lockdown=False)
    box = FireboxRuntime(config, client_factory=lambda: pyro, proxy=proxy)
    runtimes.register_runtime("firebox", lambda: FireboxRouterRuntime(box, (FireboxError,), FireboxBlocked))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    router = Router(RouterConfig(provider="fake", persist_sessions=False))
    router.sleeper = lambda s: None
    web = uvicorn.Server(uvicorn.Config(create_app(router), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=web.run, daemon=True).start()
    for _ in range(200):
        if web.started:
            break
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}"
    svc = Service(router_url=url, seed=11)
    raid = make_server(svc, port=0)
    threading.Thread(target=raid.serve_forever, daemon=True).start()
    try:
        # 1. every line Ved reads out is Hindi, and Ved still gets nothing but the line
        heard, turns = [], []
        client = ved.RaidClient(f"http://127.0.0.1:{raid.server_address[1]}", language="Hindi")

        def turn(text="", session_id=None):
            turns.append(client.turn(text, session_id))
            return turns[-1]

        sid = ved.run_interview(turn, heard.append, lambda: "हाँ" if len(heard) == 1 else SAYS[len(heard) % len(SAYS)])
        assert all(set(t) == {"session_id", "say", "done"} for t in turns)
        assert len(heard) > 10 and all(lingo.detect(line)["code"] == "hi" for line in heard), heard

        # 2. the profile was learned from Hindi, and is what the Router holds
        seed = svc.seed(sid)
        assert seed["style_profile"]["traits"] and seed["raid"]["language"] == "hi"
        assert not any("कैलकुलेटर" in k for k in seed["personal_keywords"])        # his wife's, not his
        assert _call(url + "/v1/style-twin/dashboard")["style_profile"]["traits"] == seed["style_profile"]["traits"]
        _call(url + "/v1/style-twin/review", {"confirm": True})

        # 3. his request reaches the VM in his own words, trimmed, after his profile
        pyro.log.clear()
        res = _call(url + "/v1/route", {"request": REQUEST, "clarify": False, "runtime": "firebox", "language_engine": True, "chain": True})
        assert res["skill"]["id"] == "invoice-drafting" and not res.get("polyglot")
        assert res["language_engine"]["order"] == ["language_engine", "skimmer", "p_delay"]
        assert res["language_engine"]["trimmed"] == "मेरे ग्राहक के लिए इनवॉइस बनाओ।"
        assert res["sandbox"]["style_profile"]["profile_id"] == seed["style_profile"]["profile_id"]
        writes = [e for e in pyro.log if e["op"] == "write"]
        assert [w["path"] for w in writes][:2] == ["/firebox/profile/style-profile.json", "/firebox/skill/SKILL.md"]
        assert not any(a in writes[0]["content"] for a in SAYS)                     # labels only, no answers
    finally:
        raid.shutdown()
        raid.server_close()
        web.should_exit = True
        proxy.stop()
        REVIEW.reset()
        runtimes.register_runtime("firebox", runtimes._firebox)
