import json

import pytest

from pckit.fake import FakeAgent
from sandbox_window import contract, seed

PATTERN = FakeAgent.complete_result("x")


def agent_for(*turns):
    return FakeAgent(list(turns))


def test_shipped_contract_files_load():
    names = {c["name"] for c in contract.load_all()}
    assert names == {"hello", "approval-shape", "pipeline-read"}


def test_hello_passes(ctx, make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=agent_for(FakeAgent.complete_result("Hello there")))
    report = contract.run(c, only="hello")
    assert report.ok and {x["change"] for x in report.checks} == {"new"}
    assert {x["name"] for x in report.checks} == {"status", "session_id_pattern"}


def test_hello_fails_on_a_bad_status(make_ctx, fake_ok):
    bad = FakeAgent._wrap({"role": "assistant", "status": "error", "sessionId": "session-1", "content": []})
    report = contract.run(make_ctx(fake_ok, agent=agent_for(bad)), only="hello")
    assert not report.ok
    failed = {x["name"] for x in report.checks if not x["ok"]}
    assert failed == {"status", "session_id_pattern"}


def test_contract_runner_marks_changed(make_ctx, fake_ok):
    def run(turn):
        return contract.run(make_ctx(fake_ok, agent=agent_for(turn)), only="hello")

    assert {x["change"] for x in run(FakeAgent.complete_result("a")).checks} == {"new"}
    assert {x["change"] for x in run(FakeAgent.complete_result("b")).checks} == {"same"}
    bad = FakeAgent._wrap({"role": "assistant", "status": "error", "sessionId": "session-1", "content": []})
    third = run(bad)
    assert {x["change"] for x in third.checks} == {"changed"}


def test_results_are_saved_and_readable(make_ctx, fake_ok, settings):
    c = make_ctx(fake_ok, agent=agent_for(FakeAgent.complete_result("a")))
    contract.run(c, only="hello")
    files = list((settings.data_dir / "contract" / "results").glob("*.json"))
    assert len(files) == 1
    saved = contract.last_report(c)
    assert saved["checks"][0]["contract"] == "hello"


def test_last_report_without_a_run(ctx):
    assert contract.last_report(ctx) is None


def test_approval_shape_passes_in_the_real_style(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=agent_for(FakeAgent.approval_result("real", "t1"), FakeAgent.complete_result("cancelled")))
    seed.seed(c, "launch-day")
    report = contract.run(c, only="approval-shape")
    assert report.ok, report.text()
    assert any(x["name"] == "approval.has_keys_any" for x in report.checks)
    sent = c.agent.calls
    assert "Contract check" in sent[0]["content"][0]["text"]
    assert c.store.lookup("opportunity", "cedar-point-clinics")["remote_id"] in sent[0]["content"][0]["text"]
    assert sent[1]["content"][0]["decision"] == "reject" and sent[1]["content"][0]["toolUseId"] == "t1"
    assert sent[1]["session_id"]


def test_approval_shape_fails_when_the_keys_are_missing(make_ctx, fake_ok):
    odd = FakeAgent._wrap({"status": "requires_approval", "sessionId": "session-1",
                           "content": [{"type": "tool_approval_request", "content": {"text": json.dumps({"note": "x"})}}]})
    c = make_ctx(fake_ok, agent=agent_for(odd, FakeAgent.complete_result("x")))
    seed.seed(c, "launch-day")
    report = contract.run(c, only="approval-shape")
    assert not report.ok
    assert [x["name"] for x in report.checks if not x["ok"]] == ["approval.has_keys_any"]


def test_snake_and_camel_styles_both_count(make_ctx, fake_ok):
    for style in ("camel", "snake"):
        c = make_ctx(fake_ok, agent=agent_for(FakeAgent.approval_result(style, "t1"), FakeAgent.complete_result("x")))
        seed.seed(c, "launch-day")
        assert contract.run(c, only="approval-shape").ok, style


def test_steps_that_need_an_opportunity_are_skipped_without_one(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=agent_for())
    report = contract.run(c, only="pipeline-read")
    assert report.checks == [] and "seed" in report.text()
    assert c.agent.calls == []


def test_pipeline_read_looks_for_a_seeded_id(make_ctx, fake_ok):
    c = make_ctx(fake_ok)
    seed.seed(c, "launch-day")
    oid = c.store.lookup("opportunity", "cedar-point-clinics")["remote_id"]
    c._agent = agent_for(FakeAgent.complete_result(f"Open: {oid} and others"))
    assert contract.run(c, only="pipeline-read").ok
    c._agent = agent_for(FakeAgent.complete_result("Nothing here"))
    assert not contract.run(c, only="pipeline-read").ok


def test_unknown_contract_name(ctx):
    with pytest.raises(KeyError):
        contract.run(ctx, only="nope")


def test_report_text_lists_each_check(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=agent_for(FakeAgent.complete_result("a")))
    text = contract.run(c, only="hello").text()
    assert "hello" in text and "status" in text and "new" in text
