"""Put a fixture into the Sandbox. Running it twice creates nothing new.

Steps for each opportunity: create, link the solution, send to AWS, play the AWS review, move to the
target stage. A step the Sandbox refuses is reported in its own words and the next step still runs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from botocore.exceptions import ClientError

from pckit import guard, revenue, selling

from . import fixtures
from .context import Context
from .errors_text import error_text
from .fixtures import Fixture, Opp


@dataclass
class SeedReport:
    fixture: str
    dry_run: bool = False
    created: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)
    bodies: list[dict] = field(default_factory=list)
    not_ours: list[dict] = field(default_factory=list)
    unlisted: list[str] = field(default_factory=list)
    updated: list[dict] = field(default_factory=list)
    attribution: dict | None = None

    def text(self) -> str:
        if self.dry_run:
            lines = [f"{self.fixture}. Dry run: {len(self.bodies)} opportunities would be made. Nothing was written."]
            if self.not_ours:
                lines.append(f"{len(self.not_ours)} not ours, not restored.")
            if self.attribution:
                lines.append(f"One revenue attribution would be made: {self.attribution['name']}.")
            return "\n".join(lines)
        lines = [f"{self.fixture}.",
                 f"Created {len(self.created)}. Skipped {len(self.skipped)} (already there). Failed {len(self.failed)}."]
        if self.updated:
            lines.append(f"Brought up to date {len(self.updated)}: " +
                         "; ".join(f"{u['key']} ({', '.join(u['steps'])})" for u in self.updated) + ".")
        if self.attribution:
            state = "made" if self.attribution["created"] else "already there"
            lines.append(f"Revenue attribution {self.attribution['name']}: {state}.")
        if self.not_ours:
            lines.append(f"{len(self.not_ours)} not ours, not restored: " + ", ".join(i["id"] for i in self.not_ours) + ".")
        for item in self.failed:
            lines.append(f"  {item['key']}: {item['step']} failed: {item['text']}")
        if self.notes:
            lines.append("The Sandbox refused these steps (the rest went on):")
            groups: dict[tuple[str, str], list[str]] = {}
            for item in self.notes:
                groups.setdefault((item["step"], item["text"]), []).append(item["key"])
            for (step, text), keys in groups.items():
                who = keys[0] if len(keys) == 1 else f"{len(keys)} opportunities)"
                lines.append(f"  {step}: {text}  ({who}" + (")" if len(keys) == 1 else ""))
        if self.unlisted:
            lines.append("Made, but not listed and not readable in the Sandbox (AWS referrals): " + ", ".join(self.unlisted) + ".")
        return "\n".join(lines)


def _remote_index(ctx: Context) -> dict[str, str]:
    index = {}
    for record in selling.list_opportunities(ctx.settings, client=ctx.selling):
        if record.get("PartnerOpportunityIdentifier"):
            index[record["PartnerOpportunityIdentifier"]] = record["Id"]
    return index


def _step(ctx: Context, report: SeedReport, key: str, name: str, fn, *args, **kwargs) -> bool:
    ctx.gate.wait()
    try:
        fn(*args, **kwargs)
        return True
    except ClientError as exc:
        report.notes.append({"key": key, "step": name, "text": error_text(exc)})
        return False


def build_steps(ctx: Context, report: SeedReport, key: str, opp_id: str, *, solution: str | None, submit: bool,
                review: str | None, review_comments: str | None, stage: str, closed_lost_reason: str | None) -> None:
    """The steps after a create. Shared by seed and by snapshot restore."""
    s = ctx.settings
    # The order comes from live runs: the stage can change only after the review status is set, and
    # never while AWS asks for changes. So: link, send, review, then the stage.
    if solution:
        _step(ctx, report, key, "link solution", selling.associate, s, opp_id, "Solutions", solution, client=ctx.selling)
    if submit:
        _step(ctx, report, key, "send to AWS", selling.submit_co_sell, s, opp_id, client=ctx.selling)
    if review:
        _step(ctx, report, key, "AWS review", selling.play_aws_review, s, opp_id, review, review_comments, client=ctx.selling)
    if stage != "Prospect":
        life = {"Stage": stage}
        if closed_lost_reason:
            life["ClosedLostReason"] = closed_lost_reason
        _step(ctx, report, key, f"move to {stage}", selling.update_opportunity, s, opp_id, {"LifeCycle": life}, client=ctx.selling)


def _catch_up(ctx: Context, fx: Fixture, op: Opp, opp_id: str, report: SeedReport) -> None:
    """A record that is already there may have been left behind by an earlier seed (live, 22 Dec 2026: left at
    Prospect, or never approved). Do the steps that are still open and allowed. Never undo, never touch a record
    that AWS asked to change."""
    s = ctx.settings
    try:
        life = selling.get_opportunity(s, opp_id, client=ctx.selling)
    except ClientError:
        return                                           # not readable (an AWS referral): nothing to do
    status, stage = life["LifeCycle"].get("ReviewStatus"), life["LifeCycle"].get("Stage")
    done: list[str] = []
    if status == "Pending Submission" and op.aws_review == "Approved":
        if _step(ctx, report, op.key, "AWS review", selling.play_aws_review, s, opp_id, "Approved", None, client=ctx.selling):
            done.append("approve")
            status = "Approved"
    if op.stage != "Prospect" and stage == "Prospect" and status not in ("Pending Submission", "Action Required"):
        changes: dict = {"LifeCycle": {"Stage": op.stage}}
        if op.closed_lost_reason:
            changes["LifeCycle"]["ClosedLostReason"] = op.closed_lost_reason
        if not life.get("Project", {}).get("OtherSolutionDescription"):
            changes["Project"] = {"OtherSolutionDescription": op.other_solution}
        if _step(ctx, report, op.key, f"move to {op.stage}", selling.update_opportunity, s, opp_id, changes, client=ctx.selling):
            done.append(f"move to {op.stage}")
    if done:
        report.updated.append({"key": op.key, "id": opp_id, "steps": done})


def _make(ctx: Context, fx: Fixture, op: Opp, report: SeedReport) -> None:
    ctx.gate.wait()
    try:
        made = selling.create_opportunity(ctx.settings, fixtures.to_create_body(op, fx.name), client=ctx.selling)
    except ClientError as exc:
        text = error_text(exc)
        if "unique value" in text:
            # The identifier is reserved. An AWS referral stays reserved but is never listed, so this is "already there".
            report.skipped.append({"key": op.key, "id": (ctx.store.lookup("opportunity", op.key) or {}).get("remote_id", "")})
            return
        report.failed.append({"key": op.key, "step": "create", "text": text})
        return
    opp_id = made["Id"]
    ctx.store.remember("opportunity", op.key, opp_id, fx.name)
    if op.origin == "AWS Referral":
        # Live, 22 Dec 2026: an AWS referral is made, but it is never listed and cannot be read, linked or changed.
        report.unlisted.append(op.key)
        report.created.append({"key": op.key, "id": opp_id})
        return
    build_steps(ctx, report, op.key, opp_id, solution=fx.partner_solution, submit=op.submit, review=op.aws_review,
                review_comments=op.aws_review_comments, stage=op.stage, closed_lost_reason=op.closed_lost_reason)
    report.created.append({"key": op.key, "id": opp_id})


def _month(now: datetime, offset: int) -> tuple[int, int]:
    index = now.year * 12 + (now.month - 1) + offset
    return index // 12, index % 12 + 1


def _attribution(ctx: Context, fx: Fixture, ids: dict[str, str], report: SeedReport) -> None:
    spec = fx.attribution
    s = ctx.settings
    existing = next((a for a in revenue.list_attributions(s, client=ctx.revenue) if a.get("Name") == spec["name"]), None)
    if existing:
        report.attribution = {"id": existing["Id"], "name": spec["name"], "created": False}
        return
    ctx.gate.wait()
    try:
        made = revenue.create_attribution(s, spec["name"], spec["tenancy_model"], description=spec.get("description"),
                                          client=ctx.revenue)
    except ClientError as exc:
        report.failed.append({"key": "attribution", "step": "create", "text": error_text(exc)})
        return
    report.attribution = {"id": made["Id"], "name": spec["name"], "created": True}
    ctx.store.remember("attribution", spec["name"], made["Id"], fx.name)
    year, month = _month(ctx.now(), fx.allocation_month_offset)
    rows = []
    for op in fx.opportunities:
        if op.revenue_share_percent and op.customer_aws_account and op.key in ids:
            first, last = revenue.month_bounds(year, month)
            rows.append({"Action": "CREATE", "EntityType": "OPPORTUNITY", "EntityIdentifier": ids[op.key],
                         "CustomerAwsAccountId": op.customer_aws_account, "RevenueSharePercent": op.revenue_share_percent,
                         "EffectiveFrom": first, "EffectiveUntil": last})
    if not rows:
        return
    ctx.gate.wait()
    try:
        revenue.start_allocations(s, made["Id"], made["Revision"], rows, f"{fx.name} shares", client=ctx.revenue)
        task = revenue.wait_task(s, made["Id"], sleep=ctx.sleep, client=ctx.revenue)
    except ClientError as exc:
        report.notes.append({"key": "attribution", "step": "monthly shares", "text": error_text(exc)})
        return
    if task.get("Status") == "FAILED":
        for detail in task.get("ErrorDetailList", []):
            report.notes.append({"key": detail.get("EntityId", "attribution"), "step": "monthly shares",
                                 "text": f"{detail.get('ErrorCode')}: {detail.get('ErrorMessage')}"})


def seed(ctx: Context, fixture_name: str, dry_run: bool = False) -> SeedReport:
    guard.check(ctx.settings.catalog, write=True)
    fx = fixtures.load(fixtures.find(fixture_name), now=ctx.now)
    report = SeedReport(fixture=fx.name, dry_run=dry_run)
    if fx.attribution:
        report.attribution = {"name": fx.attribution["name"], "id": None, "created": False}
    if dry_run:
        report.bodies = [fixtures.to_create_body(op, fx.name) for op in fx.opportunities]
        return report
    remote = _remote_index(ctx)
    ids: dict[str, str] = {}
    for op in fx.opportunities:
        known = remote.get(fixtures.identifier(fx.name, op.key))
        if known:
            ids[op.key] = known
            ctx.store.remember("opportunity", op.key, known, fx.name)
            _catch_up(ctx, fx, op, known, report)
            if not any(u["key"] == op.key for u in report.updated):
                report.skipped.append({"key": op.key, "id": known})
            continue
        _make(ctx, fx, op, report)
        stored = ctx.store.lookup("opportunity", op.key)
        if stored and any(c["key"] == op.key for c in report.created):
            ids[op.key] = stored["remote_id"]
    if fx.attribution:
        _attribution(ctx, fx, ids, report)
    return report
