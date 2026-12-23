"""The `sbw` command."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import TextIO

from botocore.exceptions import ClientError

from pckit import documents, redact, selling
from pckit.config import load_settings
from pckit.errors import PcError

from . import contract, data, events, fixtures, play, replay_export, seed, snapshot
from . import tidy as tidy_command
from .context import Context, real_context
from .errors_text import error_text, is_warmup

WARMUP_TEXT = ("The Sandbox is getting ready after a new partner was made. "
               "This can take about a minute. Try again soon.")
SOURCE = "Sandbox Window"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sbw", description="A window onto the AWS Partner Central Sandbox.")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    s = sub.add_parser("tidy", help="close the records that are not in the seed set (dry run unless --yes)")
    s.add_argument("--yes", action="store_true", help="really close them")
    s.add_argument("--keep-snapshot", action="append", default=[], metavar="NAME", help="also keep the records of this snapshot")
    s.add_argument("--reason", help="the closed reason (default Other)")
    s = sub.add_parser("list")
    s.add_argument("kind")
    s.add_argument("--stage")
    s.add_argument("--attribution")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("get")
    s.add_argument("kind")
    s.add_argument("identifier")
    s = sub.add_parser("seed")
    s.add_argument("fixture")
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("play")
    s.add_argument("action", choices=["approve", "action-required", "referral"])
    s.add_argument("target")
    s.add_argument("key", nargs="?")
    s.add_argument("--comments")
    s = sub.add_parser("snapshot")
    s.add_argument("action", choices=["save", "restore", "list"])
    s.add_argument("name", nargs="?")
    s.add_argument("--apply", action="store_true")
    s = sub.add_parser("events")
    s.add_argument("action", choices=["tail"])
    s.add_argument("--since", default="15m")
    s.add_argument("--queue", action="store_true", help="read the event queue when it exists (needs the operator's yes)")
    s.add_argument("--follow", action="store_true")
    s = sub.add_parser("ask")
    s.add_argument("text")
    s.add_argument("--session")
    s.add_argument("--file", action="append", default=[])
    s = sub.add_parser("decide")
    s.add_argument("approval_id")
    s.add_argument("decision", choices=["approve", "reject", "override"])
    s.add_argument("--by", required=True)
    s.add_argument("--message")
    s = sub.add_parser("contract")
    s.add_argument("action", choices=["run", "report"])
    s.add_argument("--only")
    s = sub.add_parser("record")
    s.add_argument("action", choices=["on", "off"])
    s.add_argument("name", nargs="?")
    s = sub.add_parser("export-replay")
    s.add_argument("name")
    s.add_argument("--out", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--showcase", action="store_true", help="leave the label (fictional) off the customer names on screen")
    sub.add_parser("mcp")
    return p


class Output:
    def __init__(self, out: TextIO):
        self.out = out

    def say(self, text: str = "") -> None:
        self.out.write(redact.mask_text(text) + "\n")


def _doctor(ctx: Context, o: Output) -> int:
    results: list[tuple[bool, str]] = []
    try:
        who = ctx.sts.get_caller_identity()
        results.append((True, f"identity: account {redact.mask_account(who['Account'])}"))
    except ClientError as exc:
        results.append((False, f"identity: {error_text(exc)}"))
    try:
        partners = list(ctx.account.list_partners(Catalog=ctx.settings.catalog).get("PartnerSummaryList", []))
        results.append((bool(partners), "partner: a Sandbox partner exists" if partners
                        else "partner: no Sandbox partner yet. Make one first."))
    except ClientError as exc:
        results.append((False, f"partner: {error_text(exc)}"))
    try:
        next(iter(selling.list_opportunities(ctx.settings, client=ctx.selling)), None)
        results.append((True, "selling read: opportunities can be listed"))
    except ClientError as exc:
        results.append((False, "selling read: " + (WARMUP_TEXT if is_warmup(exc) else error_text(exc))))
    try:
        turn = ctx.agent.send_message([{"type": "text", "text": "Hello, what can you help me with?"}])
        ok = turn.status == "complete" and bool(turn.session_id)
        results.append((ok, f"agent hello: status {turn.status}"))
    except (ClientError, PcError) as exc:
        results.append((False, f"agent hello: {error_text(exc)}"))
    for ok, text in results:
        o.say(f"{'PASS' if ok else 'FAIL'} {text}")
    return 0 if all(ok for ok, _ in results) else 1


def _list(ctx: Context, args, o: Output) -> int:
    if args.kind not in data.KINDS:
        o.say(f"Unknown kind {args.kind!r}. Use one of: {', '.join(data.KINDS)}.")
        return 2
    rows = data.list_kind(ctx, args.kind, stage=args.stage, attribution=args.attribution)
    if args.json:
        o.say(data.dump(rows))
    elif not rows:
        o.say(f"No {args.kind.replace('_', ' ')}.")
    else:
        for row in rows:
            o.say(data.line(args.kind, row))
    return 0


def _play(ctx: Context, args, o: Output) -> int:
    if args.action == "referral":
        if not args.key:
            o.say("Give the fixture and the key: sbw play referral <fixture> <key>")
            return 2
        result = play.referral(ctx, args.target, args.key)
        o.say(f"Made {result['id']} with origin {result['origin']}. The Sandbox does not list it or return it.")
        return 0
    result = (play.approve(ctx, args.target, args.comments) if args.action == "approve"
              else play.action_required(ctx, args.target, args.comments or ""))
    o.say(f"{result['id']}: review status {result['before']} to {result['after']}.")
    return 0


def _snapshot(ctx: Context, args, o: Output) -> int:
    if args.action == "list":
        rows = snapshot.list_snapshots(ctx)
        for row in rows:
            o.say(f"{row['name']}  {row['created_utc']}  {row['path']}")
        if not rows:
            o.say("No snapshots.")
        return 0
    if not args.name:
        o.say("Give the snapshot name.")
        return 2
    if args.action == "save":
        o.say(f"Saved {snapshot.save(ctx, args.name)}")
        return 0
    o.say(snapshot.restore(ctx, args.name, dry_run=not args.apply).text())
    return 0


def _since(text: str) -> timedelta:
    match = re.fullmatch(r"(\d+)([mhd])", text)
    if not match:
        raise ValueError("--since looks like 15m, 2h or 1d")
    return timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[match.group(2)]: int(match.group(1))})


def _events(ctx: Context, args, o: Output) -> int:
    reader = events.source(ctx) if args.queue else events.Poller(ctx, since=(ctx.now() - _since(args.since)).isoformat())
    while True:
        for event in events.collect(ctx, reader):
            o.say(f"{event.utc}  {event.detail_type}  {event.identifier}")
        if not args.follow:
            return 0
        time.sleep(30)


def _show_turn(ctx: Context, turn, o: Output, subject: str) -> None:
    if turn.text:
        o.say(turn.text)
    o.say(f"Session: {turn.session_id}")
    o.say(f"Status: {turn.status}")
    if turn.approvals:
        params = turn.approvals[0].parameters or {}
        target = (params.get("payload") or {}).get("Identifier", subject)
        ids = ctx.approvals.add(turn, SOURCE, str(target), {"tool": turn.approvals[0].tool_name, "parameters": params})
        for approval_id, request in zip(ids, turn.approvals):
            o.say(f"Needs your approval ({approval_id}): {request.tool_name} {json.dumps(request.parameters)}")
            o.say(f"Answer with: sbw decide {approval_id} approve|reject|override --by NAME")


def _ask(ctx: Context, args, o: Output) -> int:
    content = [{"type": "text", "text": args.text}]
    for file in args.file:
        path = Path(file)
        uri = documents.upload(ctx.settings, path, client=ctx.s3, account=ctx.account_number())
        content.append(documents.document_block(path.name, uri))
    turn = ctx.agent.send_message(documents.limit(content), session_id=args.session)
    _show_turn(ctx, turn, o, "agent request")
    return 0


def _decide(ctx: Context, args, o: Output) -> int:
    if not args.by.strip():
        o.say("Say who decided with --by NAME.")
        return 1
    turn = ctx.approvals.decide(ctx.agent, args.approval_id, args.decision, args.by, args.message)
    _show_turn(ctx, turn, o, "agent request")
    return 0


def _contract(ctx: Context, args, o: Output) -> int:
    if args.action == "run":
        report = contract.run(ctx, only=args.only)
        o.say(report.text())
        return 0 if report.ok else 1
    saved = contract.last_report(ctx)
    if saved is None:
        o.say("No contract run yet. Run: sbw contract run")
        return 0
    o.say(contract.ContractReport(saved["utc"], saved["checks"], saved["skipped"]).text())
    return 0


def _record(ctx: Context, args, o: Output) -> int:
    if args.action == "off":
        ctx.set_recording(None)
        o.say("Recording is off.")
        return 0
    if not args.name or not snapshot.NAME_RE.match(args.name):
        o.say("Give a plain name: letters, digits, dot, dash or underscore.")
        return 1
    ctx.set_recording(args.name)
    o.say(f"Recording agent sessions as {args.name}. Stop with: sbw record off")
    return 0


def _export(ctx: Context, args, o: Output) -> int:
    path = ctx.sessions_dir / f"{args.name}.jsonl"
    if not path.exists():
        o.say(f"No recorded session named {args.name!r}. Start one with: sbw record on {args.name}")
        return 1
    out = replay_export.export(path, args.out)
    o.say(f"Wrote {out / 'index.html'}")
    return 0


def main(argv: list[str] | None = None, ctx: Context | None = None, out: TextIO | None = None) -> int:
    o = Output(out or sys.stdout)
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    try:
        ctx = ctx or real_context(load_settings(SOURCE))
        if args.command == "doctor":
            return _doctor(ctx, o)
        if args.command == "tidy":
            report = tidy_command.run(ctx, yes=args.yes, keep_snapshots=args.keep_snapshot, reason=args.reason)
            o.say(report.text())
            return 1 if any(r.get("error") for r in report.results) else 0
        if args.command == "list":
            return _list(ctx, args, o)
        if args.command == "get":
            o.say(data.dump(data.get_kind(ctx, args.kind, args.identifier)))
            return 0
        if args.command == "seed":
            o.say(seed.seed(ctx, args.fixture, dry_run=args.dry_run).text())
            return 0
        if args.command == "play":
            return _play(ctx, args, o)
        if args.command == "snapshot":
            return _snapshot(ctx, args, o)
        if args.command == "events":
            return _events(ctx, args, o)
        if args.command == "ask":
            return _ask(ctx, args, o)
        if args.command == "decide":
            return _decide(ctx, args, o)
        if args.command == "contract":
            return _contract(ctx, args, o)
        if args.command == "record":
            return _record(ctx, args, o)
        if args.command == "export-replay":
            return _export(ctx, args, o)
        if args.command == "serve":
            import uvicorn
            from .web.app import create_app
            uvicorn.run(create_app(ctx, port=args.port, showcase=True if args.showcase else None), host="127.0.0.1", port=args.port, log_level="warning")
            return 0
        if args.command == "mcp":
            from . import server_mcp
            server_mcp.run(ctx)
            return 0
    except ClientError as exc:
        o.say(WARMUP_TEXT if is_warmup(exc) else error_text(exc))
        return 1
    except (fixtures.FixtureError, KeyError, ValueError, PcError) as exc:
        o.say(str(exc.args[0]) if isinstance(exc, KeyError) and exc.args else str(exc))
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
