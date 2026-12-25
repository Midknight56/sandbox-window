"""P4: the life of one opportunity by API: create, read, link, submit, approve (copy), launch."""
import copy
import json
import sys
import uuid
from pathlib import Path

from _common import (OUT_DIR, Probe, SANDBOX, assert_sandbox_write, call, exit_code, make_client,
                     need_session, save, say, utc_stamp)

SOLUTION_ID = "S-1234567"
SERVER_FIELDS = ("Arn", "CreatedDate", "OpportunityTeam", "RelatedEntityIdentifiers", "ResponseMetadata")
MAX_ROUNDS = 15
# Values taken from the service definition (Project.CustomerUseCase lists the valid ones).
LAUNCH_DEFAULTS = {
    "Project.CustomerUseCase": "AI Machine Learning and Analytics",
    "Project.SalesActivities": ["Initialized discussions with customer"],
    "Customer.Account.Address.StateOrRegion": "Texas",
}
PROBLEM = ("The buyer runs its order desk by hand and loses about a day each week to re-keying. "
           "It needs a hosted tool before the next planning cycle, and the current vendor contract ends in March.")


def build_create_opportunity(token: str, stamp: str) -> dict:
    identifier = f"sbw:probe:{stamp}"
    if len(identifier) > 64:
        raise ValueError("PartnerOpportunityIdentifier is longer than 64 characters")
    return {
        "Catalog": SANDBOX,
        "ClientToken": token,
        "PartnerOpportunityIdentifier": identifier,
        "Origin": "Partner Referral",
        "OpportunityType": "Net New Business",
        "PrimaryNeedsFromAws": ["Co-Sell - Technical Consultation"],
        "Customer": {"Account": {
            "CompanyName": "Probe Harbour Loom (fictional)",
            "WebsiteUrl": "https://example.com",
            "Industry": "Professional Services",
            "Address": {"CountryCode": "US", "StateOrRegion": "Texas"},
        }},
        "Project": {
            "Title": "Probe project",
            "CustomerBusinessProblem": PROBLEM,
            "DeliveryModels": ["SaaS or PaaS"],
            "CustomerUseCase": "AI Machine Learning and Analytics",
            "SalesActivities": ["Initialized discussions with customer"],
            "ExpectedCustomerSpend": [{"Amount": "1000.00", "CurrencyCode": "USD",
                                       "Frequency": "Monthly", "TargetCompany": "AWS"}],
        },
        "LifeCycle": {"Stage": "Prospect", "TargetCloseDate": "2027-03-31", "NextSteps": "Probe step."},
    }


def build_associate(opportunity_id: str, solution_id: str = SOLUTION_ID) -> dict:
    return {"Catalog": SANDBOX, "OpportunityIdentifier": opportunity_id,
            "RelatedEntityType": "Solutions", "RelatedEntityIdentifier": solution_id}


def build_start_engagement(token: str, opportunity_id: str) -> dict:
    return {"Catalog": SANDBOX, "ClientToken": token, "Identifier": opportunity_id,
            "AwsSubmission": {"InvolvementType": "Co-Sell", "Visibility": "Full"}}


def _update_base(record: dict) -> dict:
    body = copy.deepcopy({k: v for k, v in record.items() if k not in SERVER_FIELDS})
    body["Identifier"] = body.pop("Id")
    return body


def build_approval_copy(record: dict) -> dict:
    """The guide's way to copy an AWS review in the Sandbox: send the record back as Approved."""
    body = _update_base(record)
    body.setdefault("LifeCycle", {})["ReviewStatus"] = "Approved"
    return body


def build_launch_attempt(record: dict) -> dict:
    """A full copy of the record asking for the Launched stage. An update replaces the record,
    so a body that holds only the stage is refused (seen 22 Dec 2026: fields reported as not editable)."""
    body = _update_base(record)
    body.setdefault("LifeCycle", {})["Stage"] = "Launched"
    return body


def _pascal(name: str) -> str:
    return ".".join(part[:1].upper() + part[1:] for part in name.split("."))


def fields_from_error(error: dict) -> list[str]:
    """Field names a ValidationException lists in its ErrorList, as request paths, no repeats."""
    items = ((error or {}).get("response") or {}).get("ErrorList") or []
    seen: list[str] = []
    for item in items:
        name = item.get("FieldName")
        if name and _pascal(name) not in seen:
            seen.append(_pascal(name))
    return seen


def get_path(data: dict, path: str):
    node = data
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def set_path(data: dict, path: str, value) -> None:
    parts = path.split(".")
    node = data
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def add_field(body: dict, path: str, value) -> dict:
    out = copy.deepcopy(body)
    set_path(out, path, value)
    return out


