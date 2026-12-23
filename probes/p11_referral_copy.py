"""P11: can the Sandbox copy an AWS referral. Decides if a referral inbox can be built."""
import sys
import uuid

from _common import (Probe, SANDBOX, assert_sandbox_write, call, exit_code, make_client, need_session, utc_stamp)
from p04_opportunity_life import build_create_opportunity


def build_referral(token: str, stamp: str) -> dict:
    body = build_create_opportunity(token, "r" + stamp)
    body["Origin"] = "AWS Referral"
    body["Customer"]["Account"]["CompanyName"] = "Probe Referral Works (fictional)"
    body["Customer"]["Account"]["Address"]["PostalCode"] = "75001"
    return body


def build_list_invitations() -> dict:
    return {"Catalog": SANDBOX, "ParticipantType": "RECEIVER", "Status": ["PENDING"]}


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P11", "referral copy")
    selling = make_client(session, "partnercentral-selling")
    body = build_referral(str(uuid.uuid4()), utc_stamp())
    assert_sandbox_write(body["Catalog"])
    made = call(selling.create_opportunity, **body)
    probe.step("create_opportunity Origin=AWS Referral", body, made)
    listed = call(selling.list_engagement_invitations, **build_list_invitations())
    probe.step("list_engagement_invitations RECEIVER PENDING", build_list_invitations(), listed)
    count = len((listed.get("response") or {}).get("EngagementInvitationSummaries", []))
    lines = [f"create with AWS Referral: {'ok' if made['ok'] else made['error']['code'] + ': ' + str(made['error']['message'])}",
             f"pending invitations received: {count}"]
    if made["ok"]:
        probe.fact("referral_opportunity_id", made["response"]["Id"])
    verdict = "PASS" if made["ok"] and listed["ok"] and count > 0 else "FAIL"
    probe.finish(verdict, key_lines=lines,
                 decision="" if verdict == "PASS" else "A referral inbox cannot be built from the Sandbox copy.")
    return exit_code(verdict)


if __name__ == "__main__":
    sys.exit(main())
