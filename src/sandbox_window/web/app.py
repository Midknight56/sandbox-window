"""The web screens. `sbw serve` binds 127.0.0.1 only; the host and the origin are checked on every request."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from botocore.exceptions import ClientError
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from pckit import benefits, clock, redact, revenue, selling
from pckit.errors import PcError

from .. import contract, data, events, fixtures, play, replay_export, richtext, seed, snapshot, tidy
from ..context import Context
from ..errors_text import error_text, is_warmup

HERE = Path(__file__).resolve().parent
STAGES = ("Prospect", "Qualified", "Technical Validation", "Business Validation", "Committed", "Launched", "Closed Lost")
REVIEWS = ("Pending Submission", "Submitted", "In review", "Approved", "Action Required", "Rejected")
NAV = (("board", "/", "Board"), ("invitations", "/invitations", "Invitations"), ("benefits", "/benefits", "Benefits"),
       ("revenue", "/revenue", "Revenue"), ("events", "/events", "Events"), ("sessions", "/sessions", "Sessions"),
       ("seed", "/seed", "Seed"), ("contract", "/contract", "Contract"), ("about", "/about", "About"))
BOARD_CAP = 6          # cards a stage column shows before "show more"
LIST_CAP = 8           # rows of the benefits list shown before "show more"
WARMUP_TEXT = "The Sandbox is getting ready after a new partner was made. This page tries again by itself."


def _mask(value: Any) -> Any:
    """Every value printed by a template goes through here: account numbers show as 1234••••5678."""
    if isinstance(value, Markup):
        return Markup(redact.mask_text(str(value)))
    return redact.mask_text(value) if isinstance(value, str) else value


_LABEL = re.compile(r"\s*\(fictional\)")


def _initials(name: Any) -> str:
    """Two letters for a card's circle: the first letters of the first two words, with the (fictional) label left out."""
    words = _LABEL.sub("", str(name)).split()
    return "".join(w[0] for w in words[:2]).upper()


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _dates(value: Any) -> Markup:
    """Text with its ISO dates kept in one piece: a line never breaks a date at a hyphen."""
    text = str(escape(value if value is not None else ""))
    return Markup(_DATE.sub(lambda m: f'<span class="nobreak">{m.group(0)}</span>', text))


_UTC_TIME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:\+00:00|Z)$")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _when(value: Any) -> Markup:
    """A time for a person: "23 Dec 2026, 08:51:56 UTC". The exact value stays in the page (datetime and title), for a script and for the mouse."""
    text = str(value if value is not None else "")
    found = _UTC_TIME.match(text)
    if not found:
        return Markup(str(escape(text)))
    year, month, day, hour, minute, second = found.groups()
    shown = f"{int(day)} {_MONTHS[int(month) - 1]} {year}, {hour}:{minute}:{second} UTC"
    return Markup(f'<time datetime="{escape(text)}" title="{escape(text)}">{shown}</time>')


def _what(value: Any) -> str:
    """"Opportunity Updated (polled)" as a person says it: "Opportunity updated, found by a check". Other names stay as they are."""
    text = str(value if value is not None else "")
    if text.endswith(" (polled)"):
        words = text[:-len(" (polled)")].split()
        return " ".join([words[0], *[w.lower() for w in words[1:]]]) + ", found by a check" if words else text
    return text


def _pieces(value: Any) -> Markup:
    """Text where a run of characters with a hyphen, slash or colon in it is kept on one line (an address, an id, a path)."""
    out = []
    for part in re.split(r"(\s+)", str(value if value is not None else "")):
        if part.strip() and len(part) > 5 and re.search(r"[-/:]", part):
            out.append(f'<span class="nobreak">{escape(part)}</span>')
        else:
            out.append(str(escape(part)))
    return Markup("".join(out))


def showcase_default() -> bool:
    return os.environ.get("SBW_SHOWCASE", "").strip().lower() in ("1", "yes", "true", "on")


