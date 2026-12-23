import json
import re

from pckit.cassette import Cassette
from pckit.fake import FakeAgent
from sandbox_window import replay_export

SERVICE = "partnercentral-agents-mcp"


def make_cassette(tmp_path):
    path = tmp_path / "s.jsonl"
    c = Cassette(path, "record")
    ask = {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {
        "content": [{"type": "text", "text": "Set the next steps of O16579374 for account 444455556666. Mail kim@corp.io"}], "catalog": "Sandbox"}}}
    c.record("mcp", SERVICE, "tools/call:sendMessage", ask, FakeAgent.approval_result("real", "t1"))
    answer = {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {
        "content": [{"type": "tool_approval_response", "toolUseId": "t1", "decision": "approve"}], "catalog": "Sandbox",
        "sessionId": "session-001eea43-1b0f-4883-b39f-00c9a327ccff"}}}
    done = FakeAgent.complete_result("Done. Header said Credential=AKIAFAKEFAKEFAKE0000/2026 Signature=abc123 for 444455556666.")
    c.record("mcp", SERVICE, "tools/call:sendMessage", answer, done)
    c.record("mcp", SERVICE, "tools/list", {"method": "tools/list", "params": {}}, {"tools": []})
    return path


def read_all(out):
    return "\n".join(p.read_text(encoding="utf-8") for p in out.iterdir())


def test_export_writes_the_four_files(tmp_path):
    out = tmp_path / "site"
    replay_export.export(make_cassette(tmp_path), out)
    assert {p.name for p in out.iterdir()} == {"index.html", "replay.js", "replay.css", "cassette.json"}


def test_timeline_has_you_and_aws_sides_and_an_approval_card(tmp_path):
    out = tmp_path / "site"
    replay_export.export(make_cassette(tmp_path), out)
    items = json.loads((out / "cassette.json").read_text(encoding="utf-8"))["items"]
    kinds = [(i["side"], i["kind"]) for i in items]
    assert kinds == [("you", "text"), ("aws", "approval"), ("you", "decision"), ("aws", "text")]
    assert items[1]["tool_name"] == "update_opportunity_enhanced" and items[2]["decision"] == "approve"


def test_replay_export_has_no_account_numbers(tmp_path):
    out = tmp_path / "site"
    replay_export.export(make_cassette(tmp_path), out)
    text = read_all(out)
    assert "444455556666" not in text
    for run in re.findall(r"(?<![\d-])\d{12}(?!\d)", text):
        assert run.startswith("10000000"), run         # only the stable fake ids


def test_replay_export_has_no_signature_text(tmp_path):
    out = tmp_path / "site"
    replay_export.export(make_cassette(tmp_path), out)
    text = read_all(out)
    assert "Signature=" not in text.replace("Signature=<removed>", "") and "Credential=AKIA" not in text
    assert "AKIAFAKEFAKEFAKE0000" not in text and "corp.io" not in text


def test_page_has_a_next_button_and_no_network_use(tmp_path):
    out = tmp_path / "site"
    replay_export.export(make_cassette(tmp_path), out)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'data-testid="next"' in html and "You" in html and "AWS" in html
    js = (out / "replay.js").read_text(encoding="utf-8")
    assert "fetch(" not in js and "XMLHttpRequest" not in js and "http" not in html.replace("http-equiv", "")


def test_export_of_an_empty_cassette(tmp_path):
    empty = tmp_path / "e.jsonl"
    empty.write_text("", encoding="utf-8")
    out = tmp_path / "site"
    replay_export.export(empty, out)
    assert json.loads((out / "cassette.json").read_text(encoding="utf-8"))["items"] == []
