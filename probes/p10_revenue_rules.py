"""P10: the revenue rules, case by case. Each case records the real verdict.

(a) a second December entry of 70.00 for another opportunity   (cap)
(b) CREATE for 2026-11                                          (locked month)
(c) a task with an old revision                                 (conflict)
(d) an unknown opportunity                                      (not found)
(e) a percent with three decimals                               (local refusal?)
(g) 1 to 7 Jan 2027: UPDATE December from 40.00 to 41.00        (must complete)
(h) 1 to 7 Jan 2027: CREATE a new December entry                (open question)
(f) 8 Jan 2027 UTC or later: UPDATE December                    (locked)
Run one or more cases: python probes\\p10_revenue_rules.py a b c
"""
import sys
import uuid
from datetime import datetime, timezone

from _common import (Probe, SANDBOX, assert_sandbox_write, call, exit_code, load_fact, make_client, need_session, say)
from p09_revenue_entry import allocation, build_allocation_task, customer_account, wait_for_task

ALL_CASES = ["a", "b", "c", "d", "e", "f", "g", "h"]
WINDOW_OPEN = datetime(2027, 1, 1, tzinfo=timezone.utc)
WINDOW_CLOSED = datetime(2027, 1, 8, tzinfo=timezone.utc)
UNKNOWN_ENTITY = "O0000000001"


def due_cases(now: datetime) -> list[str]:
    cases = ["a", "b", "c", "d", "e"]
    if WINDOW_OPEN <= now < WINDOW_CLOSED:
        cases += ["g", "h"]
    if now >= WINDOW_CLOSED:
        cases += ["f"]
    return cases


def build_case(case: str, token: str, attribution_id: str, revision: str, own_opportunity: str,
               other_opportunity: str, account: str, allocation_id: str | None = None) -> dict:
    if case == "a":
        row = allocation("CREATE", other_opportunity, account, "70.00", 2026, 12)
    elif case == "b":
        row = allocation("CREATE", other_opportunity, account, "10.00", 2026, 11)
    elif case == "c":
        row = allocation("CREATE", other_opportunity, account, "10.00", 2027, 1)
    elif case == "d":
        row = allocation("CREATE", UNKNOWN_ENTITY, account, "10.00", 2026, 12)
    elif case == "e":
        row = allocation("CREATE", other_opportunity, account, "12.345", 2027, 1)
    elif case in ("f", "g"):
        row = allocation("UPDATE", own_opportunity, account, "41.00" if case == "g" else "42.00", 2026, 12,
                         allocation_id=allocation_id)
    elif case == "h":
        row = allocation("CREATE", other_opportunity, account, "5.00", 2026, 12)
    else:
        raise ValueError(f"Unknown case {case!r}")
    return build_allocation_task(token, attribution_id, revision, [row], f"probe P10 case {case}")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    session = need_session()
    if session is None:
        return 2
    now = datetime.now(timezone.utc)
    wanted = [a for a in argv if a in ALL_CASES] or due_cases(now)
    skipped = [c for c in wanted if c not in due_cases(now)]
    wanted = [c for c in wanted if c in due_cases(now)]
    for case in skipped:
        say(f"case {case} is not due yet or no longer allowed on this date; skipped")
    try:
        attribution_id = load_fact("P09", "attribution_id")
        own = load_fact("P04", "opportunity_id")
    except LookupError as exc:
        say(str(exc))
        return 2
    probe = Probe("P10", "revenue rules")
    revenue = make_client(session, "partnercentral-revenue-measurement")
    account = customer_account()
    other = _other_opportunity(probe, session, own)
    if other is None:
        probe.finish("UNKNOWN", key_lines=["Could not make a second opportunity for the cap case."])
        return exit_code("UNKNOWN")
    revision = _latest_revision(revenue, attribution_id)
    lines = []
    for case in wanted:
        allocation_id = None
        if case in ("f", "g"):
            try:
                allocation_id = load_fact("P09", "allocation_2026-12")
            except LookupError:
                lines.append(f"case {case}: no December allocation id saved by P9")
                continue
        use_revision = "1" if case == "c" else revision
        body = build_case(case, str(uuid.uuid4()), attribution_id, use_revision, own, other, account, allocation_id)
        assert_sandbox_write(body["Catalog"])
        started = call(revenue.start_revenue_attribution_allocations_task, **body)
        probe.step(f"case {case} start", body, started)
        if started["ok"]:
            done = wait_for_task(revenue, attribution_id)
            probe.step(f"case {case} result", {}, done)
            errors = [(e.get("ErrorCode"), e.get("ErrorMessage")) for e in (done.get("response") or {}).get("ErrorDetailList", [])]
            lines.append(f"case {case}: task {(done.get('response') or {}).get('Status')}; errors {errors}")
            revision = _latest_revision(revenue, attribution_id) or revision
        else:
            lines.append(f"case {case}: refused at start: {started['error']['code']}: {started['error']['message']}")
    probe.finish("PASS", key_lines=lines, decision="The fake follows these verdicts, not the guide's guesses.")
    return exit_code("PASS")


def _latest_revision(revenue, attribution_id: str) -> str | None:
    got = call(revenue.get_revenue_attribution, Catalog=SANDBOX, Identifier=attribution_id)
    return got["response"]["Revision"] if got["ok"] else None


def _other_opportunity(probe: Probe, session, own: str) -> str | None:
    """A second Sandbox opportunity, made through the P4 builder, for the cap case."""
    from p04_opportunity_life import build_create_opportunity
    from _common import utc_stamp
    selling = make_client(session, "partnercentral-selling")
    body = build_create_opportunity(str(uuid.uuid4()), "b" + utc_stamp())
    assert_sandbox_write(body["Catalog"])
    made = call(selling.create_opportunity, **body)
    probe.step("create second opportunity", body, made)
    return made["response"]["Id"] if made["ok"] else None


if __name__ == "__main__":
    sys.exit(main())
