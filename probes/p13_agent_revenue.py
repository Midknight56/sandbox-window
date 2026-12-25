"""P13: what does the agent say about revenue measurement. Decides how the revenue steps of a tool are worded."""
import sys

import _mcp
from _common import Probe, SANDBOX, agent_pause, exit_code, need_session

SOURCE_PRODUCT = "Sandbox Window"
PROMPTS = [
    "Is the account ready for AWS Revenue Measurement?",
    "List launched opportunities with each customer AWS account id.",
]


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P13", "agent on revenue")
    session_id, lines = None, []
    for index, prompt in enumerate(PROMPTS):
        if index:
            agent_pause()
        payload = _mcp.send_message_payload([_mcp.text_block(prompt)], SANDBOX, 30 + index, SOURCE_PRODUCT,
                                            session_id=session_id)
        reply = _mcp.call_tool(session, payload)
        probe.step(f"ask {index + 1}", payload, reply)
        fields = _mcp.reply_fields(reply.get("body"))
        session_id = fields["session_id"] or session_id
        text = _mcp.reply_text(reply.get("body"))
        probe.fact(f"answer_{index + 1}", text)
        lines.append(f"ask {index + 1}: status {fields['status']}, {len(text)} characters")
    probe.finish("UNKNOWN", key_lines=lines, decision="Read both answers in the out file, then word the steps.")
    return exit_code("UNKNOWN")


if __name__ == "__main__":
    sys.exit(main())
