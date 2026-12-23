"""Save the Sandbox to a file and put back what is missing."""
from __future__ import annotations

import copy
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from botocore.exceptions import ClientError

from pckit import benefits, guard, redact, revenue, selling

from . import data
from .context import Context
from .errors_text import error_text
from .seed import SeedReport, _remote_index, build_steps

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
CREATE_KEYS = ("PartnerOpportunityIdentifier", "Origin", "OpportunityType", "PrimaryNeedsFromAws", "NationalSecurity",
               "Customer", "Project", "Marketing")


def _dir(ctx: Context) -> Path:
    path = ctx.settings.data_dir / "snapshots"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _check_name(name: str) -> None:
    if not NAME_RE.match(name):
        raise ValueError("A snapshot name uses letters, digits, dot, dash and underscore, and is at most 64 characters.")


def save(ctx: Context, name: str) -> Path:
    """Write `<name>.json` (everything) and `<name>.public.json` (accounts and emails hidden)."""
    _check_name(name)
    guard.check(ctx.settings.catalog, write=False)
    s = ctx.settings
    records = [selling.get_opportunity(s, o["Id"], client=ctx.selling)
               for o in selling.list_opportunities(s, client=ctx.selling)]
    summaries = {}
    for record in records:
        try:
            summaries[record["Id"]] = selling.aws_summary(s, record["Id"], client=ctx.selling)
        except ClientError as exc:
            summaries[record["Id"]] = {"error": error_text(exc)}
    attributions = list(revenue.list_attributions(s, client=ctx.revenue))
    snapshot = data.plain({
        "name": name, "created_utc": datetime.now(timezone.utc).isoformat(), "catalog": s.catalog,
        "opportunities": records, "aws_summaries": summaries,
        "invitations": list(selling.list_invitations(s, statuses=("PENDING", "ACCEPTED", "REJECTED", "EXPIRED"), client=ctx.selling)),
        "attributions": attributions,
        "allocations": {a["Id"]: list(revenue.list_allocations(s, a["Id"], client=ctx.revenue)) for a in attributions},
        "benefit_applications": list(benefits.list_applications(s, client=ctx.benefits)),
    })
    folder = _dir(ctx)
    path = folder / f"{name}.json"
    path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / f"{name}.public.json").write_text(
        json.dumps(redact.scrub(snapshot, redact.IdMap()), indent=2, ensure_ascii=False), encoding="utf-8")
    ctx.store.add_snapshot(name, path)
    return path


def list_snapshots(ctx: Context) -> list[dict]:
    return ctx.store.snapshots()


def body_from_record(record: dict, today: str | None = None) -> dict:
    """A create body from a saved record. Every record starts at Prospect and the steps move it up (the Sandbox
    allows a stage change only after the review status is set). A target date that has passed becomes 30 days ahead,
    because the Sandbox refuses a past date on create."""
    body = {k: copy.deepcopy(record[k]) for k in CREATE_KEYS if k in record}
    life = record.get("LifeCycle", {})
    stage = life.get("Stage", "Prospect")
    body["LifeCycle"] = {k: life[k] for k in ("TargetCloseDate", "NextSteps") if life.get(k)}
    body["LifeCycle"]["Stage"] = "Prospect"
    target = body["LifeCycle"].get("TargetCloseDate")
    if target and today and str(target) <= today:
        body["LifeCycle"]["TargetCloseDate"] = (date.fromisoformat(today) + timedelta(days=30)).isoformat()
    return body


def restore(ctx: Context, name: str, dry_run: bool = True) -> SeedReport:
    """Rebuild saved opportunities that are missing. Only ours (identifier starts with `sbw:`).
    Attributions and allocations are saved but not restored."""
    guard.check(ctx.settings.catalog, write=True)
    row = ctx.store.snapshot(name)
    if row is None:
        raise KeyError(f"No snapshot named {name!r}.")
    saved = json.loads(Path(row["path"]).read_text(encoding="utf-8"))
    report = SeedReport(fixture=f"snapshot {name}", dry_run=dry_run)
    remote = _remote_index(ctx)
    for record in saved["opportunities"]:
        ident = record.get("PartnerOpportunityIdentifier") or ""
        if not ident.startswith("sbw:"):
            report.not_ours.append({"id": record["Id"]})
            continue
        if ident in remote:
            report.skipped.append({"key": ident, "id": remote[ident]})
            continue
        body = body_from_record(record, today=ctx.now().date().isoformat())
        if dry_run:
            report.bodies.append(body)
            continue
        ctx.gate.wait()
        try:
            made = selling.create_opportunity(ctx.settings, body, client=ctx.selling)
        except ClientError as exc:
            report.failed.append({"key": ident, "step": "create", "text": error_text(exc)})
            continue
        life = record.get("LifeCycle", {})
        status = life.get("ReviewStatus")
        solutions = (record.get("RelatedEntityIdentifiers") or {}).get("Solutions") or []
        build_steps(ctx, report, ident, made["Id"], solution=solutions[0] if solutions else None,
                    submit=status not in (None, "Pending Submission"),
                    review=status if status in ("Approved", "Action Required") else None,
                    review_comments=life.get("ReviewComments"), stage=life.get("Stage", "Prospect"),
                    closed_lost_reason=life.get("ClosedLostReason"))
        report.created.append({"key": ident, "id": made["Id"]})
    return report
