import io
import json

from pckit.cassette import Cassette
from pckit.fake import FakeAgent
from sandbox_window import cli, seed


def run(ctx, *argv):
    out = io.StringIO()
    code = cli.main(list(argv), ctx=ctx, out=out)
    return code, out.getvalue()


def test_snapshot_save_list_restore(ctx):
    seed.seed(ctx, "launch-day")
    code, text = run(ctx, "snapshot", "save", "one")
    assert code == 0 and "one.json" in text
    code, text = run(ctx, "snapshot", "list")
    assert code == 0 and "one" in text
    ctx.backend.opportunities.clear()
    code, text = run(ctx, "snapshot", "restore", "one")
    assert code == 0 and "Nothing was written" in text and ctx.backend.opportunities == {}
    code, text = run(ctx, "snapshot", "restore", "one", "--apply")
    assert code == 0 and "Created 3" in text and len(ctx.backend.opportunities) == 3


def test_snapshot_list_empty(ctx):
    assert "No snapshots" in run(ctx, "snapshot", "list")[1]


def test_snapshot_restore_unknown(ctx):
    code, text = run(ctx, "snapshot", "restore", "nope")
    assert code != 0 and "nope" in text


def test_events_tail(ctx, now):
    seed.seed(ctx, "launch-day")
    code, text = run(ctx, "events", "tail", "--since", "15m")
    assert code == 0 and text.count("Opportunity Updated (polled)") == 3


def test_ask_prints_the_answer_and_stores_the_approval(make_ctx, fake_ok):
    agent = FakeAgent([FakeAgent.approval_result("real", "t1")])
    c = make_ctx(fake_ok, agent=agent)
    code, text = run(c, "ask", "Set the next steps of O1 to Ring.")
    assert code == 0 and "requires_approval" in text.lower() or "approval" in text.lower()
    pending = c.approvals.pending("Sandbox Window")
    assert len(pending) == 1 and pending[0]["tool_use_id"] == "t1"
    assert pending[0]["id"] in text


def test_ask_prints_a_plain_answer(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result("Hello there")]))
    code, text = run(c, "ask", "Hi")
    assert code == 0 and "Hello there" in text and "session-" in text


def test_ask_with_a_file_sends_a_document_block(make_ctx, fake_ok, tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("hello", encoding="utf-8")
    agent = FakeAgent([FakeAgent.complete_result("Read it")])
    c = make_ctx(fake_ok, agent=agent)
    code, text = run(c, "ask", "Summarise", "--file", str(note))
    assert code == 0
    blocks = agent.calls[0]["content"]
    assert blocks[1]["type"] == "document" and blocks[1]["s3Uri"].endswith(f"?versionId={fake_ok.s3_objects[0]['VersionId']}")


def test_ask_with_a_session(make_ctx, fake_ok):
    agent = FakeAgent([FakeAgent.complete_result("ok")])
    c = make_ctx(fake_ok, agent=agent)
    run(c, "ask", "Hi", "--session", "session-1")
    assert agent.calls[0]["session_id"] == "session-1"


def test_decide_needs_a_name(make_ctx, fake_ok):
    agent = FakeAgent([FakeAgent.approval_result("real", "t1"), FakeAgent.complete_result("done")])
    c = make_ctx(fake_ok, agent=agent)
    run(c, "ask", "Set it")
    approval_id = c.approvals.pending("Sandbox Window")[0]["id"]
    code, text = run(c, "decide", approval_id, "approve", "--by", " ")
    assert code != 0 and "who" in text.lower()
    assert len(agent.calls) == 1


def test_decide_approve(make_ctx, fake_ok):
    agent = FakeAgent([FakeAgent.approval_result("real", "t1"), FakeAgent.complete_result("Updated.")])
    c = make_ctx(fake_ok, agent=agent)
    run(c, "ask", "Set it")
    approval_id = c.approvals.pending("Sandbox Window")[0]["id"]
    code, text = run(c, "decide", approval_id, "approve", "--by", "Alex")
    assert code == 0 and "Updated." in text
    assert agent.calls[1]["content"][0]["decision"] == "approve"


def test_decide_override_needs_a_message(make_ctx, fake_ok):
    agent = FakeAgent([FakeAgent.approval_result("real", "t1")])
    c = make_ctx(fake_ok, agent=agent)
    run(c, "ask", "Set it")
    approval_id = c.approvals.pending("Sandbox Window")[0]["id"]
    code, text = run(c, "decide", approval_id, "override", "--by", "Alex")
    assert code != 0 and "message" in text.lower()


def test_contract_run_and_report(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result("hi")]))
    code, text = run(c, "contract", "run", "--only", "hello")
    assert code == 0 and "PASS" in text
    code, text = run(c, "contract", "report")
    assert code == 0 and "hello" in text


