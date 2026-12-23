"""Save what the try-it page shows: reads from the real Sandbox, masked, written to docs/try-it/recorded.json.

Usage (key file in place): python tools/record_try_it.py
Reads only. Every call to the service is counted by name and printed. Nothing is written to the Sandbox.
The file is kept in the repo so the try-it page can be built again with no key and no network.
"""
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pckit import benefits, redact, revenue, selling  # noqa: E402
from pckit.config import load_settings  # noqa: E402
from sandbox_window import data, tidy  # noqa: E402
from sandbox_window.context import real_context  # noqa: E402

OUT = ROOT / "docs" / "try-it" / "recorded.json"


def main() -> int:
    ctx = real_context(load_settings("Sandbox Window"))
    calls = collections.Counter()
    for name in ("selling", "revenue", "benefits"):
        getattr(ctx, name).meta.events.register("before-call.*.*", lambda model, _n=name, **kw: calls.update([f"{_n}.{model.name}"]))
    s = ctx.settings
    rows = data.plain(list(selling.list_opportunities(s, client=ctx.selling)))
    seed_ids = tidy.seed_identifiers(ctx)
    records, summaries = {}, {}
    for row in rows:
        if row.get("PartnerOpportunityIdentifier") in seed_ids:
            records[row["Id"]] = data.plain(selling.get_opportunity(s, row["Id"], client=ctx.selling))
            summaries[row["Id"]] = data.plain(selling.aws_summary(s, row["Id"], client=ctx.selling))
    saved = {
        "recorded_on": "2026-12-23",
        "catalog": s.catalog,
        "rows": rows,
        "records": records,
        "summaries": summaries,
        "solutions": data.plain(list(selling.list_solutions(s, client=ctx.selling))),
        "invitations": data.plain(data.list_kind(ctx, "invitations")),
        "benefits": data.plain(list(benefits.list_benefits(s, client=ctx.benefits))),
        "applications": data.plain(list(benefits.list_applications(s, client=ctx.benefits))),
        "attributions": data.plain(list(revenue.list_attributions(s, client=ctx.revenue))),
    }
    masked = redact.mask_obj(saved)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(masked, indent=1, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    print("rows", len(rows), "records", len(records), "solutions", len(saved["solutions"]))
    print("calls to the Sandbox:", dict(calls), "total", sum(calls.values()))
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
