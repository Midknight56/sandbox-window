import pytest

from pckit import approvals
from pckit.agent_reply import AgentTurn, ApprovalRequest
from pckit.errors import ApprovalExpired, PcError


def turn(tool_use_id="t1", session="session-1"):
    return AgentTurn(session_id=session, status="requires_approval", text="",
                     approvals=[ApprovalRequest(tool_use_id, "update_opportunity_enhanced", {"payload": {"Identifier": "O1"}})],
                     raw={})


class FakeMcp:
    def __init__(self, reply=None):
        self.sent = []
        self.reply = reply or AgentTurn("session-1", "complete", "done", [], {})

    def send_message(self, content, session_id=None, catalog=None, on_event=None):
        self.sent.append({"content": content, "session_id": session_id, "catalog": catalog})
        return self.reply


def store(tmp_path, now):
    return approvals.ApprovalStore(tmp_path, now=now)


def test_approval_block_shapes():
    assert approvals.approval_block("t", "approve", None) == {"type": "tool_approval_response", "toolUseId": "t", "decision": "approve"}
    assert approvals.approval_block("t", "reject", "no")["message"] == "no"


def test_approval_override_needs_message():
    with pytest.raises(ValueError):
        approvals.approval_block("t", "override", None)


def test_approval_block_rejects_unknown_decision():
    with pytest.raises(ValueError):
        approvals.approval_block("t", "maybe", None)


def test_add_and_get_and_pending(tmp_path, now):
    s = store(tmp_path, now)
    ids = s.add(turn(), "Example App", "O1", {"field": "NextSteps"})
    assert len(ids) == 1
    row = s.get(ids[0])
    assert row["state"] == "pending" and row["app"] == "Example App" and row["tool_use_id"] == "t1"
    assert row["parameters"] == {"payload": {"Identifier": "O1"}} and row["summary"] == {"field": "NextSteps"}
    assert [r["id"] for r in s.pending("Example App")] == ids
    assert s.pending("Other") == []


def test_decide_approve_sends_block_in_the_same_session(tmp_path, now):
    s = store(tmp_path, now)
    (aid,) = s.add(turn(), "app", "O1", {})
    mcp = FakeMcp()
    result = s.decide(mcp, aid, "approve", "Alex")
    assert mcp.sent[0]["session_id"] == "session-1"
    assert mcp.sent[0]["content"] == [{"type": "tool_approval_response", "toolUseId": "t1", "decision": "approve"}]
    row = s.get(aid)
    assert row["state"] == "approved" and row["decided_by"] == "Alex" and row["decided_utc"]
    assert result.text == "done"
    assert s.pending("app") == []


@pytest.mark.parametrize("decision,state,message", [("reject", "rejected", "wrong"), ("override", "overridden", "use this")])
def test_decide_states(tmp_path, now, decision, state, message):
    s = store(tmp_path, now)
    (aid,) = s.add(turn(), "app", "O1", {})
    s.decide(FakeMcp(), aid, decision, "Alex", message)
    row = s.get(aid)
    assert row["state"] == state and row["message"] == message


def test_decide_needs_a_name(tmp_path, now):
    s = store(tmp_path, now)
    (aid,) = s.add(turn(), "app", "O1", {})
    with pytest.raises(ValueError) as err:
        s.decide(FakeMcp(), aid, "approve", "")
    assert str(err.value) == "Type the name of the person who decides."
    assert s.get(aid)["state"] == "pending"


def test_decide_after_48_hours_expires(tmp_path, now):
    s = store(tmp_path, now)
    (aid,) = s.add(turn(), "app", "O1", {})
    now.advance(hours=48, seconds=1)
    mcp = FakeMcp()
    with pytest.raises(ApprovalExpired):
        s.decide(mcp, aid, "approve", "Alex")
    assert s.get(aid)["state"] == "expired" and mcp.sent == []


def test_decide_just_inside_48_hours_works(tmp_path, now):
    s = store(tmp_path, now)
    (aid,) = s.add(turn(), "app", "O1", {})
    now.advance(hours=47, minutes=59)
    s.decide(FakeMcp(), aid, "approve", "Alex")
    assert s.get(aid)["state"] == "approved"


def test_session_created_time_can_be_given(tmp_path, now):
    s = store(tmp_path, now)
    (aid,) = s.add(turn(), "app", "O1", {}, session_created_utc=now() - __import__("datetime").timedelta(hours=60))
    with pytest.raises(ApprovalExpired):
        s.decide(FakeMcp(), aid, "approve", "Alex")


def test_decide_twice_is_refused(tmp_path, now):
    s = store(tmp_path, now)
    (aid,) = s.add(turn(), "app", "O1", {})
    s.decide(FakeMcp(), aid, "approve", "Alex")
    with pytest.raises(PcError):
        s.decide(FakeMcp(), aid, "approve", "Alex")


def test_follow_up_approval_is_stored(tmp_path, now):
    s = store(tmp_path, now)
    (aid,) = s.add(turn("t1"), "app", "O1", {"a": 1})
    follow = AgentTurn("session-1", "requires_approval", "", [ApprovalRequest("t2", "n", {})], {})
    s.decide(FakeMcp(follow), aid, "override", "Alex", "change it")
    pending = s.pending("app")
    assert [p["tool_use_id"] for p in pending] == ["t2"]


def test_unknown_id(tmp_path, now):
    with pytest.raises(KeyError):
        store(tmp_path, now).get("nope")


def test_store_file_name(tmp_path, now):
    store(tmp_path, now)
    assert (tmp_path / "approvals.db").exists()