def test_contract_report_without_a_run(ctx):
    assert "No contract run yet" in run(ctx, "contract", "report")[1]


def test_contract_run_fails_with_a_nonzero_code(make_ctx, fake_ok):
    bad = FakeAgent._wrap({"role": "assistant", "status": "error", "sessionId": "s", "content": []})
    c = make_ctx(fake_ok, agent=FakeAgent([bad]))
    assert run(c, "contract", "run", "--only", "hello")[0] == 1


def test_record_on_and_off(ctx, settings):
    code, text = run(ctx, "record", "on", "demo")
    assert code == 0 and "demo" in text and ctx.recording_name() == "demo"
    run(ctx, "record", "off")
    assert ctx.recording_name() is None


def test_record_rejects_a_bad_name(ctx):
    assert run(ctx, "record", "on", "../x")[0] != 0


def test_export_replay(ctx, tmp_path, settings):
    sessions = settings.data_dir / "sessions"
    sessions.mkdir(parents=True)
    c = Cassette(sessions / "demo.jsonl", "record")
    c.record("mcp", "partnercentral-agents-mcp", "tools/call:sendMessage",
             {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {"content": [{"type": "text", "text": "Hi"}]}}},
             FakeAgent.complete_result("Hello"))
    out = tmp_path / "site"
    code, text = run(ctx, "export-replay", "demo", "--out", str(out))
    assert code == 0 and (out / "index.html").exists() and "index.html" in text


def test_export_replay_unknown_session(ctx, tmp_path):
    code, text = run(ctx, "export-replay", "nope", "--out", str(tmp_path / "s"))
    assert code != 0 and "nope" in text


def test_doctor_all_pass(make_ctx, fake_ok):
    fake_ok.client("partnercentral-account").create_partner(
        Catalog="Sandbox", ClientToken="a", LegalName="Co", PrimarySolutionType="SOFTWARE_PRODUCTS",
        AllianceLeadContact={"FirstName": "A", "LastName": "B", "Email": "a@example.com", "BusinessTitle": "C"},
        EmailVerificationCode="123456")
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result("Hello")]))
    c.sleep = lambda s: None
    code, text = run(c, "doctor")
    lines = [l for l in text.splitlines() if l.startswith(("PASS", "FAIL"))]
    assert code == 0 and len(lines) == 4 and all(l.startswith("PASS") for l in lines)


def test_doctor_reports_a_missing_partner(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result("Hello")]))
    code, text = run(c, "doctor")
    assert code == 1 and "FAIL" in text and "partner" in text.lower()


def test_doctor_reports_the_wait_for_a_new_partner(make_ctx, fake_ok, now):
    fake_ok.partner_warmup_seconds = 60
    fake_ok.client("partnercentral-account").create_partner(
        Catalog="Sandbox", ClientToken="a", LegalName="Co", PrimarySolutionType="SOFTWARE_PRODUCTS",
        AllianceLeadContact={"FirstName": "A", "LastName": "B", "Email": "a@example.com", "BusinessTitle": "C"},
        EmailVerificationCode="123456")
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result("Hello")]))
    code, text = run(c, "doctor")
    assert "getting ready" in text.lower()


def test_serve_binds_the_local_address_and_checks_the_host_for_its_own_port(ctx, monkeypatch):
    import uvicorn
    from fastapi.testclient import TestClient
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(app=app, **kw))
    code, _ = run(ctx, "serve", "--port", "8777")
    assert code == 0 and seen["host"] == "127.0.0.1" and seen["port"] == 8777
    web = TestClient(seen["app"], base_url="http://127.0.0.1:8777")
    assert web.get("/").status_code == 200
    assert web.get("/", headers={"Host": "127.0.0.1:8765"}).status_code == 400
