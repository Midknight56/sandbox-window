"""`sbw tidy`: close the Sandbox records that are not part of the seed set.

There is no delete for an opportunity, so a record is moved out of the way with Closed Lost and a reason
(see pckit.tidy). Dry run unless `yes`. Only the Sandbox catalog. A record of the seed set is never touched.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from pckit import guard, selling
from pckit import tidy as kit
from pckit.errors import PcError

from . import fixtures
from .context import Context


def seed_identifiers(ctx: Context) -> set[str]:
    """The partner identifiers of every shipped fixture: the current seed set."""
    out: set[str] = set()
    for name in fixtures.available():
        fx = fixtures.load(fixtures.find(name), now=ctx.now)
        out |= {fixtures.identifier(fx.name, op.key) for op in fx.opportunities}
    return out


@dataclass
class TidyReport:
    yes: bool
    kept: int = 0
    candidates: list[dict] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)

    def _line(self, record: dict) -> str:
        life = record.get("LifeCycle", {})
        company = record.get("Customer", {}).get("Account", {}).get("CompanyName", "")
        return (f"  {record['Id']:<12} {life.get('Stage', ''):<21} {life.get('ReviewStatus', ''):<19} {company}  "
                f"{record.get('PartnerOpportunityIdentifier', '')}")

    def text(self) -> str:
        n = len(self.candidates)
        if n == 0:
            return "Nothing to tidy. Every record is in the seed set or already closed."
        noun = "record" if n == 1 else "records"
        verb = "is" if n == 1 else "are"
        lines = [f"{n} {noun} {verb} not in the seed set ({self.kept} kept).", *map(self._line, self.candidates)]
        if not self.yes:
            lines.append(f"Nothing was changed. Add --yes to close {n} {noun}.")
            return "\n".join(lines)
        closed = [r for r in self.results if r.get("closed")]
        failed = [r for r in self.results if r.get("error")]
        lines.append(f"Closed {len(closed)}. Failed {len(failed)}.")
        lines += [f"  {r['id']}: {r['error']}" for r in failed]
        return "\n".join(lines)


def _keep_from_snapshots(ctx: Context, names: list[str]) -> tuple[set[str], set[str]]:
    ids: set[str] = set()
    idents: set[str] = set()
    for name in names:
        row = ctx.store.snapshot(name)
        if row is None:
            raise KeyError(f"No snapshot named {name!r}.")
        for record in json.loads(Path(row["path"]).read_text(encoding="utf-8")).get("opportunities", []):
            ids.add(record["Id"])
            if record.get("PartnerOpportunityIdentifier"):
                idents.add(record["PartnerOpportunityIdentifier"])
    return ids, idents


def run(ctx: Context, yes: bool = False, keep_snapshots: list[str] | None = None, reason: str | None = None) -> TidyReport:
    guard.check(ctx.settings.catalog, write=True)
    if reason and reason not in kit._reasons():
        raise ValueError(f"{reason!r} is not a closed reason the service lists.")
    snap_ids, snap_idents = _keep_from_snapshots(ctx, keep_snapshots or [])
    keep = seed_identifiers(ctx) | snap_idents
    records = list(selling.list_opportunities(ctx.settings, client=ctx.selling))
    candidates = kit.leftovers(records, keep_identifiers=keep, keep_ids=snap_ids)
    closed_not_kept = [r for r in records if r.get("LifeCycle", {}).get("Stage") == kit.CLOSED
                       and r.get("PartnerOpportunityIdentifier") not in keep and r["Id"] not in snap_ids]
    report = TidyReport(yes=yes, kept=len(records) - len(candidates) - len(closed_not_kept), candidates=candidates)
    if yes and candidates:
        report.results = kit.close_many(ctx.settings, candidates, reason, client=ctx.selling, wait=ctx.gate.wait)
    return report
