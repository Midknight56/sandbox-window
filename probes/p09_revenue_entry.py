"""P9: revenue measurement entries for two months. Must run before 1 Jan 2027, 00:00 UTC."""
import calendar
import os
import sys
import time
import uuid
from datetime import datetime, timezone

from _common import (Probe, SANDBOX, assert_sandbox_write, call, exit_code, load_fact, make_client, need_session, say)

# The deadline: 1 Jan 2027, 00:00 UTC.
DEADLINE_UTC = datetime(2027, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
DEFAULT_CUSTOMER_ACCOUNT = "123456789012"  # the AWS documentation's example account number


def month_range(year: int, month: int) -> tuple[str, str]:
    last = calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"


def customer_account(env=None) -> str:
    env = os.environ if env is None else env
    return env.get("PCKIT_PROBE_CUSTOMER_ACCOUNT", DEFAULT_CUSTOMER_ACCOUNT)


def deadline_passed(now: datetime | None = None) -> bool:
    return (now or datetime.now(timezone.utc)) >= DEADLINE_UTC


def build_create_attribution(token: str, name: str, description: str = "Probe attribution") -> dict:
    return {"Catalog": SANDBOX, "ClientToken": token, "Name": name, "TenancyModel": "MULTI_TENANT",
            "Description": description}


def allocation(action: str, entity_id: str, account: str, percent: str, year: int, month: int,
               allocation_id: str | None = None) -> dict:
    first, last = month_range(year, month)
    row = {"Action": action, "EntityType": "OPPORTUNITY", "EntityIdentifier": entity_id,
           "CustomerAwsAccountId": account, "RevenueSharePercent": percent,
           "EffectiveFrom": first, "EffectiveUntil": last}
    if action == "UPDATE":
        if not allocation_id:
            raise ValueError("An UPDATE row needs RevenueAttributionAllocationId.")
        row["RevenueAttributionAllocationId"] = allocation_id
    return row


def build_allocation_task(token: str, attribution_id: str, revision: str, rows: list[dict], description: str) -> dict:
    return {"Catalog": SANDBOX, "RevenueAttributionIdentifier": attribution_id,
            "RevenueAttributionRevision": revision, "ClientToken": token,
            "Description": description, "RevenueShareAllocations": rows}


def wait_for_task(revenue, attribution_id: str, poll_seconds: int = 5, max_seconds: int = 300,
                  sleep=time.sleep) -> dict:
    """Poll until COMPLETE or FAILED. The task read takes only the attribution id."""
    waited, result = 0, None
    while waited <= max_seconds:
        result = call(revenue.get_revenue_attribution_allocations_task, Catalog=SANDBOX,
                      RevenueAttributionIdentifier=attribution_id)
        if not result["ok"] or result["response"].get("Status") in ("COMPLETE", "FAILED"):
            return result
        sleep(poll_seconds)
        waited += poll_seconds
    return result


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    if deadline_passed():
        say("The deadline for P9 (1 Jan 2027, 00:00 UTC) has passed. The December entry cannot be made now.")
        return 2
    try:
        opp_id = load_fact("P04", "opportunity_id")
    except LookupError as exc:
        say(str(exc))
        return 2
    probe = Probe("P09", "revenue entry")
    revenue = make_client(session, "partnercentral-revenue-measurement")
    account = customer_account()
    body = build_create_attribution(str(uuid.uuid4()), "Harbour Loom Suite (fictional)")
    assert_sandbox_write(body["Catalog"])
    made = call(revenue.create_revenue_attribution, **body)
    probe.step("create_revenue_attribution", body, made)
    if not made["ok"]:
        probe.finish("FAIL", key_lines=[f"{made['error']['code']}: {made['error']['message']}"])
        return exit_code("FAIL")
    attribution_id, revision = made["response"]["Id"], made["response"]["Revision"]
    probe.fact("attribution_id", attribution_id)
    probe.fact("revision", revision)
    lines = [f"attribution made: {attribution_id} revision {revision}"]
    for year, month in ((2026, 12), (2027, 1)):
        task = build_allocation_task(str(uuid.uuid4()), attribution_id, revision,
                                     [allocation("CREATE", opp_id, account, "40.00", year, month)], "probe P9")
        started = call(revenue.start_revenue_attribution_allocations_task, **task)
        probe.step(f"start allocations {year}-{month:02d}", task, started)
        if not started["ok"]:
            lines.append(f"{year}-{month:02d} refused: {started['error']['code']}")
            continue
        done = wait_for_task(revenue, attribution_id)
        probe.step(f"task result {year}-{month:02d}", {}, done)
        lines.append(f"{year}-{month:02d} task: {(done.get('response') or {}).get('Status')}")
        # The revision moves after each task. Read it again for the next one.
        latest = call(revenue.get_revenue_attribution, Catalog=SANDBOX, Identifier=attribution_id)
        probe.step("get_revenue_attribution", {"Identifier": attribution_id}, latest)
        if latest["ok"]:
            revision = latest["response"]["Revision"]
    listed = call(revenue.list_revenue_attribution_allocations, Catalog=SANDBOX,
                  RevenueAttributionIdentifier=attribution_id)
    probe.step("list_revenue_attribution_allocations", {}, listed)
    rows = (listed.get("response") or {}).get("RevenueAttributionAllocationSummaries", [])
    months = sorted({r["EffectiveFrom"][:7] for r in rows})
    for row in rows:
        probe.fact(f"allocation_{row['EffectiveFrom'][:7]}", row["RevenueAttributionAllocationId"])
    lines.append(f"entries found for months: {months}")
    ok = months == ["2026-12", "2027-01"]
    probe.finish("PASS" if ok else "FAIL", key_lines=lines)
    return exit_code("PASS" if ok else "FAIL")


if __name__ == "__main__":
    sys.exit(main())
