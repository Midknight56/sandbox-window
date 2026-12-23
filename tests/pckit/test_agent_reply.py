import json

import pytest

from pckit import agent_reply as ar
from pckit.errors import ReplyShapeUnknown

SID = "session-001eea43-1b0f-4883-b39f-00c9a327ccff"


def wrapped(inner):
    return {"content": [{"type": "text", "text": json.dumps(inner)}], "isError": False}


def test_parse_turn_camel_keys():
    result = {"content": [{"type": "text", "text": "hello"},
                          {"type": "tool_approval_request", "toolUseId": "t1", "toolName": "n", "parameters": {"a": 1}}],
              "sessionId": SID, "status": "requires_approval"}
    turn = ar.parse_turn(result)
    assert turn.session_id == SID and turn.status == "requires_approval"
    assert turn.text == "hello"
    assert turn.approvals == [ar.ApprovalRequest("t1", "n", {"a": 1})]


def test_parse_turn_snake_keys():
    result = {"content": [{"type": "tool_approval_request", "tool_use_id": "t2", "tool_name": "m", "input": {"b": 2}}],
              "sessionId": SID, "status": "requires_approval"}
    assert ar.parse_turn(result).approvals == [ar.ApprovalRequest("t2", "m", {"b": 2})]


def test_parse_turn_json_inside_text():
    inner = {"role": "assistant", "status": "complete", "sessionId": SID,
             "content": [{"type": "serverToolUse", "content": {"name": "thinking"}},
                         {"type": "ASSISTANT_RESPONSE", "content": {"text": "Hello there"}}]}
    turn = ar.parse_turn(wrapped(inner))
    assert turn.status == "complete" and turn.session_id == SID and turn.text == "Hello there"
    assert turn.approvals == []


def test_parse_turn_real_approval_shape():
    request = {"tool_use_id": "tooluse_X", "tool_name": "update_opportunity_enhanced",
               "input": {"payload": {"Identifier": "O1"}}, "tool_description": "d"}
    inner = {"status": "requires_approval", "sessionId": SID,
             "content": [{"type": "tool_approval_request", "content": {"text": json.dumps(request)}}]}
    turn = ar.parse_turn(wrapped(inner))
    assert turn.approvals == [ar.ApprovalRequest("tooluse_X", "update_opportunity_enhanced", {"payload": {"Identifier": "O1"}})]


def test_parse_turn_session_from_meta():
    result = {"content": [{"type": "text", "text": "x"}], "_meta": {"sessionId": SID, "finalState": "complete"}}
    turn = ar.parse_turn(result)
    assert turn.session_id == SID and turn.status == "complete"


def test_parse_turn_approval_without_block_raises():
    result = {"content": [{"type": "text", "text": "needs approval but no block"}],
              "sessionId": SID, "status": "requires_approval"}
    with pytest.raises(ReplyShapeUnknown) as err:
        ar.parse_turn(result)
    assert "needs approval" in str(err.value.raw)


def test_parse_turn_keeps_the_raw_result():
    result = {"content": [], "sessionId": SID, "status": "complete"}
    assert ar.parse_turn(result).raw is result


def test_opportunity_ids_prefers_labelled_line():
    text = "See O111 and O222.\nOpportunity ID: O333\nthen O444"
    assert ar.opportunity_ids(text)[0] == "O333"
    assert set(ar.opportunity_ids(text)) == {"O333", "O111", "O222", "O444"}


def test_opportunity_ids_drops_guide_samples():
    text = "Examples O1234567890 O1234567891 O9876543210 O6789012345 and real O16579374"
    assert ar.opportunity_ids(text) == ["O16579374"]


def test_opportunity_ids_has_no_repeats_and_ignores_words():
    assert ar.opportunity_ids("O55 again O55 and Oatmeal and BO77") == ["O55"]