def _env(showcase: bool = False) -> Environment:
    """Every printed value is masked. With the showcase switch on, the label (fictional) is left off the customer names."""
    def finalize(value: Any) -> Any:
        value = _mask(value)
        if showcase and isinstance(value, str):
            return type(value)(_LABEL.sub("", value)) if not isinstance(value, Markup) else Markup(_LABEL.sub("", str(value)))
        return value
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(["html"]), finalize=finalize)
    env.filters["slug"] = lambda s: str(s).replace(" ", "-")
    env.filters["initials"] = _initials
    env.filters["dates"] = _dates
    env.filters["pieces"] = _pieces
    env.filters["when"] = _when
    env.filters["what"] = _what
    env.filters["answer"] = richtext.render
    env.tests["deal_id"] = lambda value: bool(re.fullmatch(r"O\d+", str(value or "")))     # an id that has a page of its own in the app
    return env


def create_app(ctx: Context, port: int = 8765, showcase: bool | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    env = _env(showcase_default() if showcase is None else showcase)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in hosts:
            return PlainTextResponse("Bad host.", status_code=400)
        if request.method == "POST" and request.headers.get("origin") != f"http://{host}":
            return PlainTextResponse("Bad origin.", status_code=403)
        return await call_next(request)

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    # ---- helpers
    def render(request: Request, template: str, active: str, status: int = 200, **values: Any) -> HTMLResponse:
        label = next((name for key, _, name in NAV if key == active), None)
        page = {"product": "Sandbox Window", "catalog": ctx.settings.catalog, "nav": NAV, "active": active,
                "state": None, "result": None, "error": None, **values}
        page.setdefault("title", None)
        page["title"] = page["title"] or (f"{label}, {page['product']}" if label else page["product"])   # every page has a title of its own
        if page["state"] and page["state"]["kind"] == "error":     # a read failed: show its words in the error box
            page["error"] = page["error"] or page["state"]["text"]
            page["state"] = None
        return HTMLResponse(env.get_template(template).render(**page), status_code=status)

    def guarded(fn: Callable[[], Any], default: Any = None) -> tuple[Any, dict | None]:
        """Run a read. A service error becomes a state to show, never a crash."""
        try:
            return fn(), None
        except ClientError as exc:
            if is_warmup(exc):
                return default, {"kind": "warmup", "text": WARMUP_TEXT}
            return default, {"kind": "error", "text": error_text(exc)}
        except PcError as exc:
            return default, {"kind": "error", "text": str(exc)}

    def api(content: Any, status: int = 200) -> JSONResponse:
        """JSON for scripts. Every string is masked, like every word on a page."""
        return JSONResponse(redact.mask_obj(data.plain(content)), status_code=status)

    def error_status(exc: BaseException) -> int:
        if isinstance(exc, ValueError):
            return 400
        if isinstance(exc, ClientError) and exc.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
            return 404
        return 502

    # ---- board
    def board_data(show_all: bool = False) -> dict:
        rows = list(selling.list_opportunities(ctx.settings, client=ctx.selling))
        seed_ids = tidy.seed_identifiers(ctx)
        shown = rows if show_all else [r for r in rows if r.get("PartnerOpportunityIdentifier") in seed_ids]
        stages: dict[str, list[dict]] = {s: [] for s in STAGES}
        review = {r: 0 for r in REVIEWS}
        asked = []
        for row in shown:
            life = row.get("LifeCycle", {})
            card = {"id": row["Id"], "company": row.get("Customer", {}).get("Account", {}).get("CompanyName", ""),
                    "title": row.get("Project", {}).get("Title", ""), "stage": life.get("Stage", "Prospect"),
                    "review": life.get("ReviewStatus", ""), "comments": life.get("ReviewComments", "")}
            stages.setdefault(card["stage"], []).append(card)
            review[card["review"]] = review.get(card["review"], 0) + 1
            if card["review"] == "Action Required":
                asked.append(card)
        has_solution = next(iter(selling.list_solutions(ctx.settings, client=ctx.selling)), None) is not None
        return {"stages": stages, "review": review, "asked": asked, "total": len(shown), "hidden": len(rows) - len(shown),
                "show_all": show_all, "has_solution": has_solution, "cap": BOARD_CAP}

    @app.get("/", response_class=HTMLResponse)
    def board(request: Request, all: int = 0):
        view, state = guarded(lambda: board_data(bool(all)), {"stages": {s: [] for s in STAGES}, "review": {}, "asked": [],
                                                              "total": 0, "hidden": 0, "show_all": bool(all), "has_solution": True,
                                                              "cap": BOARD_CAP})
        return render(request, "board.html", "board", view=view, state=state, stage_names=STAGES, review_names=REVIEWS)

    @app.get("/api/board")
    def api_board(all: int = 0):
        try:
            return api(board_data(bool(all)))
        except ClientError as exc:
            return api({"error": error_text(exc)}, 502)

    # ---- one opportunity
    def detail(request: Request, identifier: str, status: int = 200, result: dict | None = None, error: str | None = None):
        record, state = guarded(lambda: selling.get_opportunity(ctx.settings, identifier, client=ctx.selling))
        summary: dict | None = None
        if record:
            summary, _ = guarded(lambda: selling.aws_summary(ctx.settings, identifier, client=ctx.selling), {})
        if state and state["kind"] == "error" and status == 200:
            status = 404 if "ResourceNotFoundException" in state["text"] else 502
        return render(request, "opportunity.html", "board", status=status, identifier=identifier, title=f"Opportunity {identifier}, Sandbox Window",
                      record=data.plain(record) if record else None, summary=data.plain(summary or {}),
                      state=state if (state and state["kind"] == "warmup") else None,
                      error=error or (state["text"] if state and state["kind"] == "error" else None), result=result,
                      raw=data.dump(record) if record else "")

    @app.get("/o/{identifier}", response_class=HTMLResponse)
    def opportunity(request: Request, identifier: str):
        return detail(request, identifier)

    @app.get("/api/o/{identifier}")
    def api_opportunity(identifier: str):
        try:
            record = selling.get_opportunity(ctx.settings, identifier, client=ctx.selling)
            summary = selling.aws_summary(ctx.settings, identifier, client=ctx.selling)
        except ClientError as exc:
            return api({"error": error_text(exc)}, error_status(exc))
        return api({"record": record, "summary": summary})

    @app.post("/o/{identifier}/play", response_class=HTMLResponse)
    def play_route(request: Request, identifier: str, action: str = Form(...), comments: str = Form("")):
        try:
            if action == "approve":
                done = play.approve(ctx, identifier, comments or None)
            elif action == "action_required":
                done = play.action_required(ctx, identifier, comments)
            else:
                raise ValueError("Choose approve or action required.")
        except (ValueError, ClientError) as exc:
            return detail(request, identifier, status=error_status(exc), error=error_text(exc) if isinstance(exc, ClientError) else str(exc))
        return detail(request, identifier, result={"text": f"Review status {done['before']} to {done['after']}."})

    # ---- lists
    @app.get("/invitations", response_class=HTMLResponse)
    def invitations(request: Request):
        rows, state = guarded(lambda: data.list_kind(ctx, "invitations"), [])
        return render(request, "invitations.html", "invitations", rows=rows, state=state)

    @app.get("/benefits", response_class=HTMLResponse)
    def benefits_page(request: Request):
        view, state = guarded(lambda: {"benefits": data.plain(list(benefits.list_benefits(ctx.settings, client=ctx.benefits))),
                                       "applications": data.plain(list(benefits.list_applications(ctx.settings, client=ctx.benefits)))},
                              {"benefits": [], "applications": []})
        return render(request, "benefits.html", "benefits", view=view, state=state, cap=LIST_CAP)

    @app.get("/revenue", response_class=HTMLResponse)
    def revenue_page(request: Request):
        def load():
            attributions = data.plain(list(revenue.list_attributions(ctx.settings, client=ctx.revenue)))
            shares = []
            if attributions:
                shares = data.plain(list(revenue.list_allocations(ctx.settings, attributions[0]["Id"], client=ctx.revenue)))
            return {"attributions": attributions, "shares": shares}
        view, state = guarded(load, {"attributions": [], "shares": []})
        now = ctx.now()
        months = []
        for offset in (-1, 0):
            index = now.year * 12 + now.month - 1 + offset
            year, month = index // 12, index % 12 + 1
            lock = clock.lock_time(year, month)
            months.append({"label": f"{datetime(year, month, 1):%B %Y}", "lock": lock.strftime("%Y-%m-%d"),
                           "open": clock.is_open(now, year, month), "days": clock.days_left(now, year, month)})
        return render(request, "revenue.html", "revenue", view=view, state=state, months=months)

    @app.get("/events", response_class=HTMLResponse)
    def events_page(request: Request):
        return render(request, "events.html", "events", rows=ctx.store.events()[-100:][::-1])

    @app.get("/api/events")
    def api_events(since: str | None = None, poll: int = 0):
        if poll:
            try:
                events.collect(ctx, events.Poller(ctx, since=since or ctx.store.last_event_utc()))
            except ClientError as exc:
                return api({"error": error_text(exc)}, 502)
        return api({"events": ctx.store.events(since=since)})

    # ---- recorded sessions
    def session_names() -> list[str]:
        return sorted(p.stem for p in ctx.sessions_dir.glob("*.jsonl")) if ctx.sessions_dir.exists() else []

    def recorded_at(name: str) -> str | None:
        """When a recording was made: the time of its first line (the file says it, so the page does)."""
        try:
            with (ctx.sessions_dir / f"{name}.jsonl").open(encoding="utf-8") as handle:
                return json.loads(handle.readline()).get("utc")
        except (OSError, ValueError, AttributeError):
            return None

    @app.get("/sessions", response_class=HTMLResponse)
    def sessions(request: Request):
        names = session_names()
        return render(request, "sessions.html", "sessions", names=names, entries=[{"name": n, "utc": recorded_at(n)} for n in names])

    @app.get("/sessions/{name}", response_class=HTMLResponse)
    def session(request: Request, name: str):
        if not snapshot.NAME_RE.match(name) or name not in session_names():
            return render(request, "sessions.html", "sessions", status=404, names=session_names(),
                          error=f"No recording named {name}.")
        items = data.plain(replay_export._timeline(ctx.sessions_dir / f"{name}.jsonl"))
        return render(request, "session.html", "sessions", name=name, items=items, recorded=recorded_at(name), title=f"Recording {name}, Sandbox Window")

    # ---- seed and snapshots
    def seed_page(request: Request, status: int = 200, report: str | None = None, error: str | None = None, result: dict | None = None):
        shipped = []
        for name in fixtures.available():
            try:
                shipped.append({"name": name, "count": len(fixtures.load(fixtures.find(name), now=ctx.now).opportunities)})
            except fixtures.FixtureError:
                shipped.append({"name": name, "count": 0})
        return render(request, "seed.html", "seed", status=status, fixtures=shipped, snapshots=snapshot.list_snapshots(ctx),
                      report=report, error=error, result=result)

    @app.get("/seed", response_class=HTMLResponse)
    def seed_get(request: Request):
        return seed_page(request)

    @app.post("/seed/{fixture}", response_class=HTMLResponse)
    def seed_post(request: Request, fixture: str, dry_run: str = Form("1")):
        try:
            report = seed.seed(ctx, fixture, dry_run=dry_run != "0")
        except fixtures.FixtureError as exc:
            return seed_page(request, status=404, error=str(exc))
        except ClientError as exc:
            return seed_page(request, status=error_status(exc), error=error_text(exc))
        return seed_page(request, report=report.text(), result={"text": "Done."})

    @app.post("/snapshot/save", response_class=HTMLResponse)
    def snapshot_save(request: Request, name: str = Form(...)):
        try:
            path = snapshot.save(ctx, name)
        except ValueError as exc:
            return seed_page(request, status=400, error=str(exc))
        except ClientError as exc:
            return seed_page(request, status=error_status(exc), error=error_text(exc))
        return seed_page(request, result={"text": f"Saved {path.name}."}, report=f"Saved {path}")

    @app.post("/snapshot/restore", response_class=HTMLResponse)
    def snapshot_restore(request: Request, name: str = Form(...), dry_run: str = Form("1")):
        try:
            report = snapshot.restore(ctx, name, dry_run=dry_run != "0")
        except (KeyError, ValueError) as exc:
            return seed_page(request, status=404 if isinstance(exc, KeyError) else 400,
                             error=str(exc.args[0]) if isinstance(exc, KeyError) else str(exc))
        except ClientError as exc:
            return seed_page(request, status=error_status(exc), error=error_text(exc))
        return seed_page(request, report=report.text(), result={"text": "Done."})

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        return render(request, "about.html", "about", example=redact.mask_account("123412345678"))

    @app.get("/contract", response_class=HTMLResponse)
    def contract_page(request: Request):
        return render(request, "contract.html", "contract", last=contract.last_report(ctx))

    return app
