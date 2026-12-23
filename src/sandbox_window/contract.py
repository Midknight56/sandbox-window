"""Contract checks: does the agent still answer the way we rely on. Run, save, compare with the last run."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import yaml
from botocore.exceptions import ClientError

from pckit import agent_reply
from pckit.approvals import approval_block
from pckit.errors import PcError

from . import paths
from .context import Context
from .errors_text import error_text

_SKIP_KEYS = {"type", "content", "text", "timestamp"}


def load_all() -> list[dict]:
    return [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(paths.contract_dir().glob("*.yaml"))]


def _results_dir(ctx: Context):
    path = ctx.settings.data_dir / "contract" / "results"
    path.mkdir(parents=True, exist_ok=True)
    return path


def last_report(ctx: Context) -> dict | None:
    files = sorted(_results_dir(ctx).glob("*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


@dataclass
class ContractReport:
    utc: str
    checks: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks)

    def text(self) -> str:
        lines = [f"Contract run {self.utc}."]
        for c in self.checks:
            lines.append(f"  {'PASS' if c['ok'] else 'FAIL'}  {c['contract']} step {c['step']}  {c['name']}  ({c['change']})")
        for name in self.skipped:
            lines.append(f"  SKIPPED  {name}: no seeded opportunity. Run sbw seed first.")
        lines.append("All checks pass." if self.ok and self.checks else ("No checks ran." if not self.checks else "Some checks fail."))
        return "\n".join(lines)

    def as_dict(self) -> dict:
        return {"utc": self.utc, "checks": self.checks, "skipped": self.skipped}


def approval_key_sets(raw: Any) -> list[set[str]]:
    """The keys of each approval request block, as the agent sent them (before we rename anything)."""
    inner = agent_reply._inner(raw or {})
    source = inner if inner is not None else (raw or {})
    found = []
    for block in source.get("content") or []:
        if block.get("type") != "tool_approval_request":
            continue
        data = {**block, **(block.get("content") or {})}
        if isinstance(data.get("text"), str):
            try:
                data = {**data, **json.loads(data["text"])}
            except ValueError:
                pass
        found.append(set(data) - _SKIP_KEYS)
    return found


def _evaluate(contract: str, step_no: int, expect: dict, turn, variables: dict) -> list[dict]:
    checks = []

    def add(name: str, ok: bool, observed: Any) -> None:
        checks.append({"contract": contract, "step": step_no, "name": name, "ok": bool(ok), "observed": observed})

    if "status" in expect:
        add("status", turn.status == expect["status"], turn.status)
    if "status_in" in expect:
        add("status_in", turn.status in expect["status_in"], turn.status)
    if "session_id_pattern" in expect:
        matched = bool(turn.session_id and re.match(expect["session_id_pattern"], turn.session_id))
        add("session_id_pattern", matched, matched)
    if "text_contains_any" in expect:
        wanted = [w.format(**variables) for w in expect["text_contains_any"]]
        hit = any(w in turn.text for w in wanted)
        add("text_contains_any", hit, hit)
    if "approval" in expect:
        groups = expect["approval"].get("has_keys_any", [])
        sets = approval_key_sets(turn.raw)
        ok = any(all(any(k in keys for k in group) for group in groups) for keys in sets)
        add("approval.has_keys_any", ok, sorted(sets[0]) if sets else [])
    return checks


def run(ctx: Context, only: str | None = None) -> ContractReport:
    contracts = load_all()
    if only:
        contracts = [c for c in contracts if c["name"] == only]
        if not contracts:
            raise KeyError(f"No contract named {only!r}.")
    previous = last_report(ctx)
    before = {(c["contract"], c["step"], c["name"]): c for c in (previous or {}).get("checks", [])}
    seeded = ctx.store.all("opportunity")
    variables = {"probe_opportunity": seeded[0]["remote_id"] if seeded else None,
                 "utc": ctx.now().strftime("%Y-%m-%d %H:%M UTC")}
    report = ContractReport(utc=datetime.now(timezone.utc).isoformat())
    for contract in contracts:
        if contract.get("needs_opportunity") and not variables["probe_opportunity"]:
            report.skipped.append(contract["name"])
            continue
        session_id, last = None, None
        for number, step in enumerate(contract["steps"], 1):
            try:
                if "say" in step:
                    content = [{"type": "text", "text": step["say"].format(**variables)}]
                else:
                    if last is None or not last.approvals:
                        report.checks.append({"contract": contract["name"], "step": number, "name": "approval to answer",
                                              "ok": False, "observed": "none"})
                        break
                    content = [approval_block(last.approvals[0].tool_use_id, step["decide"], step.get("message"))]
                last = ctx.agent.send_message(content, session_id=session_id)
            except (PcError, ClientError) as exc:
                report.checks.append({"contract": contract["name"], "step": number, "name": "call", "ok": False,
                                      "observed": error_text(exc)})
                break
            session_id = last.session_id or session_id
            report.checks += _evaluate(contract["name"], number, step.get("expect", {}), last, variables)
    for check in report.checks:
        old = before.get((check["contract"], check["step"], check["name"]))
        if old is None:
            check["change"] = "new"
        else:
            check["change"] = "same" if (old["ok"], old["observed"]) == (check["ok"], check["observed"]) else "changed"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    (_results_dir(ctx) / f"{stamp}.json").write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")
    return report
