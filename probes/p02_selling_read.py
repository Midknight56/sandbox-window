"""P2: read the Sandbox pipeline with the selling API."""
import sys

from _common import Probe, SANDBOX, call, exit_code, make_client, need_session, say

BLOCKER = "INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE"


def build_list() -> dict:
    return {"Catalog": SANDBOX, "MaxResults": 20}


def is_incompatible_benefit(result: dict) -> bool:
    err = result.get("error") or {}
    return (not result.get("ok")) and BLOCKER in f"{err.get('code', '')} {err.get('message', '')}"


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P02", "selling read")
    selling = make_client(session, "partnercentral-selling")
    result = call(selling.list_opportunities, **build_list())
    probe.step("list_opportunities Sandbox", build_list(), result)
    if result["ok"]:
        count = len(result["response"].get("OpportunitySummaries", []))
        probe.finish("PASS", key_lines=[f"HTTP {result['http_status']}", f"opportunities listed: {count}"])
        return exit_code("PASS")
    err = result["error"]
    lines = [f"error {err['code']}: {err['message']}"]
    if is_incompatible_benefit(result):
        lines.append("STOP ALL WORK. An active AWS Partner benefit blocks the Sandbox. Send the full text to the person who runs the probes.")
    probe.finish("FAIL", key_lines=lines)
    say("STOP RULE: P1, P2 and P3 must pass. Send the exact text above to the person who runs the probes.")
    return exit_code("FAIL")


if __name__ == "__main__":
    sys.exit(main())
