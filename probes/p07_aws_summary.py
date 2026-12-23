"""P7: what does AWS know about the opportunity. Decides if any screen may show a score."""
import sys

from _common import Probe, SANDBOX, call, exit_code, load_fact, make_client, need_session, say


def build_summary(opportunity_id: str) -> dict:
    return {"Catalog": SANDBOX, "RelatedOpportunityIdentifier": opportunity_id}


def read_summary(response: dict) -> dict:
    quality = ((response.get("Insights") or {}).get("OpportunityQuality") or {})
    return {"has_score": "Score" in quality, "has_cosell_motion": "CosellMotion" in response}


def main() -> int:
    session = need_session()
    if session is None:
        return 2
    try:
        opp_id = load_fact("P04", "opportunity_id")
    except LookupError as exc:
        say(str(exc))
        return 2
    probe = Probe("P07", "AWS opportunity summary")
    selling = make_client(session, "partnercentral-selling")
    result = call(selling.get_aws_opportunity_summary, **build_summary(opp_id))
    probe.step("get_aws_opportunity_summary", build_summary(opp_id), result)
    if not result["ok"]:
        probe.finish("FAIL", key_lines=[f"{result['error']['code']}: {result['error']['message']}"],
                     decision="No screen shows a score.")
        return exit_code("FAIL")
    seen = read_summary(result["response"])
    probe.fact("summary", seen)
    probe.finish("PASS", key_lines=[f"Insights.OpportunityQuality.Score present: {seen['has_score']}",
                                    f"CosellMotion present: {seen['has_cosell_motion']}"],
                 decision="A screen may show a score only if the score is present.")
    return exit_code("PASS")


if __name__ == "__main__":
    sys.exit(main())
