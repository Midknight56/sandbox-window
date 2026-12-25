"""P3: say hello to the Partner Central MCP server. Saves serverInfo, every header and both tool schemas."""
import sys

import _mcp
from _common import Probe, SANDBOX, exit_code, need_session, say

SOURCE_PRODUCT = "Sandbox Window"
HELLO = "Hello, what can you help me with?"


def build_hello(rpc_id: int) -> dict:
    return _mcp.send_message_payload([_mcp.text_block(HELLO)], SANDBOX, rpc_id, SOURCE_PRODUCT)


def hello_passed(reply: dict) -> bool:
    fields = _mcp.reply_fields(reply.get("body"))
    return (reply.get("status") == 200 and fields["status"] == "complete"
            and bool(fields["session_id"]) and bool(_mcp.SESSION_ID_RE.match(fields["session_id"])))


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P03", "agent hello")
    init = _mcp.call_tool(session, _mcp.initialize_payload(SOURCE_PRODUCT, 1))
    probe.step("initialize", _mcp.initialize_payload(SOURCE_PRODUCT, 1), init)
    session_header = {k: v for k, v in init["headers"].items() if k.lower() == "mcp-session-id"}
    probe.fact("mcp_session_header_seen", bool(session_header))
    extra = session_header or None
    tools = _mcp.call_tool(session, _mcp.tools_list_payload(2), extra)
    probe.step("tools/list", _mcp.tools_list_payload(2), tools)
    hello = _mcp.call_tool(session, build_hello(3), extra)
    probe.step("tools/call sendMessage hello", build_hello(3), hello)
    fields = _mcp.reply_fields(hello.get("body"))
    probe.fact("session_id", fields["session_id"])
    info = ((init.get("body") or {}).get("result") or {}).get("serverInfo")
    passed = hello_passed(hello)
    lines = [f"serverInfo: {info}", f"Mcp-Session-Id header seen: {bool(session_header)}",
             f"status: {fields['status']}", f"session id present: {bool(fields['session_id'])}"]
    probe.finish("PASS" if passed else "FAIL", key_lines=lines,
                 decision="" if passed else "P3 must pass before any other agent work.")
    if not passed:
        say("STOP RULE: P1, P2 and P3 must pass. Send the exact text above to the person who runs the probes.")
    return exit_code("PASS" if passed else "FAIL")


if __name__ == "__main__":
    sys.exit(main())
