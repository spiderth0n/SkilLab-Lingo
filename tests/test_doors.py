"""Command line, HTTP and MCP give the same answer."""

import io
import json
import threading
import urllib.error
import urllib.request

import pytest

from skillab_lingo import Service
from skillab_lingo.cli import main
from skillab_lingo.http_api import make_server
from skillab_lingo.mcp_server import TOOLS, handle, serve

ASK = "कृपया मेरे ग्राहक को ईमेल लिखें। धन्यवाद!"


def test_cli(capsys):
    assert main(["understand", ASK]) == 0
    out = capsys.readouterr().out
    assert "Language: Hindi" in out and "Next options:" in out
    assert main(["understand", "--json", ASK]) == 0
    assert json.loads(capsys.readouterr().out)["search"].split()[:3] == ["customer", "client", "email"]
    assert main(["understand", "请帮我检查这份合同"]) == 1 and "Polyglot" in capsys.readouterr().out
    assert main(["understand", "--language", "klingon", ASK]) == 2
    assert main([]) == 0 and main(["languages"]) == 0 and main(["config"]) == 0 and main(["detect", ASK]) == 0


@pytest.fixture
def url(monkeypatch):
    monkeypatch.delenv("SKILLAB_LINGO_KEY", raising=False)
    srv = make_server(Service(), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _post(url, body, kind="application/json"):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": kind}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def test_http(url):
    assert _post(url + "/v1/understand", {"text": ASK}) == json.loads(json.dumps(Service.understand(ASK)))
    assert _post(url + "/v1/detect", {"text": ASK})["code"] == "hi"
    for body, kind, code in (({"text": ASK}, "text/plain", 415), ({}, "application/json", 400), ({"text": "x", "language": "zz"}, "application/json", 400)):
        with pytest.raises(urllib.error.HTTPError) as e:
            _post(url + "/v1/understand", body, kind)
        assert e.value.code == code


def test_no_open_port_without_a_key(monkeypatch):
    monkeypatch.delenv("SKILLAB_LINGO_KEY", raising=False)
    with pytest.raises(ValueError):
        make_server(Service(), host="0.0.0.0", port=0)


def test_mcp():
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "lingo_understand", "arguments": {"text": ASK}}}
    assert json.loads(handle(Service(), call)["result"]["content"][0]["text"])["trimmed"] == Service.understand(ASK)["trimmed"]
    out = io.StringIO()
    serve(Service(), io.StringIO('{"jsonrpc":"2.0","id":1,"method":"tools/list"}\nnot json\n'), out)
    listed, broken = [json.loads(x) for x in out.getvalue().splitlines()]
    assert {t["name"] for t in listed["result"]["tools"]} == {t["name"] for t in TOOLS} and broken["error"]["code"] == -32700