def _fresh(selling, opp_id: str) -> dict:
    return call(selling.get_opportunity, Catalog=SANDBOX, Identifier=opp_id)


def discover_launch(probe: Probe, selling, opp_id: str) -> dict:
    """Ask for Launched with a full copy, then add the fields the refusal names, one at a time.
    A value comes from the record, then from LAUNCH_DEFAULTS. A solution cannot be added by an update."""
    refusals, added = [], []
    got = _fresh(selling, opp_id)
    if not got["ok"]:
        return {"accepted": False, "refusals": [got["error"]], "added": added}
    record = got["response"]
    body = build_launch_attempt(record)
    for round_no in range(1, MAX_ROUNDS + 1):
        assert_sandbox_write(body["Catalog"])
        result = call(selling.update_opportunity, **body)
        probe.step(f"update to Launched, round {round_no}", body, result)
        if result["ok"]:
            return {"accepted": True, "refusals": refusals, "added": added, "smallest_body": body}
        refusals.append(result["error"])
        wanted = [f for f in fields_from_error(result["error"])
                  if get_path(body, f) is None and not f.startswith("RelatedEntityIdentifiers")]
        if not wanted:
            break
        path = wanted[0]
        value = get_path(record, path) or LAUNCH_DEFAULTS.get(path)
        if value is None:
            added.append({"path": path, "value": None, "note": "no value known; needs a human choice"})
            break
        body = add_field(body, path, value)
        added.append({"path": path, "value": value})
        got = _fresh(selling, opp_id)
        if got["ok"]:
            record = got["response"]
            body["LastModifiedDate"] = record["LastModifiedDate"]
    return {"accepted": False, "refusals": refusals, "added": added}


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P04", "opportunity life by API")
    selling = make_client(session, "partnercentral-selling")
    lines = []

    body = build_create_opportunity(str(uuid.uuid4()), utc_stamp())
    assert_sandbox_write(body["Catalog"])
    created = call(selling.create_opportunity, **body)
    probe.step("create_opportunity", body, created)
    if not created["ok"]:
        lines.append(f"create refused: {created['error']['code']}: {created['error']['message']}")
        lines.append("The error lists every bad field. Fix the body and record the allowed values.")
        probe.finish("FAIL", key_lines=lines)
        return exit_code("FAIL")
    opp_id = created["response"]["Id"]
    probe.fact("opportunity_id", opp_id)
    lines.append(f"created {opp_id}")

    got = _fresh(selling, opp_id)
    probe.step("get_opportunity", {"Identifier": opp_id}, got)

    sols = call(selling.list_solutions, Catalog=SANDBOX)
    probe.step("list_solutions", {"Catalog": SANDBOX}, sols)
    found = [x["Id"] for x in (sols.get("response") or {}).get("SolutionSummaries", [])]
    probe.fact("sandbox_solutions", found)
    assoc_body = build_associate(opp_id, found[0] if found else SOLUTION_ID)
    assoc = call(selling.associate_opportunity, **assoc_body)
    probe.step("associate_opportunity", assoc_body, assoc)
    lines.append(f"associate: {'ok' if assoc['ok'] else assoc['error']['code']}")

    start_body = build_start_engagement(str(uuid.uuid4()), opp_id)
    started = call(selling.start_engagement_from_opportunity_task, **start_body)
    probe.step("start_engagement_from_opportunity_task", start_body, started)
    lines.append(f"co-sell submit: {'ok' if started['ok'] else started['error']['code']}")

    got = _fresh(selling, opp_id)
    if got["ok"]:
        approval = build_approval_copy(got["response"])
        approved = call(selling.update_opportunity, **approval)
        probe.step("update_opportunity (approval copy)", approval, approved)
        lines.append(f"approval copy: {'ok' if approved['ok'] else approved['error']['code']}")

    launch = discover_launch(probe, selling, opp_id)
    probe.fact("launch", launch)
    if launch["accepted"]:
        path = OUT_DIR / "launched-requirements.json"
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"smallest_accepted_body": launch["smallest_body"], "added": launch["added"],
                                    "refusals": launch["refusals"]}, indent=2, default=str), encoding="utf-8")
        lines.append(f"Launched accepted with {len(launch['added'])} added field(s). Saved {path.name}")
        verdict = "PASS"
    else:
        save("launched-refusals", launch)
        lines.append("Launched was not accepted. Refusals saved. The first unresolved field needs a human choice.")
        verdict = "UNKNOWN"
    probe.finish(verdict, decision="a tool that launches deals would be built from launched-requirements.json.", key_lines=lines)
    return exit_code(verdict)


if __name__ == "__main__":
    sys.exit(main())
