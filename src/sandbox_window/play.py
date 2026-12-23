"""Play the AWS side in the Sandbox: approve, ask for changes, or send a referral."""
from __future__ import annotations

import uuid

from pckit import guard, selling

from . import fixtures
from .context import Context


def _review(ctx: Context, opportunity_id: str, status: str, comments: str | None) -> dict:
    guard.check(ctx.settings.catalog, write=True)
    before = selling.get_opportunity(ctx.settings, opportunity_id, client=ctx.selling)["LifeCycle"].get("ReviewStatus")
    ctx.gate.wait()
    selling.play_aws_review(ctx.settings, opportunity_id, status, comments, client=ctx.selling)
    after = selling.get_opportunity(ctx.settings, opportunity_id, client=ctx.selling)["LifeCycle"].get("ReviewStatus")
    return {"id": opportunity_id, "before": before, "after": after}


def approve(ctx: Context, opportunity_id: str, comments: str | None = None) -> dict:
    return _review(ctx, opportunity_id, "Approved", comments)


def action_required(ctx: Context, opportunity_id: str, comments: str) -> dict:
    if not comments or not comments.strip():
        raise ValueError("Say what AWS wants changed. Comments cannot be empty.")
    return _review(ctx, opportunity_id, "Action Required", comments)


def referral(ctx: Context, fixture_name: str, key: str) -> dict:
    """Make a copy of a fixture opportunity as if AWS had sent it."""
    guard.check(ctx.settings.catalog, write=True)
    fx = fixtures.load(fixtures.find(fixture_name), now=ctx.now)
    op = next((o for o in fx.opportunities if o.key == key), None)
    if op is None:
        raise KeyError(f"Fixture {fixture_name} has no opportunity {key!r}.")
    body = fixtures.to_create_body(op, fx.name)
    body["PartnerOpportunityIdentifier"] = f"sbw:referral:{key}-{uuid.uuid4().hex[:6]}"[:64]
    body["Customer"]["Account"]["CompanyName"] = op.company
    ctx.gate.wait()
    made = selling.play_aws_referral(ctx.settings, body, client=ctx.selling)
    # Live, 22 Dec 2026: the Sandbox makes it but never lists it and cannot read it back.
    return {"id": made["Id"], "origin": "AWS Referral", "readable": False}
