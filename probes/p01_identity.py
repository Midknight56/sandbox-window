"""P1: who am I, and does a Sandbox partner exist. The AWS catalog must be refused."""
import json
import os
import sys
import uuid
from pathlib import Path

from _common import (Probe, SANDBOX, assert_sandbox_write, call, exit_code, make_client, need_session, say)

DEFAULT_LEGAL_NAME = "Example Partner Ltd"
CONTACT_FIELDS = ("FirstName", "LastName", "Email", "BusinessTitle")


def read_contact(path) -> dict:
    """The alliance lead contact, from a small JSON file. The file is not in git."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = [f for f in CONTACT_FIELDS if not data.get(f)]
    if missing:
        raise ValueError(f"Contact file lacks: {', '.join(missing)}")
    return {f: data[f] for f in CONTACT_FIELDS}


def partner_legal_name() -> str:
    """The legal name for a new Sandbox partner: set PCKIT_PARTNER_LEGAL_NAME, or the neutral default is used."""
    return os.environ.get("PCKIT_PARTNER_LEGAL_NAME", "").strip() or DEFAULT_LEGAL_NAME


def build_create_partner(contact: dict, token: str, legal_name: str | None = None) -> dict:
    legal_name = legal_name or partner_legal_name()
    missing = [f for f in CONTACT_FIELDS if not contact.get(f)]
    if missing:
        raise ValueError(f"Contact lacks: {', '.join(missing)}")
    return {"Catalog": SANDBOX, "ClientToken": token, "LegalName": legal_name,
            "PrimarySolutionType": "SOFTWARE_PRODUCTS",
            "AllianceLeadContact": {f: contact[f] for f in CONTACT_FIELDS},
            "EmailVerificationCode": "123456"}


def is_access_denied(result: dict) -> bool:
    return (not result.get("ok")) and (result.get("error") or {}).get("code") in ("AccessDeniedException", "AccessDenied")


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P01", "identity and partner")
    sts, account = make_client(session, "sts"), make_client(session, "partnercentral-account")

    who = call(sts.get_caller_identity)
    probe.step("sts get_caller_identity", {}, who)
    lines = []
    verdict = "FAIL"
    if not who["ok"]:
        return _end(probe, "FAIL", ["Identity call failed. See the out file."])
    expected = os.environ.get("PCKIT_EXPECT_ACCOUNT")
    if expected and who["response"]["Account"] != expected:
        return _end(probe, "FAIL", ["The key belongs to a different account than PCKIT_EXPECT_ACCOUNT."])
    lines.append("identity read" + (" and matches the expected account" if expected else " (no expected account set)"))

    assert_sandbox_write(SANDBOX)
    listing = call(account.list_partners, Catalog=SANDBOX)
    probe.step("list_partners Sandbox", {"Catalog": SANDBOX}, listing)
    partners = (listing.get("response") or {}).get("PartnerSummaryList", [])
    if listing["ok"] and not partners:
        lead_file = os.environ.get("PCKIT_ALLIANCE_LEAD_FILE")
        if not lead_file:
            return _end(probe, "UNKNOWN", ["No Sandbox partner yet. Set PCKIT_ALLIANCE_LEAD_FILE to a JSON file with "
                                           "FirstName, LastName, Email, BusinessTitle, then run again."])
        body = build_create_partner(read_contact(lead_file), str(uuid.uuid4()))
        created = call(account.create_partner, **body)
        probe.step("create_partner Sandbox", {k: v for k, v in body.items() if k != "AllianceLeadContact"}, created)
        listing = call(account.list_partners, Catalog=SANDBOX)
        probe.step("list_partners Sandbox again", {"Catalog": SANDBOX}, listing)
        partners = (listing.get("response") or {}).get("PartnerSummaryList", [])
    has_partner = bool(partners)
    lines.append(f"Sandbox partners found: {len(partners)}")

    # A read of the live catalog. The key must be refused. This is the proof it is Sandbox only.
    live = call(account.list_partners, Catalog="AWS")
    probe.step("list_partners AWS (must be refused)", {"Catalog": "AWS"}, live)
    refused = is_access_denied(live)
    lines.append("AWS catalog refused: " + ("yes" if refused else "NO"))
    if live["ok"]:
        lines.append("URGENT: the key can read the AWS catalog. Tell the person who runs the probes now.")
    verdict = "PASS" if has_partner and refused else "FAIL"
    return _end(probe, verdict, lines)


def _end(probe: Probe, verdict: str, lines: list[str]) -> int:
    probe.finish(verdict, decision="P1 must pass before any other probe." if verdict != "PASS" else "", key_lines=lines)
    if verdict != "PASS":
        say("STOP RULE: P1, P2 and P3 must pass. Send the exact text above to the person who runs the probes.")
    return exit_code(verdict)


if __name__ == "__main__":
    sys.exit(main())
