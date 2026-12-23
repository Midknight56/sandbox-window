"""P12: read the benefits board data."""
import sys

from _common import Probe, SANDBOX, call, exit_code, make_client, need_session


def build_list_benefits() -> dict:
    return {"Catalog": SANDBOX}


def build_list_applications() -> dict:
    return {"Catalog": SANDBOX}


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P12", "benefits read")
    benefits = make_client(session, "partnercentral-benefits")
    a = call(benefits.list_benefits, **build_list_benefits())
    probe.step("list_benefits", build_list_benefits(), a)
    b = call(benefits.list_benefit_applications, **build_list_applications())
    probe.step("list_benefit_applications", build_list_applications(), b)
    lines = [f"list_benefits: {'ok, ' + str(len(a['response'].get('BenefitSummaries', []))) + ' rows' if a['ok'] else a['error']['code']}",
             f"list_benefit_applications: {'ok, ' + str(len(b['response'].get('BenefitApplicationSummaries', []))) + ' rows' if b['ok'] else b['error']['code']}"]
    verdict = "PASS" if a["ok"] and b["ok"] else "FAIL"
    probe.finish(verdict, key_lines=lines, decision="Board data only.")
    return exit_code(verdict)


if __name__ == "__main__":
    sys.exit(main())
