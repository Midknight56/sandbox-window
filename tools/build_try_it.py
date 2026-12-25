"""Build the try-it page: a static folder a judge can open with no login, no AWS account and no network.

Usage: python tools/build_try_it.py [--out try-it]

It renders the real screens of the app (the same templates and routes) from a saved recording of real reads
(docs/try-it/recorded.json) and the text the real commands printed (docs/try-it/terminal.json), then writes plain
HTML files with relative links, the app's own CSS, script and font files. Nothing is read from the network.
Run `python tools/record_try_it.py` to take a new recording (it needs a key; reads only).
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from pckit import config, redact  # noqa: E402
from pckit.fake import FakePartnerCentral  # noqa: E402
from sandbox_window import context, data  # noqa: E402
from sandbox_window.web import app as webapp  # noqa: E402

REC = ROOT / "docs" / "try-it"
KESTREL, TIDEWELL = "O16579677", "O16579824"
REFUSED = ("ValidationException: ACTION_NOT_PERMITTED lifeCycle.reviewStatus:You cannot perform UpdateSandbox action. "
           "lifeCycle.reviewStatus is not editable if status is Approved;ACTION_NOT_PERMITTED lifeCycle.reviewComments:"
           "You cannot perform UpdateSandbox action. lifeCycle.reviewComments is not editable if status is Approved")
HOST = "127.0.0.1:8765"


def load(name: str):
    return json.loads((REC / name).read_text(encoding="utf-8"))


def make_ctx(rec: dict, kestrel_before: bool, tmp: Path):
    """The real screens, on the in memory Sandbox, filled with the saved real records."""
    fake = FakePartnerCentral(clock=lambda: datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc), account="123456789012")
    for row in rec["rows"]:
        fake.opportunities[row["Id"]] = copy.deepcopy(rec["records"].get(row["Id"], row))
    for record in fake.opportunities.values():   # the recording holds dates as text; the stand in compares dates (else every write answers Conflict)
        for key in ("LastModifiedDate", "CreatedDate"):
            if isinstance(record.get(key), str):
                record[key] = datetime.fromisoformat(record[key])
    if kestrel_before:
        life = fake.opportunities[KESTREL]["LifeCycle"]
        life["Stage"], life["ReviewStatus"] = "Prospect", "Action Required"
    fake.invitations = copy.deepcopy(rec["invitations"])
    fake.benefits = copy.deepcopy(rec["benefits"])
    fake.benefit_applications = copy.deepcopy(rec["applications"])
    for a in rec["attributions"]:
        fake.attributions[a["Id"]] = copy.deepcopy(a)
    settings = config.Settings(key_file=None, profile=None, data_dir=tmp, source_product="Sandbox Window")
    ctx = context.fake_context(settings, fake, now=lambda: datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc))
    # the summary AWS gave, as saved
    original = ctx.selling.get_aws_opportunity_summary
    ctx.selling.get_aws_opportunity_summary = lambda **kw: rec["summaries"].get(kw["RelatedOpportunityIdentifier"]) or original(**kw)
    return ctx


def client(ctx) -> TestClient:
    return TestClient(webapp.create_app(ctx, port=8765, showcase=True), base_url=f"http://{HOST}", headers={"host": HOST})


def get(c: TestClient, path: str) -> str:
    r = c.get(path)
    if r.status_code != 200:
        raise SystemExit(f"{path}: HTTP {r.status_code}")
    return r.text


def post(c: TestClient, path: str, form: dict) -> str:
    r = c.post(path, data=form, headers={"origin": f"http://{HOST}"})
    return r.text


PAGES = {"/": "board.html", "/invitations": "invitations.html", "/benefits": "benefits.html", "/revenue": "revenue.html",
         "/events": "events.html", "/sessions": "sessions.html", "/seed": "seed.html", "/contract": "contract.html",
         "/about": "about.html"}


def localise(html: str, board: str, kestrel_to: str | None = None) -> str:
    """Make a page of the app a plain file: relative links only, no form, no button that needs a server."""
    html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    html = html.replace('class="home" href="/"', 'class="home" href="index.html"')      # the name in the header goes to the start of the walk
    html = re.sub(r'(other records? (?:is|are) hidden\.)(</span>|</p>)', r'\1 They are test records of other runs. In the app, Show everything lists them.\2', html)

    def link(m: re.Match) -> str:
        target = m.group(1)
        if target == "/":
            return f'href="{board}"'
        if target in PAGES:
            return f'href="{PAGES[target]}"'
        found = re.fullmatch(r"/o/(O\d+)", target)
        if found:
            if found.group(1) == KESTREL and kestrel_to:
                return f'href="{kestrel_to}"'
            return f'href="o-{found.group(1)}.html"'
        found = re.fullmatch(r"/sessions/([\w.-]+)", target)
        if found:
            return f'href="sessions-{found.group(1)}.html"'
        return m.group(0)
    html = re.sub(r'href="(/[^"]*)"', link, html)
    # the toggle to show every record needs the whole list of records: not in the walk through
    html = re.sub(r'<a class="btn" href="[^"]*" data-testid="toggle-all">.*?</a>', "", html, flags=re.S)
    return html


def drop_forms(html: str, note: str) -> str:
    return re.sub(r'<form .*?</form>', f'<p class="empty">{note}</p>', html, flags=re.S)


def retitle(html: str, title: str) -> str:
    """Every page of the walk has a title of its own (the tab and a list of tabs tell the pages apart)."""
    return re.sub(r"<title>.*?</title>", f"<title>{title}</title>", html, count=1, flags=re.S)


def about_back(html: str) -> str:
    """The About page of the walk goes back to where the reader came from (the start when the page was opened alone)."""
    back = '<p><a class="btn" href="index.html" data-back data-testid="back">Back</a></p>\n'
    return html.replace('<div data-testid="about-what">', back + '<div data-testid="about-what">', 1)


def seed_walk(html: str, term: dict) -> str:
    """The seed page of the walk: no buttons (said once, at the top), the result of the seed of step 6 and the snapshot of step 8."""
    html = re.sub(r'<form .*?</form>', "", html, flags=re.S)
    note = ('<p class="empty" data-testid="walk-seed-note">In the app, this page has a button for each of these: seed, save and restore. '
            'The walk shows them in steps 6 and 8.</p>\n')
    html = html.replace("<h3>Fixtures</h3>", note + "<h3>Fixtures</h3>", 1)
    html = re.sub(r'<p class="empty" data-testid="empty-snapshots">No snapshots yet\.</p>',
                  '<p class="row" data-testid="snapshot-film"><span class="mono">film</span> <a href="step-08.html">Saved in step 8</a></p>', html)
    counts = webapp._pieces("\n".join(term["seed"]["text"].splitlines()[:3]))      # an id with hyphens stays on one line
    html = html.replace('<p class="empty">Nothing run yet.</p>',
                        f'<p>The seed run of <a href="step-06.html">step 6</a>, as recorded:</p><pre class="report" data-testid="report">{counts}</pre>', 1)
    return html


def no_poll(html: str) -> str:
    """The button that asks the Sandbox for new changes needs a server: the page lists the changes of the run instead."""
    html = re.sub(r'<button type="button" class="btn primary" data-testid="check-now".*?</button>', "", html, flags=re.S)
    html = re.sub(r'<p class="empty" data-testid="events-loading" hidden>Checking</p>\s*<p class="empty" data-testid="events-status"></p>', "", html)
    return html.replace("<h3>Check now</h3>", "<h3>The recorded run</h3><p>In the app, a button here asks AWS for new changes. This page lists the changes the recorded run found.</p>")


def walk_bar(index: int, total: int, text: str, prev: str | None, nxt: str | None) -> str:
    back = f'<a class="btn" href="{prev}" data-testid="walk-back">Back</a>' if prev else ""
    label = "To the start" if index == total else "Next"        # the last step goes back to the start, not to another page
    more = f'<a class="btn primary" href="{nxt}" data-testid="walk-next">{label}</a>' if nxt else ""
    return (f'<div class="walk" data-testid="walk"><span class="walk-count">Recorded walk through, step {index} of {total}</span>'
            f'<span class="walk-text" data-testid="walk-text">{text}</span>'
            f'<span class="walk-links">{back}{more}<a class="btn" href="index.html" data-testid="walk-all">All steps</a></span></div>')


def menu_bar() -> str:
    return ('<div class="walk" data-testid="walk"><span class="walk-count">Recorded walk through</span>'
            '<span class="walk-text" data-testid="walk-text">This screen is part of the app, shown with the data of the recorded run.</span>'
            '<span class="walk-links"><a class="btn primary" href="step-01.html" data-testid="walk-start">Start the walk</a>'
            '<a class="btn" href="index.html" data-testid="walk-all">All steps</a></span></div>')


def put_bar(html: str, bar: str) -> str:
    return html.replace("<body>\n", "<body>\n" + bar + "\n", 1)


def terminal_page(env, blocks: list[dict], heading: str, notes: list[str], active: str | None = None, board: str = "board.html") -> str:
    # a plain terminal window of its own: the app has no such screen, so the walk does not draw one inside the app's frame
    html = env.get_template("terminal_window.html").render(product="Sandbox Window", blocks=blocks, title=blocks[-1]["command"] if blocks else "")
    return localise(html, board)


def main(out: Path) -> int:
    rec, term = load("recorded.json"), load("terminal.json")
    # one word in a customer text of the recording is shown in other words (the page carries no label words)
    raw = re.sub(r"\bdemo\b", "walk through", json.dumps(rec))
    rec = json.loads(raw)
    tmp = Path(tempfile.mkdtemp(prefix="tryit-"))
    env = webapp._env(True)
    files: dict[str, str] = {}

    def settle(ctx, tmp_dir: Path):
        (tmp_dir / "sessions").mkdir(parents=True, exist_ok=True)
        for p in (REC / "sessions").glob("*.jsonl"):
            shutil.copy(p, tmp_dir / "sessions" / p.name)
        (tmp_dir / "contract" / "results").mkdir(parents=True, exist_ok=True)
        shutil.copy(REC / "contract" / "last.json", tmp_dir / "contract" / "results" / "last.json")
        for line in term["events"]["text"].splitlines():
            utc, kind, ident = re.split(r"\s{2,}", line.strip())
            ctx.store.add_event({"utc": utc, "detail_type": kind, "catalog": "Sandbox", "identifier": ident})

    # ---- before: Kestrel has Action Required and is in Prospect
    before_dir = tmp / "before"
    before = make_ctx(rec, True, before_dir)
    settle(before, before_dir)
    cb = client(before)
    board_before = get(cb, "/")
    opp_before = get(cb, f"/o/{KESTREL}")
    # the app's own route plays the AWS side, then tries a change on an Approved record
    approved = post(cb, f"/o/{KESTREL}/play", {"action": "approve", "comments": ""})
    refused = post(cb, f"/o/{KESTREL}/play", {"action": "action_required", "comments": "Please add the buyer phone number."})
    # the stand in must have refused for the right reason, and the review must stand at Approved on the AWS side, before AWS's own words go on the page
    def aws_review(html: str) -> str | None:
        found = re.search(r'data-testid="review-status">([^<]*)<', html.split('data-testid="side-aws"')[1])
        return found.group(1) if found else None
    assert 'class="notice bad"' not in approved, "step 4 holds an error notice"
    assert aws_review(approved) == "Approved", f"step 4: the AWS side says {aws_review(approved)}"
    notice = re.search(r'<div class="notice bad"[^>]*>(.*?)</div>', refused, flags=re.S)
    assert notice and "ACTION_NOT_PERMITTED" in notice.group(1) and "Conflict" not in notice.group(1), f"step 5: the stand in refused for another reason: {notice and notice.group(1)[:120]}"
    assert aws_review(refused) == "Approved", f"step 5: the AWS side says {aws_review(refused)}"
    refused = re.sub(r'(<div class="notice bad"[^>]*>).*?(</div>)', lambda m: m.group(1) + REFUSED + m.group(2), refused, count=1, flags=re.S)
    assert REFUSED in refused, "the refusal text is not on the page"

    # ---- after: the state the run ended in
    after_dir = tmp / "after"
    after = make_ctx(rec, False, after_dir)
    settle(after, after_dir)
    ca = client(after)
    board_after = get(ca, "/")
    menu = {name: get(ca, path) for path, name in PAGES.items()}
    opps = {oid: get(ca, f"/o/{oid}") for oid in rec["records"]}
    sessions = sorted(p.stem for p in (REC / "sessions").glob("*.jsonl"))
    session_pages = {n: get(ca, f"/sessions/{n}") for n in sessions}
    events_page = get(ca, "/events")

    def count(html: str, testid: str) -> str:
        return re.search(rf'data-testid="{testid}">(\d+)<', html).group(1)

    shown, approved_n, ar = (count(board_before, "stat-records"), count(board_before, "stat-approved"), count(board_before, "stat-action-required"))
    shown2, approved2, ar2 = (count(board_after, "stat-records"), count(board_after, "stat-approved"), count(board_after, "stat-action-required"))
    rows_json = data.dump(rec["rows"]).splitlines()

    # why the session lists one Qualified deal and the board two: the files prove the order (the session first, the change of Kestrel later)
    session_utc = json.loads((REC / "sessions" / f"{sessions[0]}.jsonl").read_text(encoding="utf-8").splitlines()[0])["utc"]
    kestrel_utc = next(re.split(r"\s{2,}", l.strip())[0] for l in term["events"]["text"].splitlines() if l.strip().endswith(KESTREL))
    assert datetime.fromisoformat(session_utc) < datetime.fromisoformat(kestrel_utc), "the session was not recorded before the change of Kestrel"
    assert sum(1 for r in rec["records"].values() if r["LifeCycle"]["Stage"] == "Qualified") == 2, "the board does not show two Qualified deals"
    assert "1 Qualified opportunity" in session_pages[sessions[0]], "the recorded answer does not say one Qualified deal"
    later = (f"The agent answered at {webapp._when(session_utc).striptags()} that it sees one Qualified deal. "
             f"Kestrel Logistics was moved to Qualified later, in step 6. Its change is an event at {webapp._when(kestrel_utc).striptags()} (step 12), so the board now shows two.")
    steps = [
        ("Without a screen, you read the records as raw JSON", "step-01.html", "Without a screen, you read the records as raw JSON. AWS's guide names a default solution to use. The catalog lists none."),
        ("The same records as a board", "step-02.html", f"The same records as a board: {shown} deals, {approved_n} Approved, {ar} where AWS asked for changes. Open Kestrel Logistics."),
        ("Open a deal and read AWS's review", "step-03.html", "AWS's review says Action Required and gives its comment. Press <a class=\"walk-jump\" href=\"#play-approve\">Approve</a> to play the AWS side."),
        ("The review turns Approved", "step-04.html", "The status turns Approved. Now press <a class=\"walk-jump\" href=\"#play-action-required\">Ask for changes</a> on the same deal."),
        ("AWS refuses a change after Approved", "step-05.html", "Once approved, AWS refuses a change, and the screen shows its words."),
        ("Run the seed again", "step-06.html", "Run the seed again: nothing new is made, one approved deal moves on, and AWS's refusals print in its own words."),
        ("The board after the seed", "step-07.html", f"The board now: {shown2} deals, {approved2} Approved, {ar2} where AWS asked for changes. Committed and Launched stay empty: the catalog has no valid solution."),
        ("Save a copy of the pipeline", "step-08.html", "Save a copy of the whole pipeline. The restore is a dry run: nothing is missing today."),
        ("Ask the Partner Central agent", "step-09.html", "Ask the Partner Central agent. When it wants to change a deal, it waits for a named person."),
        ("A named person says yes", "step-10.html", "Maya approves, and the agent writes the change."),
        ("The next steps changed in AWS", "step-11.html", "The record in AWS now holds the new next steps."),
        ("The change events", "step-12.html", "Every change arrives as an event you can read. These were listed by the run."),
        ("The plugin for a coding tool", "step-13.html", "A short client lists the nine tools of the plugin, then reads the pipeline."),
        ("The contract page", "step-14.html", "The contract page keeps the last check that the agent still answers the way you rely on."),
        ("The outside check", "step-15.html", "We checked 7 answers against AWS: 5 matched, 2 refused with AWS's own text, 0 wrong."),
        ("A recorded agent session", "step-16.html", "A recorded agent session, as the app shows it: your message on one side, the agent's answer on the other. No network and no AWS account. " + later),
    ]
    total = len(steps)
    nav_target = lambda i: steps[i][1] if 0 <= i < total else None

    def step(i: int, html: str) -> None:
        bar = walk_bar(i + 1, total, steps[i][2], nav_target(i - 1) or "index.html", nav_target(i + 1) or "index.html")
        files[steps[i][1]] = put_bar(retitle(html, f"Step {i + 1} of {total}, Sandbox Window"), bar)

    play_note = "The walk through plays one deal. In the app, the Approve and Ask for changes buttons play the AWS review of any deal."
    # 1 raw json + solutions
    blocks = [{"command": term["solutions"]["command"], "text": term["solutions"]["text"], "took": term["solutions"]["took"]},
              {"command": "sbw list opportunities --json", "text": "\n".join(rows_json[:36]),
               "more": f"... {len(rows_json) - 36} more lines", "took": "0.5 s"}]
    step(0, terminal_page(env, blocks, "What the commands show",
                          ["There is no screen from AWS, so the records come back as raw JSON.", "AWS's guide names a default solution. The catalog lists none."], board="step-02.html"))
    # 2 board before
    step(1, localise(board_before, "step-02.html", "step-03.html"))
    # 3 Kestrel before: Approve is the next step
    h = localise(opp_before, "step-02.html")
    h = re.sub(r'<form .*?</form>', '<p><a class="btn primary" href="step-04.html" id="play-approve" data-testid="play-approve">Approve</a></p>', h, flags=re.S)
    step(2, h)
    # 4 approved: Ask for changes is the next step
    h = localise(approved, "step-02.html")
    h = re.sub(r'<form .*?</form>', '<p><a class="btn" href="step-05.html" id="play-action-required" data-testid="play-action-required">Ask for changes</a></p>', h, flags=re.S)
    step(3, h)
    # 5 refused
    h = drop_forms(localise(refused, "step-02.html"), "The review stays Approved.")
    step(4, h)
    # 6 seed
    step(5, terminal_page(env, [{"command": term["seed"]["command"], "text": term["seed"]["text"], "took": term["seed"]["took"]}], "What this shows",
                          ["The seed is safe to run again. It made nothing new.", "It moved Kestrel Logistics on to Qualified, because AWS had approved it.",
                           "The steps to Committed and Launched were refused in AWS's own words."]))
    # 7 board after
    step(6, localise(board_after, "step-07.html"))
    # 8 snapshot
    step(7, terminal_page(env, [{"command": term[k]["command"], "text": term[k]["text"], "took": term[k]["took"]} for k in ("snapshot_save", "snapshot_restore")],
                          "What this shows", ["The save wrote every record to one file.", "The restore is a dry run. It puts back only what is missing, and nothing is missing today."], "seed"))
    # 9, 10 agent
    step(8, terminal_page(env, [{"command": term["ask"]["command"], "text": term["ask"]["text"], "took": term["ask"]["took"]}], "What this shows",
                          ["The agent did not write. It asked for approval and stopped.", "Nothing is written until a named person says yes."]))
    step(9, terminal_page(env, [{"command": term[k]["command"], "text": term[k]["text"], "took": term[k]["took"]} for k in ("ask", "decide")], "What this shows",
                          ["The named person answered with a name: Maya.", "Then the agent wrote the change."]))
    # 11 Tidewell
    step(10, drop_forms(localise(opps[TIDEWELL], "board.html"), play_note))
    # 12 events
    h = localise(events_page, "board.html")
    step(11, no_poll(h))
    # 13 plugin
    step(12, terminal_page(env, [{"command": term["mcp"]["command"], "text": term["mcp"]["text"], "took": term["mcp"]["took"]}], "What this shows",
                           ["The plugin works with any MCP client.", "Here a short client starts it, lists its nine tools and calls one."]))
    # 14 contract
    step(13, localise(menu["contract.html"], "board.html"))
    # 15 outside check
    outside = json.loads((ROOT / "docs/outside-check/results-2026-12-22.json").read_text(encoding="utf-8"))
    live, rep = outside["contract_live"], outside["replays"]
    r_ok = sum(1 for r in rep["recordings"] if r["matched"] == r["steps"] and not r["wrong"])
    text = "\n".join([f"Outside check of {outside['date']}, catalog {outside['catalog']}",
                      f"  live contract cases on the real Sandbox: {live['matched']} matched, {live['skipped']} refused by AWS, {live['wrong']} wrong",
                      f"  replay pages against the recorded agent sessions: {r_ok} of {rep['total']} matched, {sum(r['wrong'] for r in rep['recordings'])} wrong",
                      f"  total: {live['matched'] + r_ok + live['skipped'] + live['wrong']} checks, {live['matched'] + r_ok} matched, {live['skipped']} refused, {live['wrong']} wrong"])
    step(14, terminal_page(env, [{"command": "python film/show_outside.py docs/outside-check/results-2026-12-22.json", "text": text, "took": "0.1 s"}], "What this shows",
                           ["Two cases need a Launched deal, and AWS accepts none, so they are refused with AWS's own text.", "The results file is in the repository."]))
    # 16 replay
    step(15, localise(session_pages[sessions[0]], "board.html"))

    # ---- the pages of the menu, with the walk bar for pages outside the walk
    for name, html in menu.items():
        h = localise(html, "board.html")
        if name == "seed.html":
            h = seed_walk(h, term)
        if name == "events.html":
            h = no_poll(h)
        if name == "about.html":
            h = about_back(h)
        files[name] = put_bar(h, menu_bar())
    for oid, html in opps.items():
        files[f"o-{oid}.html"] = put_bar(drop_forms(localise(html, "board.html"), play_note), menu_bar())
    for n, html in session_pages.items():
        files[f"sessions-{n}.html"] = put_bar(localise(html, "board.html"), menu_bar())
    # the sessions list, with links to the saved pages
    files["index.html"] = localise(env.get_template("intro.html").render(
        product="Sandbox Window", title="A recorded walk through, Sandbox Window", catalog="Sandbox", nav=webapp.NAV, active=None, state=None, result=None, error=None,
        steps=[{"title": t, "file": f} for t, f, _ in steps]), "step-02.html")

    # ---- write the folder
    if out.exists():
        shutil.rmtree(out)
    (out / "static").mkdir(parents=True)
    src = ROOT / "src" / "sandbox_window" / "web" / "static"
    css = (src / "app.css").read_text(encoding="utf-8").replace('url("/static/fonts/', 'url("fonts/')
    (out / "static" / "app.css").write_text(css, encoding="utf-8")
    shutil.copy(src / "app.js", out / "static" / "app.js")
    shutil.copytree(src / "fonts", out / "static" / "fonts")
    def unlink(html: str) -> str:
        """A link to a deal with no page of its own in the walk is plain text (an event id with no recorded deal)."""
        return re.sub(r'<a href="(o-O\d+\.html)"[^>]*>(.*?)</a>', lambda m: m.group(0) if m.group(1) in files else m.group(2), html, flags=re.S)
    for name, html in files.items():
        text = redact.mask_text(unlink(html))
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"wrote {len(files)} pages and {len(list((out / 'static').rglob('*.*')))} static files to {out} ({size:,} bytes)")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "try-it")
    sys.exit(main(parser.parse_args().out))
