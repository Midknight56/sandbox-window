"""P5: the agent asks before it writes. Records the exact approval block, then approve, reject and override."""
import sys

import _mcp
from _common import (Probe, SANDBOX, agent_pause, call, exit_code, load_fact, make_client, need_session, say)

SOURCE_PRODUCT = "Sandbox Window"
SENTENCES = {"approve": "Call the buyer on Friday.", "reject": "Send the pricing note on Monday.",
             "override": "Book a design review next week."}


def build_next_steps_prompt(opportunity_id: str, sentence: str) -> str:
    return f"Please set the next steps of opportunity {opportunity_id} to exactly this sentence: {sentence}"


def plan(opportunity_id: str) -> list[dict]:
    """Three asks and three answers: six agent messages."""
    steps = []
    for decision in ("approve", "reject", "override"):
        steps.append({"kind": "ask", "decision": decision,
                      "text": build_next_steps_prompt(opportunity_id, SENTENCES[decision])})
        steps.append({"kind": "decide", "decision": decision,
                      "message": "Use this sentence instead: Ring the buyer on Thursday." if decision == "override"
                      else ("That date is wrong." if decision == "reject" else None)})
    return steps


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    try:
        opp_id = load_fact("P04", "opportunity_id")
    except LookupError as exc:
        say(str(exc))
        return 2
    probe = Probe("P05", "agent write and approval")
    selling = make_client(session, "partnercentral-selling")
    rpc_id, sent, session_id, pending = 10, 0, None, []
    lines = []
    for step in plan(opp_id):
        if sent:
            agent_pause()
        rpc_id += 1
        if step["kind"] == "ask":
            content = [_mcp.text_block(step["text"])]
        else:
            if not pending:
                lines.append(f"no approval request before {step['decision']}; stopped")
                break
            if not pending[0]["tool_use_id"]:
                lines.append(f"approval request has no tool use id before {step['decision']}; stopped")
                break
            content = [_mcp.approval_response_block(pending[0]["tool_use_id"], step["decision"], step["message"])]
        payload = _mcp.send_message_payload(content, SANDBOX, rpc_id, SOURCE_PRODUCT, session_id=session_id)
        reply = _mcp.call_tool(session, payload)
        sent += 1
        probe.step(f"{step['kind']} {step['decision']}", payload, reply)
        fields = _mcp.reply_fields(reply.get("body"))
        session_id = fields["session_id"] or session_id
        pending = _mcp.find_approvals(reply.get("body"))
        failed = _mcp.rpc_error(reply.get("body"))
        if failed:
            lines.append(f"{step['kind']} {step['decision']}: error {failed}")
        if step["kind"] == "ask":
            lines.append(f"{step['decision']}: status {fields['status']}, approval blocks {len(pending)}")
        else:
            check = call(selling.get_opportunity, Catalog=SANDBOX, Identifier=opp_id)
            probe.step(f"get_opportunity after {step['decision']}", {"Identifier": opp_id}, check)
            if check["ok"]:
                lines.append(f"after {step['decision']}: NextSteps = {check['response']['LifeCycle'].get('NextSteps')!r}")
    probe.fact("agent_messages_sent", sent)
    got_request = any("tool_approval_request" in str(s["outcome"].get("body")) for s in probe.steps
                      if isinstance(s["outcome"], dict) and "body" in s["outcome"])
    lines.append(f"agent messages sent: {sent}")
    answered = not any("error" in line for line in lines)
    got_request = got_request and answered
    probe.finish("PASS" if got_request else "UNKNOWN", key_lines=lines,
                 decision="Record the key style of the approval block in the kit's reply parser.")
    return exit_code("PASS" if got_request else "UNKNOWN")


if __name__ == "__main__":
    sys.exit(main())
