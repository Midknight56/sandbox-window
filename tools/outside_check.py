"""Check that each replay page matches the agent session it was made from, and save the results.

Usage:
    python tools/outside_check.py --sessions .pckit/sessions --contract-xml contract.xml --out docs/outside-check/results-DATE.json

For each recorded session the recording is read again by a second, separate reader. The replay is exported
and opened in a headless browser, every step is shown, and the text on the page is compared with what the
recording says (with 12 digit numbers masked). A miss is kept and reported. No network use.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pckit import redact  # noqa: E402
from sandbox_window import replay_export  # noqa: E402

SKIP_REASON = {
    "test_contract_cap": "Needs a Launched opportunity. The Sandbox refused every solution (\"added to the opportunity is not Valid\"), so none can reach Launched. A revenue entry then fails: \"The opportunity must be in the Launched stage.\"",
    "test_contract_lock": "Needs a Launched opportunity. The Sandbox refused every solution (\"added to the opportunity is not Valid\"), so none can reach Launched. A revenue entry then fails: \"The opportunity must be in the Launched stage.\"",
}


def expected_steps(jsonl: Path) -> dict:
    """What the recording says, read without the replay code: the texts on each side, in order."""
    you, aws = [], []
    for raw in jsonl.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        line = json.loads(raw)
        if line.get("operation") != "tools/call:sendMessage":
            continue
        for block in line["request"]["params"]["arguments"].get("content", []):
            if block.get("type") == "text":
                you.append(redact.mask_text(block["text"]))
        answer = json.loads(line["response"]["content"][0]["text"])
        parts = []
        for block in answer.get("content", []):
            if block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif block.get("type") == "ASSISTANT_RESPONSE":
                parts.append((block.get("content") or {}).get("text", ""))
        if parts:
            aws.append(redact.mask_text("\n".join(parts)))
    return {"you": you, "aws": aws}


def shown_steps(jsonl: Path) -> dict:
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as tmp:
        out = replay_export.export(jsonl, tmp)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto((out / "index.html").as_uri())
            page.click('[data-testid="all"]')
            side = {name: page.eval_on_selector_all(f'#{ident} .msg', "els => els.map(e => e.textContent)")
                    for name, ident in (("you", "you"), ("aws", "aws"))}
            browser.close()
    return side


def norm(text: str) -> str:
    return " ".join(text.split())


def compare(jsonl: Path) -> dict:
    want, got = expected_steps(jsonl), shown_steps(jsonl)
    steps, misses = 0, []
    for side in ("you", "aws"):
        a, b = [norm(t) for t in want[side]], [norm(t) for t in got[side]]
        for i in range(max(len(a), len(b))):
            steps += 1
            if i >= len(a) or i >= len(b) or a[i] != b[i]:
                misses.append({"side": side, "step": i + 1, "recorded": a[i] if i < len(a) else None, "shown": b[i] if i < len(b) else None})
    return {"steps": steps, "matched": steps - len(misses), "wrong": len(misses), "misses": misses}


def contract_cases(xml_path: Path) -> list[dict]:
    cases = []
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        name = case.get("name", "")
        if "[live]" not in name:
            continue
        base = name.split("[")[0]
        skipped, failed = case.find("skipped"), case.find("failure") is not None or case.find("error") is not None
        status = "skipped" if skipped is not None else ("wrong" if failed else "matched")
        row = {"case": base, "status": status}
        if status == "skipped":
            row["reason"] = SKIP_REASON.get(base, skipped.get("message", ""))
        cases.append(row)
    return cases


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", required=True)
    ap.add_argument("--contract-xml", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    cases = contract_cases(Path(args.contract_xml))
    replays = []
    for jsonl in sorted(Path(args.sessions).glob("*.jsonl")):
        result = compare(jsonl)
        replays.append({"recording": jsonl.stem, **result})
    result = {
        "date": date.today().isoformat(),
        "catalog": "Sandbox",
        "contract_live": {"cases": cases,
                          "matched": sum(c["status"] == "matched" for c in cases),
                          "wrong": sum(c["status"] == "wrong" for c in cases),
                          "skipped": sum(c["status"] == "skipped" for c in cases)},
        "replays": {"recordings": replays,
                    "total": len(replays),
                    "matched": sum(r["wrong"] == 0 for r in replays),
                    "wrong": sum(r["wrong"] > 0 for r in replays)},
    }
    text = json.dumps(redact.mask_obj(result), indent=2, ensure_ascii=False)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 1 if result["contract_live"]["wrong"] or result["replays"]["wrong"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
