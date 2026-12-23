# Sandbox Window: state

Updated 23 Dec 2026. The first public version is `v0.2.0` (one clean commit; the earlier history is kept in a private copy).

## Done

- Kit `pckit`: settings, guard, errors, aws clients, rate limit, mask (12 digits and 4-4-4 groups), clock, agent reply reader, agent client, approvals, selling, revenue, benefits, account, documents, cassette, fake, tidy.
- Probes P1 to P14 written and run. P8 passed (an event reaches the queue). Results in `docs/PROBE-RESULTS.md`.
- Sandbox Window: store, fixtures (3), seed (follows the Sandbox's own order, brings old records up to date), play, snapshot, events (poller and queue reader), contract checks (3), replay export, tidy, plugin server (9 tools), web screens (11 pages, "You | AWS" split), commands (`sbw`), gate, live smoke, picture tools.
- Real Sandbox: tidied (37 closed), seed set of 14 records on the board, one screen high.
- Tests: 660 unit, 68 end to end in a headless browser at three sizes, contract checks on the fake and on the real Sandbox.

- The look: one theme in `static/app.css`, Nunito as files, glass pane between the You side and the AWS side, strip of three numbers on the board. `sbw serve --showcase` leaves the label (fictional) off the customer names. Pictures: `tools/look_pictures.py` (stand in) and `tools/look_pictures_live.py` (real Sandbox, reads only).

## Film (23 Dec 2026)

- DONE: the film (2:52) and a 15 second cut, recorded live on the real Sandbox with Alder Health Partners. Facts, writes and call counts: `docs/FILM.md`. The film file is not committed.
- NOT STARTED here: the upload (not mine) and the film address in the README.
- The Sandbox is no longer as at the first look: an Approved review cannot be changed back. Alder Health Partners is Approved in Technical Validation.

## Blocked

- The Sandbox has no valid solution. Committed and Launched stages, revenue shares (P9, P10 cases a, b, c, f, g, h) and P4 Launched cannot be done live. The tools report the Sandbox's own refusal. A support case is open with AWS (lead's report).

## Not done

- Live pictures of invitations, benefits and revenue (the real Sandbox has no data there).
- Only the `integrations/mcp-client` example config was run in a coding tool. No other coding tool was tried.

## How to run

```
.venv\Scripts\python -m pytest -q --ignore=tests/e2e
.venv\Scripts\python tools\gate.py
```
