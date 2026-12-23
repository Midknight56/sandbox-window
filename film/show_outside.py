"""Print the outside check results as a short table. Every number is read from the results file."""
import json
import sys

d = json.load(open(sys.argv[1], encoding="utf-8"))
live, rep = d["contract_live"], d["replays"]
print(f"Outside check of {d['date']}, catalog {d['catalog']}")
print(f"  live contract cases on the real Sandbox: {live['matched']} matched, {live['skipped']} refused by AWS, {live['wrong']} wrong")
for case in live["cases"]:
    if case["status"] != "matched":
        print(f"    {case['case']}: {case['reason'][:92]}")
n = rep["total"]
r_matched = sum(r["matched"] == r["steps"] and not r["wrong"] for r in rep["recordings"])
r_wrong = sum(r["wrong"] for r in rep["recordings"])
print(f"  replay pages against the recorded agent sessions: {r_matched} of {n} matched, {r_wrong} wrong")
matched = live["matched"] + r_matched
refused = live["skipped"]
wrong = live["wrong"] + r_wrong
print(f"  total: {matched + refused + wrong} checks, {matched} matched, {refused} refused, {wrong} wrong")
