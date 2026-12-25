import asyncio
import json
from pathlib import Path

import pytest

from pckit.config import Settings
from pckit.fake import FakeAgent
from sandbox_window import context, seed, server_mcp

TOOLS = {"sandbox_status", "sandbox_list", "sandbox_get", "sandbox_seed", "sandbox_play_aws", "sandbox_snapshot",
         "sandbox_events", "agent_ask", "agent_decide"}
ROOT = Path(__file__).resolve().parents[2]


def call(server, _tool, **args):
    result = asyncio.run(server.call_tool(_tool, args))
    return json.loads(result.content[0].text)


@pytest.fixture
def server(ctx):
    return server_mcp.build_server(ctx)


def test_mcp_lists_nine_tools(server):
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == TOOLS and len(tools) == 9
    assert all(t.description for t in tools)


def test_mcp_seed_defaults_to_dry_run(server, ctx):
    out = call(server, "sandbox_seed", fixture="launch-day")
    assert out["dry_run"] is True and "Nothing was written" in out["text"]
    assert ctx.store.all("opportunity") == []
    schema = {t.name: t for t in asyncio.run(server.list_tools())}["sandbox_seed"].input_schema
    assert schema["properties"]["dry_run"]["default"] is True


def test_mcp_seed_for_real(server, ctx):
    out = call(server, "sandbox_seed", fixture="launch-day", dry_run=False)
    assert out["dry_run"] is False and len(out["created"]) == 3


def test_mcp_decide_needs_a_name(make_ctx, fake_ok):
    agent = FakeAgent([FakeAgent.approval_result("real", "t1"), FakeAgent.complete_result("done")])
    c = make_ctx(fake_ok, agent=agent)
    server = server_mcp.build_server(c)
    asked = call(server, "agent_ask", text="Set it")
    approval_id = asked["approvals"][0]["id"]
    with pytest.raises(Exception) as err:
        call(server, "agent_decide", approval_id=approval_id, decision="approve", by="  ")
    assert "Type the name of the person who decides." in str(err.value)
    assert "cannot be empty" not in str(err.value)
    assert len(agent.calls) == 1
    done = call(server, "agent_decide", approval_id=approval_id, decision="approve", by="Alex")
    assert done["text"] == "done" and done["status"] == "complete"


def test_agent_ask_returns_session_and_approvals(make_ctx, fake_ok):
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.approval_result("real", "t1")]))
    out = call(server_mcp.build_server(c), "agent_ask", text="Set it")
    assert out["status"] == "requires_approval" and out["session_id"].startswith("session-")
    assert out["approvals"][0]["tool"] == "update_opportunity_enhanced"
    assert c.approvals.pending("Sandbox Window")[0]["id"] == out["approvals"][0]["id"]


def test_agent_ask_passes_the_session(make_ctx, fake_ok):
    agent = FakeAgent([FakeAgent.complete_result("ok")])
    call(server_mcp.build_server(make_ctx(fake_ok, agent=agent)), "agent_ask", text="Hi", session_id="session-9")
    assert agent.calls[0]["session_id"] == "session-9"


def test_status_counts_by_stage(server, ctx):
    seed.seed(ctx, "week-of-pipeline")
    out = call(server, "sandbox_status")
    assert out["opportunities_by_stage"]["Prospect"] == 4 and sum(out["opportunities_by_stage"].values()) == 11
    assert out["pending_invitations"] == 0 and out["catalog"] == "Sandbox"


def test_list_and_get(server, ctx):
    seed.seed(ctx, "launch-day")
    listed = call(server, "sandbox_list", kind="opportunities", limit=2)
    assert listed["count"] == 2 and listed["rows"][0]["Id"]
    got = call(server, "sandbox_get", kind="opportunity", id=listed["rows"][0]["Id"])
    assert got["Id"] == listed["rows"][0]["Id"]


def test_list_unknown_kind_is_an_error(server):
    with pytest.raises(Exception):
        call(server, "sandbox_list", kind="nope")


def test_play_aws(server, ctx):
    seed.seed(ctx, "week-of-pipeline")
    oid = ctx.store.lookup("opportunity", "harbour-loom")["remote_id"]
    out = call(server, "sandbox_play_aws", action="approve", target=oid)
    assert out["after"] == "Approved"
    other = ctx.store.lookup("opportunity", "oak-anchor-dental")["remote_id"]
    out = call(server, "sandbox_play_aws", action="action_required", target=other, comments="Add a date")
    assert out["after"] == "Action Required"
    out = call(server, "sandbox_play_aws", action="referral", target="week-of-pipeline:harbour-loom")
    assert out["origin"] == "AWS Referral"


def test_play_aws_bad_action(server):
    with pytest.raises(Exception):
        call(server, "sandbox_play_aws", action="reject", target="O1")


def test_snapshot_tool_defaults_to_dry_run(server, ctx):
    seed.seed(ctx, "launch-day")
    assert call(server, "sandbox_snapshot", action="save", name="one")["saved"].endswith("one.json")
    assert [s["name"] for s in call(server, "sandbox_snapshot", action="list")["snapshots"]] == ["one"]
    ctx.backend.opportunities.clear()
    out = call(server, "sandbox_snapshot", action="restore", name="one")
    assert out["dry_run"] is True and ctx.backend.opportunities == {}
    out = call(server, "sandbox_snapshot", action="restore", name="one", dry_run=False)
    assert len(out["created"]) == 3


def test_events_tool(server, ctx):
    seed.seed(ctx, "launch-day")
    out = call(server, "sandbox_events", since_minutes=15)
    assert len(out["events"]) == 3


def test_every_tool_refuses_another_catalog(settings, fake_ok, now):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    server = server_mcp.build_server(context.fake_context(live, fake_ok, now=now))
    calls = {"sandbox_status": {}, "sandbox_list": {"kind": "opportunities"}, "sandbox_get": {"kind": "opportunity", "id": "O1"},
             "sandbox_seed": {"fixture": "launch-day"}, "sandbox_play_aws": {"action": "approve", "target": "O1"},
             "sandbox_snapshot": {"action": "list"}, "sandbox_events": {}, "agent_ask": {"text": "hi"},
             "agent_decide": {"approval_id": "x", "decision": "approve", "by": "Alex"}}
    assert set(calls) == TOOLS
    for name, args in calls.items():
        with pytest.raises(Exception) as e:
            call(server, name, **args)
        assert "Sandbox" in str(e.value) or "catalog" in str(e.value).lower(), name


def test_account_numbers_are_masked_in_results(server, ctx):
    seed.seed(ctx, "launch-day")
    listed = call(server, "sandbox_get", kind="opportunity", id=ctx.store.lookup("opportunity", "cedar-point-clinics")["remote_id"])
    assert ctx.backend.account not in json.dumps(listed)


@pytest.mark.parametrize("folder", ["mcp-client"])
def test_example_configs(folder):
    data = json.loads((ROOT / "integrations" / folder / "mcp.example.json").read_text(encoding="utf-8"))
    entry = data["mcpServers"]["sandbox-window"]
    assert entry["command"].endswith("sbw.exe") and entry["args"] == ["mcp"]
