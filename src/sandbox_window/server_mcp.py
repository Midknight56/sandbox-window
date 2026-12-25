"""The plugin: Sandbox Window as an MCP server over stdio (`sbw mcp`).

Written from the README and the source of the installed `mcp` 2.4.0 package: `from mcp.server import MCPServer`,
tools are plain functions registered with `@server.tool()`, the schema comes from the type hints, and
`server.run("stdio")` starts it. Every tool answers JSON text and works on the Sandbox catalog only.
"""
import functools
import json
from datetime import timedelta
from pathlib import Path
from typing import Optional

from botocore.exceptions import ClientError
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pckit import documents, redact, selling
from pckit.errors import PcError

from . import data, events, fixtures, play, seed, snapshot
from .context import Context
from .errors_text import error_text

SOURCE = "Sandbox Window"
NAME = "sandbox-window"


def _tool(server: MCPServer):
    """Register a tool. Errors reach the caller as plain text, not as 'Error executing tool'."""
    def register(fn):
        @functools.wraps(fn)
        def safe(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except ToolError:
                raise
            except (ClientError, fixtures.FixtureError, KeyError, ValueError, PcError) as exc:
                text = error_text(exc) if isinstance(exc, ClientError) else (str(exc.args[0]) if isinstance(exc, KeyError) and exc.args else str(exc))
                raise ToolError(redact.mask_text(text)) from exc
        return server.tool(structured_output=False)(safe)
    return register


def _need_sandbox(ctx: Context) -> None:
    if ctx.settings.catalog != "Sandbox":
        raise ToolError(f"Sandbox Window works with the Sandbox catalog only. This setting names the "
                         f"{ctx.settings.catalog} catalog.")


def _out(obj) -> str:
    """JSON text with account numbers masked."""
    return redact.mask_text(json.dumps(data.plain(obj), indent=2, ensure_ascii=False))


def _report(report: seed.SeedReport) -> dict:
    return {"fixture": report.fixture, "dry_run": report.dry_run, "created": report.created, "skipped": report.skipped,
            "failed": report.failed, "notes": report.notes, "not_ours": report.not_ours,
            "would_make": len(report.bodies), "text": report.text()}


def _turn(ctx: Context, turn, subject: str = "agent request") -> dict:
    approvals = []
    if turn.approvals:
        params = turn.approvals[0].parameters or {}
        target = (params.get("payload") or {}).get("Identifier", subject)
        ids = ctx.approvals.add(turn, SOURCE, str(target), {"tool": turn.approvals[0].tool_name, "parameters": params})
        approvals = [{"id": i, "tool": r.tool_name, "parameters": r.parameters} for i, r in zip(ids, turn.approvals)]
    return {"session_id": turn.session_id, "status": turn.status, "text": turn.text, "approvals": approvals}


def build_server(ctx: Context) -> MCPServer:
    server = MCPServer(NAME, instructions="Work with the AWS Partner Central Sandbox: see the pipeline, "
                       "seed fictional data, play the AWS side, and talk to the Partner Central agent. "
                       "Writes by the agent wait for a person's approval.")

    @_tool(server)
    def sandbox_status() -> str:
        """Partner name, opportunity counts by stage, pending invitations and the time of the last event."""
        _need_sandbox(ctx)
        stages: dict[str, int] = {}
        for row in selling.list_opportunities(ctx.settings, client=ctx.selling):
            stage = row.get("LifeCycle", {}).get("Stage", "Unknown")
            stages[stage] = stages.get(stage, 0) + 1
        partners = list(ctx.account.list_partners(Catalog=ctx.settings.catalog).get("PartnerSummaryList", []))
        pending = list(selling.list_invitations(ctx.settings, client=ctx.selling))
        return _out({"catalog": ctx.settings.catalog, "partner": partners[0]["LegalName"] if partners else None,
                     "opportunities_by_stage": stages, "pending_invitations": len(pending),
                     "last_event_utc": ctx.store.last_event_utc()})

    @_tool(server)
    def sandbox_list(kind: str, stage: Optional[str] = None, limit: int = 50) -> str:
        """List rows. kind is opportunities, invitations, benefit_applications, attributions, allocations or solutions."""
        _need_sandbox(ctx)
        rows = data.list_kind(ctx, kind, stage=stage, limit=limit)
        return _out({"kind": kind, "count": len(rows), "rows": rows})

    @_tool(server)
    def sandbox_get(kind: str, id: str) -> str:
        """Get one record. kind is opportunity, attribution or summary (what AWS knows about an opportunity)."""
        _need_sandbox(ctx)
        return _out(data.get_kind(ctx, kind, id))

    @_tool(server)
    def sandbox_seed(fixture: str, dry_run: bool = True) -> str:
        """Put a fixture of invented customers into the Sandbox. Defaults to a dry run that writes nothing."""
        _need_sandbox(ctx)
        return _out(_report(seed.seed(ctx, fixture, dry_run=dry_run)))

    @_tool(server)
    def sandbox_play_aws(action: str, target: str, comments: Optional[str] = None) -> str:
        """Play the AWS side. action is approve, action_required or referral.
        For approve and action_required, target is an opportunity id. For referral, target is fixture:key."""
        _need_sandbox(ctx)
        if action == "approve":
            return _out(play.approve(ctx, target, comments))
        if action == "action_required":
            return _out(play.action_required(ctx, target, comments or ""))
        if action == "referral":
            fixture, _, key = target.partition(":")
            return _out(play.referral(ctx, fixture, key))
        raise ToolError("action must be approve, action_required or referral")

    @_tool(server)
    def sandbox_snapshot(action: str, name: Optional[str] = None, dry_run: bool = True) -> str:
        """Save, restore or list snapshots. A restore defaults to a dry run."""
        _need_sandbox(ctx)
        if action == "list":
            return _out({"snapshots": snapshot.list_snapshots(ctx)})
        if not name:
            raise ToolError("Give the snapshot name.")
        if action == "save":
            return _out({"saved": str(snapshot.save(ctx, name))})
        if action == "restore":
            return _out(_report(snapshot.restore(ctx, name, dry_run=dry_run)))
        raise ToolError("action must be save, restore or list")

    @_tool(server)
    def sandbox_events(since_minutes: int = 15) -> str:
        """Opportunities that changed in the last minutes."""
        _need_sandbox(ctx)
        poller = events.Poller(ctx, since=(ctx.now() - timedelta(minutes=since_minutes)).isoformat())
        return _out({"events": [e.as_dict() for e in events.collect(ctx, poller)]})

    @_tool(server)
    def agent_ask(text: str, session_id: Optional[str] = None, files: Optional[list[str]] = None) -> str:
        """Ask the Partner Central agent. A write comes back as an approval request with an id. Nothing is written yet."""
        _need_sandbox(ctx)
        content = [{"type": "text", "text": text}]
        for file in files or []:
            path = Path(file)
            content.append(documents.document_block(
                path.name, documents.upload(ctx.settings, path, client=ctx.s3, account=ctx.account_number())))
        return _out(_turn(ctx, ctx.agent.send_message(documents.limit(content), session_id=session_id)))

    @_tool(server)
    def agent_decide(approval_id: str, decision: str, by: str, message: Optional[str] = None) -> str:
        """Answer an approval request: approve, reject or override. `by` names the person who decided.
        The person's own approval step in the harness comes before this call."""
        _need_sandbox(ctx)
        if not by or not by.strip():
            raise ToolError("Type the name of the person who decides.")
        turn = ctx.approvals.decide(ctx.agent, approval_id, decision, by, message)
        return _out(_turn(ctx, turn))

    return server


def run(ctx: Context) -> None:
    build_server(ctx).run("stdio")
