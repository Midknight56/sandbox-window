"""Read things from the Sandbox for the command line, the pages and the plugin."""
from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from pckit import benefits, revenue, selling

from .context import Context

KINDS = ("opportunities", "invitations", "benefit_applications", "attributions", "allocations", "solutions")


def plain(obj: Any) -> Any:
    """JSON friendly copy (dates become text, response metadata is dropped)."""
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items() if k != "ResponseMetadata"}
    if isinstance(obj, (list, tuple)):
        return [plain(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    return obj


def list_kind(ctx: Context, kind: str, stage: str | None = None, attribution: str | None = None,
              limit: int | None = None) -> list[dict]:
    s = ctx.settings
    if kind == "opportunities":
        rows: Iterable = selling.list_opportunities(s, stages=[stage] if stage else None, client=ctx.selling)
    elif kind == "invitations":
        rows = selling.list_invitations(s, statuses=("PENDING", "ACCEPTED", "REJECTED", "EXPIRED"), client=ctx.selling)
    elif kind == "benefit_applications":
        rows = benefits.list_applications(s, client=ctx.benefits)
    elif kind == "attributions":
        rows = revenue.list_attributions(s, client=ctx.revenue)
    elif kind == "allocations":
        target = attribution or next((a["Id"] for a in revenue.list_attributions(s, client=ctx.revenue)), None)
        rows = revenue.list_allocations(s, target, client=ctx.revenue) if target else []
    elif kind == "solutions":
        rows = selling.list_solutions(s, client=ctx.selling)
    else:
        raise ValueError(f"Unknown kind {kind!r}. Use one of: {', '.join(KINDS)}.")
    out = []
    for row in rows:
        out.append(plain(row))
        if limit and len(out) >= limit:
            break
    return out


def get_kind(ctx: Context, kind: str, identifier: str) -> dict:
    s = ctx.settings
    if kind in ("opportunity", "opportunities"):
        return plain(selling.get_opportunity(s, identifier, client=ctx.selling))
    if kind in ("attribution", "attributions"):
        return plain(revenue.get_attribution(s, identifier, client=ctx.revenue))
    if kind == "summary":
        return plain(selling.aws_summary(s, identifier, client=ctx.selling))
    raise ValueError(f"Cannot get kind {kind!r}. Use opportunity, attribution or summary.")


def line(kind: str, row: dict) -> str:
    """One plain line for a row."""
    if kind == "opportunities":
        life = row.get("LifeCycle", {})
        company = row.get("Customer", {}).get("Account", {}).get("CompanyName", "")
        return f"{row['Id']:<12} {life.get('Stage', ''):<22} {life.get('ReviewStatus', ''):<20} {company}  {row.get('Project', {}).get('Title', '')}"
    if kind == "invitations":
        return f"{row.get('Id', '')}  {row.get('Status', '')}  {row.get('EngagementTitle', '')}"
    if kind == "benefit_applications":
        return f"{row.get('Id', '')}  {row.get('Status', '')}  {row.get('Name', '')}"
    if kind == "attributions":
        return f"{row.get('Id', '')}  {row.get('Name', '')}"
    if kind == "allocations":
        return (f"{row.get('RevenueAttributionAllocationId', '')}  {row.get('EntityIdentifier', '')}  "
                f"{row.get('RevenueSharePercent', '')}%  {row.get('EffectiveFrom', '')} to {row.get('EffectiveUntil', '')}")
    return f"{row.get('Id', '')}  {row.get('Name', '')}  {row.get('Status', '')}"


def dump(obj: Any) -> str:
    return json.dumps(plain(obj), indent=2, ensure_ascii=False)
