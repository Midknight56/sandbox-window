"""Every text that reaches a page, a picture, the replay export, the command output or a tool answer is masked,
the agent's own words and AWS error texts included. Raw text stays only in the local data folder."""
import asyncio
import io
import json

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from pckit import redact
from pckit.fake import FakeAgent
from sandbox_window import cli, errors_text, events, replay_export, seed, server_mcp
from sandbox_window.web.app import create_app

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
FORMS = ["444455556666", "4444-5555-6666", "4444 5555 6666"]
TEXT = "The account is " + " and ".join(FORMS) + ". Thanks."


def leaks(text: str) -> bool:
    """True when the text still holds an account number in one of the three forms."""
    return redact.mask_text(text) != text


def web(ctx):
    return TestClient(create_app(ctx, port=PORT), base_url=BASE)


def number_error(operation="GetOpportunity"):
    return ClientError({"Error": {"Code": "AccessDeniedException", "Message": f"Account {FORMS[0]} or {FORMS[1]} may not do this."},
                        "ResponseMetadata": {"HTTPStatusCode": 403}}, operation)


# ---- AWS error texts
def test_error_text_is_masked_at_the_source():
    text = errors_text.error_text(number_error())
    assert not leaks(text) and "AccessDeniedException" in text


def test_error_text_for_other_errors_is_masked():
    assert not leaks(errors_text.error_text(ValueError(TEXT)))


def test_a_page_shows_an_aws_error_masked(make_ctx, fake_ok):
    c = make_ctx(fake_ok)

    class Broken:
        def get_opportunity(self, **kw):
            raise number_error()

        def list_opportunities(self, **kw):
            raise number_error("ListOpportunities")

        def list_solutions(self, **kw):
            return {"SolutionSummaries": []}

    c._selling = Broken()
    for path in ("/", "/o/O1"):
        r = web(c).get(path)
        assert 'data-testid="error"' in r.text and not leaks(r.text), path


def test_the_command_line_shows_an_aws_error_masked(make_ctx, fake_ok):
    c = make_ctx(fake_ok)

    class Broken:
        def get_opportunity(self, **kw):
            raise number_error()

    c._selling = Broken()
    out = io.StringIO()
    assert cli.main(["get", "opportunity", "O1"], ctx=c, out=out) == 1
    assert not leaks(out.getvalue()) and "AccessDeniedException" in out.getvalue()


def test_a_tool_error_is_masked(make_ctx, fake_ok):
    c = make_ctx(fake_ok)

    class Broken:
        def get_opportunity(self, **kw):
            raise number_error()

    c._selling = Broken()
    server = server_mcp.build_server(c)
    with pytest.raises(Exception) as e:
        asyncio.run(server.call_tool("sandbox_get", {"kind": "opportunity", "id": "O1"}))
    assert not leaks(str(e.value)) and "AccessDeniedException" in str(e.value)


# ---- the agent's own text
def raw_cassette(settings, name="raw"):
    """A recording written by hand with the numbers still in it, as an old file or another tool would leave it."""
    folder = settings.data_dir / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    reply = FakeAgent.complete_result(TEXT)
    ask = {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {"content": [{"type": "text", "text": TEXT}]}}}
    line = {"seq": 1, "utc": "2026-12-22T12:00:00+00:00", "kind": "mcp", "service": "partnercentral-agents-mcp",
            "operation": "tools/call:sendMessage", "request": ask, "response": reply}
    (folder / f"{name}.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")


def test_a_recorded_session_page_masks_the_agent_text(ctx, settings):
    raw_cassette(settings)
    html = web(ctx).get("/sessions/raw").text
    assert "The account is" in html and not leaks(html)


def test_the_replay_export_masks_the_agent_text(settings, tmp_path):
    raw_cassette(settings)
    out = tmp_path / "site"
    replay_export.export(settings.data_dir / "sessions" / "raw.jsonl", out)
    for file in out.iterdir():
        text = file.read_text(encoding="utf-8")
        for form in FORMS:
            assert form not in text, (file.name, form)
        assert "4444" not in text, file.name          # grouped forms became fake ids, not partial numbers


def test_the_command_line_masks_the_agent_text(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result(TEXT)]))
    out = io.StringIO()
    assert cli.main(["ask", "Hi"], ctx=c, out=out) == 0
    assert "The account is" in out.getvalue() and not leaks(out.getvalue())


def test_a_tool_answer_masks_the_agent_text(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result(TEXT)]))
    result = asyncio.run(server_mcp.build_server(c).call_tool("agent_ask", {"text": "Hi"}))
    assert "The account is" in result.content[0].text and not leaks(result.content[0].text)


def test_the_agent_text_is_kept_raw_in_the_local_store(make_ctx, fake_ok):
    """Only the local database keeps the raw words (so a person can decide on the real request)."""
    from pckit.agent_reply import AgentTurn, ApprovalRequest
    c = make_ctx(fake_ok)
    turn = AgentTurn("session-1", "requires_approval", "", [ApprovalRequest("t1", "n", {"note": TEXT})], {})
    (aid,) = c.approvals.add(turn, "app", "O1", {})
    assert c.approvals.get(aid)["parameters"]["note"] == TEXT


# ---- JSON for pages and scripts
def test_the_json_api_masks_records(make_ctx, fake_ok):
    c = make_ctx(fake_ok)
    seed.seed(c, "launch-day")                        # one customer has an AWS account number
    oid = c.store.lookup("opportunity", "cedar-point-clinics")["remote_id"]
    for path in (f"/api/o/{oid}", "/api/board"):
        assert not leaks(web(c).get(path).text), path


def test_the_json_api_masks_events(make_ctx, fake_ok, now):
    c = make_ctx(fake_ok)
    c.store.add_event({"utc": "2026-12-22T10:00:00+00:00", "detail_type": "Opportunity Updated", "catalog": "Sandbox",
                       "identifier": "O1", "raw": {"account": FORMS[0], "text": TEXT}})
    body = web(c).get("/api/events?since=2000-01-01T00:00:00%2B00:00").text
    assert "Opportunity Updated" in body and not leaks(body)


def test_the_json_api_masks_an_error(make_ctx, fake_ok):
    c = make_ctx(fake_ok)

    class Broken:
        def get_opportunity(self, **kw):
            raise number_error()

    c._selling = Broken()
    assert not leaks(web(c).get("/api/o/O1").text)


def test_the_list_json_command_masks(ctx):
    seed.seed(ctx, "launch-day")
    out = io.StringIO()
    cli.main(["list", "opportunities", "--json"], ctx=ctx, out=out)
    assert not leaks(out.getvalue())


# ---- whole pages
@pytest.mark.parametrize("path", ["/", "/invitations", "/benefits", "/revenue", "/events", "/sessions", "/seed", "/contract", "/about"])
def test_no_page_shows_a_number(make_ctx, fake_ok, path):
    c = make_ctx(fake_ok)
    seed.seed(c, "revenue-month")
    seed.seed(c, "launch-day")
    events.collect(c, events.Poller(c, since="2000-01-01T00:00:00+00:00"))
    assert not leaks(web(c).get(path).text)


def test_no_opportunity_page_shows_a_number(make_ctx, fake_ok):
    c = make_ctx(fake_ok)
    seed.seed(c, "launch-day")
    for key in ("cedar-point-clinics", "ironbark-builders"):
        assert not leaks(web(c).get("/o/" + c.store.lookup("opportunity", key)["remote_id"]).text)
