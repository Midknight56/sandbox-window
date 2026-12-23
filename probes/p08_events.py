"""P8: do opportunity events reach a queue. Runs only with a yes from the person who runs the probes (PCKIT_P8_YES=yes).

Makes one queue and one rule, both named pc-sandbox-events, in us-east-1. Use --teardown to remove them.
"""
import json
import os
import sys
import time
import uuid

from _common import (Probe, SANDBOX, assert_sandbox_write, call, exit_code, load_fact, make_client, need_session, say)

NAME = "pc-sandbox-events"
RULE_PATTERN = '{"source":["aws.partnercentral-selling"],"detail":{"catalog":["Sandbox"]}}'
WATCH_SECONDS = 60


def has_yes(env=None) -> bool:
    env = os.environ if env is None else env
    return env.get("PCKIT_P8_YES") == "yes"


def build_queue_policy(queue_arn: str, rule_arn: str) -> str:
    return json.dumps({
        "Version": "2012-10-17",
        "Statement": [{
            "Sid": "AllowRuleToSend",
            "Effect": "Allow",
            "Principal": {"Service": "events.amazonaws.com"},
            "Action": "sqs:SendMessage",
            "Resource": queue_arn,
            "Condition": {"ArnEquals": {"aws:SourceArn": rule_arn}},
        }],
    })


def build_update(record: dict, next_steps: str) -> dict:
    """An update replaces the record (probe P4), so send a full copy with the one change."""
    from p04_opportunity_life import _update_base
    body = _update_base(record)
    body.setdefault("LifeCycle", {})["NextSteps"] = next_steps
    return body


def teardown(probe: Probe, events, sqs) -> list[str]:
    lines = []
    r = call(events.remove_targets, Rule=NAME, Ids=["queue"])
    probe.step("remove_targets", {"Rule": NAME}, r)
    r = call(events.delete_rule, Name=NAME)
    probe.step("delete_rule", {"Name": NAME}, r)
    lines.append(f"rule removed: {r['ok']}")
    url = call(sqs.get_queue_url, QueueName=NAME)
    if url["ok"]:
        r = call(sqs.delete_queue, QueueUrl=url["response"]["QueueUrl"])
        probe.step("delete_queue", {"QueueName": NAME}, r)
        lines.append(f"queue removed: {r['ok']}")
    return lines


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not has_yes():
        say("P8 creates one queue and one rule. It needs a yes from the person who runs the probes: set PCKIT_P8_YES=yes.")
        say("Without it, the event list polls list_opportunities with LastModifiedDate.AfterLastModifiedDate.")
        return 2
    session = need_session()
    if session is None:
        return 2
    probe = Probe("P08", "events")
    events, sqs = make_client(session, "events"), make_client(session, "sqs")
    selling = make_client(session, "partnercentral-selling")
    if "--teardown" in argv:
        lines = teardown(probe, events, sqs)
        probe.finish("UNKNOWN", key_lines=lines, decision="Events resources removed.")
        return exit_code("UNKNOWN")
    try:
        opp_id = load_fact("P04", "opportunity_id")
    except LookupError as exc:
        say(str(exc))
        return 2

    q = call(sqs.create_queue, QueueName=NAME)
    probe.step("create_queue", {"QueueName": NAME}, q)
    if not q["ok"]:
        probe.finish("FAIL", key_lines=[f"create_queue: {q['error']['code']}: {q['error']['message']}"],
                     decision="Fall back to polling.")
        return exit_code("FAIL")
    url = q["response"]["QueueUrl"]
    attrs = call(sqs.get_queue_attributes, QueueUrl=url, AttributeNames=["QueueArn"])
    probe.step("get_queue_attributes", {"QueueUrl": url}, attrs)
    queue_arn = attrs["response"]["Attributes"]["QueueArn"]
    rule = call(events.put_rule, Name=NAME, EventPattern=RULE_PATTERN, State="ENABLED")
    probe.step("put_rule", {"Name": NAME, "EventPattern": RULE_PATTERN}, rule)
    if not rule["ok"]:
        probe.finish("FAIL", key_lines=[f"put_rule: {rule['error']['code']}"], decision="Fall back to polling.")
        return exit_code("FAIL")
    rule_arn = rule["response"]["RuleArn"]
    pol = call(sqs.set_queue_attributes, QueueUrl=url, Attributes={"Policy": build_queue_policy(queue_arn, rule_arn)})
    probe.step("set_queue_attributes", {"QueueUrl": url}, pol)
    tgt = call(events.put_targets, Rule=NAME, Targets=[{"Id": "queue", "Arn": queue_arn}])
    probe.step("put_targets", {"Rule": NAME}, tgt)

    got = call(selling.get_opportunity, Catalog=SANDBOX, Identifier=opp_id)
    probe.step("get_opportunity", {"Identifier": opp_id}, got)
    if got["ok"]:
        body = build_update(got["response"], f"Event probe {uuid.uuid4().hex[:6]}.")
        assert_sandbox_write(body["Catalog"])
        upd = call(selling.update_opportunity, **body)
        probe.step("update_opportunity", body, upd)

    seen, deadline = [], time.monotonic() + WATCH_SECONDS
    while time.monotonic() < deadline:
        r = call(sqs.receive_message, QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=10)
        for m in (r.get("response") or {}).get("Messages", []):
            seen.append(m.get("Body"))
            call(sqs.delete_message, QueueUrl=url, ReceiptHandle=m["ReceiptHandle"])
    probe.step("messages seen", {"seconds": WATCH_SECONDS}, {"ok": bool(seen), "count": len(seen), "bodies": seen})
    verdict = "PASS" if seen else "FAIL"
    probe.finish(verdict, key_lines=[f"events received in {WATCH_SECONDS} s: {len(seen)}"],
                 decision="" if seen else "Events do not arrive. The event list polls instead.")
    return exit_code(verdict)


if __name__ == "__main__":
    sys.exit(main())
