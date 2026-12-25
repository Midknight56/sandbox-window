A partner team that follows the AWS developer guide for the Sandbox meets two limits on day one. The guide page ["Testing in a sandbox for the Selling API"](https://docs.aws.amazon.com/partner-central/latest/developer-guide/testing-sandbox.html) says: “Use the default solution "S-1234567" for testing the AssociateOpportunity action.” On 22 Dec 2026 the real Sandbox refused that id with its own words, “added to the opportunity is not Valid”, and ListSolutions returned 0 solutions, so 0 test deals could reach the Committed or Launched stage ([probe results](https://github.com/Midknight56/sandbox-window/blob/main/docs/PROBE-RESULTS.md)). The guide page ["Testing in a sandbox"](https://docs.aws.amazon.com/partner-central/latest/developer-guide/testing.html) also says: “AWS does not provide a user interface to the sandbox environment.” It adds that AWS refreshes the sandbox data once per year, so the Sandbox has 1 refresh a year and 0 screens from AWS.

Sandbox Window is for the people who build on the Partner Central APIs and the Partner Central agent, such as a partner's integration developer. It gives the Sandbox a board, 1 command that puts your deals back, and an AWS side you can play. You seed invented customers into the Sandbox from a file, so a lost pipeline is one command to rebuild. You see the pipeline on a board. You play the AWS review yourself, watch the change arrive, save a copy and put it back, and ask the Partner Central agent a question. Through `sbw` and the plugin, every write the agent asks for waits for a named person's yes.

It fits the theme because it brings Partner Central into the tools a team already uses: a web screen, a command line, and a plugin (an MCP server, nine tools) for a coding tool. It is for Track 4, Community Connectors, under the Apache 2.0 licence. It uses the Partner Central agent through the Partner Central MCP server, and the Partner Central APIs: Selling (opportunities), Benefits, Account and Revenue Measurement.

## Judging criteria at a glance

**Technological Implementation.** The screens, the command line and the plugin make their calls through one kit, `pckit` (the probes in `probes` keep their own small helpers). The kit signs the agent calls with SigV4 and reads the agent's reply, including the approval request ([mcp_client.py](https://github.com/Midknight56/sandbox-window/blob/main/src/pckit/mcp_client.py), [agent_reply.py](https://github.com/Midknight56/sandbox-window/blob/main/src/pckit/agent_reply.py)). A guard refuses a write to the live `AWS` catalog before a call is made, in the selling, revenue and account helpers and so in tidy ([guard.py](https://github.com/Midknight56/sandbox-window/blob/main/src/pckit/guard.py)). A write that the agent asks for waits for a named person in a local store ([approvals.py](https://github.com/Midknight56/sandbox-window/blob/main/src/pckit/approvals.py)). The kit also holds an in memory Sandbox that follows the rules the real one showed us ([fake.py](https://github.com/Midknight56/sandbox-window/blob/main/src/pckit/fake.py)). On 22 Dec 2026 the 5 live contract cases ran once on the real Sandbox: 3 matched what the in memory Sandbox does, 2 stayed skipped with AWS's own refusal text (they need a Launched opportunity), and 0 were wrong. Then 2 of 2 replay pages matched the recorded real agent sessions they were made from, step by step, with 0 misses ([results-2026-12-22.json](https://github.com/Midknight56/sandbox-window/blob/main/docs/outside-check/results-2026-12-22.json), [outside_check.py](https://github.com/Midknight56/sandbox-window/blob/main/tools/outside_check.py)). Proof today: 1,276 tests pass with no live call (767 unit, 5 contract on the fake, 504 end to end in a headless browser) and 44 are skipped (5 live contract cases that need a key, and 39 browser cases that belong to another screen size), and 14 probes asked the real Sandbox real questions ([PROBE-RESULTS.md](https://github.com/Midknight56/sandbox-window/blob/main/docs/PROBE-RESULTS.md)).

**Design.** One product, not a proof of concept: 11 screens (board, opportunity, invitations, benefits, revenue, events, sessions, session, seed, contract, about), a command line with 15 commands, and a plugin with 9 tools. The screens run at 3 sizes in the tests (1366 by 768, 1920 by 1080 and a 390 pixel phone), and a test fails on a console error (a few expected 400 and 404 answers are allowed), on a sideways scroll at the phone size, and on text that spills out of its box or has a contrast under 4.5 to 1 ([conftest.py](https://github.com/Midknight56/sandbox-window/blob/main/tests/e2e/conftest.py), [app.py](https://github.com/Midknight56/sandbox-window/blob/main/src/sandbox_window/web/app.py)). Every 12 digit number shows as `1234••••5678` on the screens and in command output (the local data folder keeps the raw text). The seed, play, restore and tidy steps write at most once a second.

**Potential Impact.** The audience is a partner's integration developer, and the problem is in AWS's own guide (the story above). Today the tool seeds 20 invented opportunities from 3 fixture files ([fixtures](https://github.com/Midknight56/sandbox-window/tree/main/fixtures)), and a test proves that a second seed creates nothing new. On the real Sandbox it closed 33 leftover test records in one run on 22 Dec 2026 with 0 failures and said "Nothing to tidy" on the second run ([PROBE-RESULTS.md](https://github.com/Midknight56/sandbox-window/blob/main/docs/PROBE-RESULTS.md); the command is tested in [test_tidy_cmd.py](https://github.com/Midknight56/sandbox-window/blob/main/tests/sbw/test_tidy_cmd.py)). It also writes down every rule we met in the Sandbox, with AWS's own refusal text, so the next developer does not find them again ([PROBE-RESULTS.md](https://github.com/Midknight56/sandbox-window/blob/main/docs/PROBE-RESULTS.md)). We have not yet measured hours saved.

**Innovation/Idea.** AWS gives no screen and no AWS side in the Sandbox. This tool plays the AWS review, so a partner can see an opportunity go from Pending Submission to Approved ([play.py](https://github.com/Midknight56/sandbox-window/blob/main/src/sandbox_window/play.py)). It saves and restores a pipeline ([snapshot.py](https://github.com/Midknight56/sandbox-window/blob/main/src/sandbox_window/snapshot.py)). It runs a contract check that tells you when the agent stops answering the way you rely on ([contract.py](https://github.com/Midknight56/sandbox-window/blob/main/src/sandbox_window/contract.py)). It turns a recorded agent session into a page that needs no network ([replay_export.py](https://github.com/Midknight56/sandbox-window/blob/main/src/sandbox_window/replay_export.py)). We did not compare it with other projects.

**Presentation.** The board below was read from the real Sandbox on 22 Dec 2026, with Committed and Launched empty because the Sandbox has no valid solution (a [phone width picture](https://github.com/Midknight56/sandbox-window/blob/main/docs/pictures/board-phone.png) is in the repo too). Two diagrams are in the repo: [architecture](https://github.com/Midknight56/sandbox-window/blob/main/docs/pictures/architecture.png) and the [flow with three approval points](https://github.com/Midknight56/sandbox-window/blob/main/docs/pictures/flow.png); their sources are [architecture.svg](https://github.com/Midknight56/sandbox-window/blob/main/docs/diagrams/architecture.svg) and [flow.svg](https://github.com/Midknight56/sandbox-window/blob/main/docs/diagrams/flow.svg).

![The Sandbox Window board, read from the real Sandbox on 22 Dec 2026](docs/pictures/board.png)

The picture above is the board as it was on 22 Dec 2026.

Film (2:52, with voice and captions): https://www.youtube.com/watch?v=0q4lllmw3FQ

Try it in a browser with no AWS account (a recorded walk through, no login): https://sandbox-window-walk.pages.dev/

The walk is built from saved real answers of 22 and 23 Dec 2026 (UTC): 38 reads of the real Sandbox, the words the real commands printed in the first film run, and 2 saved agent sessions. The app's in memory copy plays them back, so the page sends nothing anywhere.

What the Sandbox does not allow: the stages Committed and Launched need a valid solution, and this Sandbox has none (`S-1234567` was refused). The seed stops there and prints the Sandbox's own words. Revenue entries need a Launched opportunity, so they are not shown working.

## What runs on real data in the film

The board, the commands and the agent's answers in the film ran live on the real Sandbox catalog on 23 Dec 2026. The contract page, the outside check and the replayed agent session show saved real runs of 22 Dec. Nothing is a mock up. Each command's answer ends with the time it took. `sbw decide` is shown with the real approval id of that run. The film shows each command in a plain terminal window, the way it looks on your PC. The app itself has no terminal screen.

| Part of the film | What ran | Real data |
| --- | --- | --- |
| The board | The web screens (`sbw serve --showcase`) | 14 records read live from the Sandbox catalog |
| The two AWS guide pages | Loaded live, with the sentences marked | AWS's own words |
| Raw JSON, `sbw list opportunities --json` | The command line | The catalog's records |
| Play the AWS side | One approve that worked, and one change that AWS refused | AWS's own refusal text (an Approved review cannot be changed back) |
| `sbw seed week-of-pipeline` | Run again on the real catalog | Created 0, skipped 11, one deal brought up to date, and AWS's own refusals for Committed and Launched |
| `sbw snapshot save` and `restore` | Save is real; restore is a dry run | Every record read live; nothing is missing today, so nothing is restored |
| `sbw ask` and `sbw decide` | The Partner Central agent, 2 messages | A write that waits for a named person's yes, then changes the next steps in AWS |
| `sbw events tail` | The poller | The changes made a few minutes earlier |
| The plugin | A short client calls `sbw mcp` over stdio | Nine tools, one live read |
| The contract and outside check | `docs/outside-check/results-2026-12-22.json` | 7 checks, 5 matched, 2 refused with AWS's text, 0 wrong |

What the film does not show: any Committed or Launched card, any revenue entry, and a wipe of the Sandbox. The Sandbox refuses the first two and cannot delete a record. Details, call counts and the rule found on camera are in [docs/FILM.md](https://github.com/Midknight56/sandbox-window/blob/main/docs/FILM.md).

## Try it

You need Python 3.12 or newer, and for the live steps an AWS key for an IAM user (a login made for programs) that may use the Partner Central APIs. Use the Sandbox catalog only. Steps 1 and 2 download packages and a browser. Steps 3 and 4 need no key and no network. Steps 5 to 11 need the key, except the dry run in step 7, which needs none.

The commands below are for Windows (PowerShell). On macOS or Linux, write `.venv/bin/python` where you see `.venv\Scripts\python`, activate with `source .venv/bin/activate`, and use `/` in paths (`tools/gate.py`, `try-it/index.html`).

1. Install: `python -m venv .venv`, then `.venv\Scripts\python -m pip install -e ".[dev]"`. Then activate the environment (`.venv\Scripts\activate`) so that the `sbw` command is found in the steps below.
2. Install the browser for the browser tests: `.venv\Scripts\python -m playwright install chromium`. A plain `pytest` skips the browser tests when less than 8 GB of memory is free. `tools/gate.py` does not skip them: it marks that step "waits" and ends with code 1, so free some memory and run it again.
3. Run the checks with no key and no network use: `.venv\Scripts\python tools\gate.py --no-live`. It runs lint, unit, contract on the fake, end to end, and then the whole suite once more in one process, so it takes about ten minutes.
4. Want to see it with no key and no network? Run `.venv\Scripts\python tools\build_try_it.py` (it needs step 1), then open `try-it\index.html`. It is the recorded walk through described above. The hosted copy is at https://sandbox-window-walk.pages.dev/.
5. Point the tool at your key: set `PCKIT_KEY_FILE` to a JSON file with `aws_access_key_id` and `aws_secret_access_key`, or set `PCKIT_PROFILE` to an AWS profile. Without one of them `sbw doctor` says what is missing.
6. Check the four doctor tests: `sbw doctor`. On a new account it says "no Sandbox partner yet. Make one first." Make it once with `.venv\Scripts\python probes\p01_identity.py` (see Probes below), then wait a minute.
7. Look at what the seed would do: `sbw seed week-of-pipeline --dry-run`. Then run it without `--dry-run`.
8. Open the screens: `sbw serve`, then go to `http://127.0.0.1:8765`.
9. Play the AWS side from the command line or the opportunity page: `sbw play approve <opportunity id>`, with an id from `sbw list opportunities`.
10. Save a copy with `sbw snapshot save NAME`. A restore is a dry run until you add `--apply`.
11. For a coding tool: copy `integrations/mcp-client/mcp.example.json` into your MCP client's settings and run `sbw mcp`. The example holds a Windows path; on macOS or Linux the command is `.venv/bin/sbw`. The client must also pass `PCKIT_KEY_FILE` or `PCKIT_PROFILE`: the `env` part of the example file is the best way.

The first AWS call after a new Sandbox partner is made can be refused for about a minute (52 seconds were seen). `sbw doctor` says so in words when it meets that refusal, and you try again. The kit can wait and retry for up to 120 seconds after `pckit.account.ensure_sandbox_partner` made the partner; probe P1 makes its partner another way, so it does not.

## What is in the kit

| Part | What it does |
| --- | --- |
| `pckit.config` | Settings from the environment. Never reads or prints a key. |
| `pckit.guard` | Refuses a write to the live `AWS` catalog in the selling, revenue and account helpers. |
| `pckit.aws` | Sessions and clients. Waits out the short delay after a new partner is made. |
| `pckit.selling` | Opportunities, engagements, invitations, and Sandbox only helpers that play the AWS side. |
| `pckit.revenue` | Revenue attributions and monthly allocations. |
| `pckit.benefits`, `pckit.account` | Benefits (read only) and the Sandbox partner. |
| `pckit.mcp_client`, `pckit.agent_reply`, `pckit.approvals` | The Partner Central agent: signed calls, reading replies, and a person's approval of each write. |
| `pckit.documents` | Upload a file for the agent. |
| `pckit.cassette`, `pckit.redact` | Record and replay calls with account numbers and emails hidden. |
| `pckit.fake` | An in memory stand in that follows what the Sandbox does. |
| `pckit.ratelimit`, `pckit.clock`, `pckit.errors` | Rate limits, the month lock clock, errors. |

## Tests

```
.venv\Scripts\python -m pytest -q
```

Run it after steps 1 and 2 above. No test calls AWS. `tests\contract` also runs against the real Sandbox when a key file exists and `PCKIT_CONTRACT_LIVE=yes` is set.

## Probes

`probes\p01_identity.py` to `probes\p14_scope.py` are small scripts that ask the Sandbox real questions and save the answers in `probes\out` (not in git). The masked results are in `docs\PROBE-RESULTS.md`. Probe P1 makes a Sandbox partner if none exists: it uses the legal name in the environment variable `PCKIT_PARTNER_LEGAL_NAME` (default `Example Partner Ltd`) and a contact file named by `PCKIT_ALLIANCE_LEAD_FILE`.

## Safety

The kit only writes to the `Sandbox` catalog. Account numbers are masked on the screens, in command output, in recorded sessions and in saved probe results (the id map file next to a recording holds the real numbers, on your own disk). They are not masked in a snapshot file and in the approval store, on your own disk, because a restore needs them.

## Sandbox Window

`sbw` gives the Sandbox a board, 1 command that puts your deals back, and an AWS side you can play.

| Command | What it does |
| --- | --- |
| `sbw doctor` | Four checks: identity, partner, selling read, agent hello. |
| `sbw list <kind>` and `sbw get <kind> <id>` | Read opportunities, invitations, benefit applications, attributions, allocations, solutions. |
| `sbw seed <fixture> [--dry-run]` | Put invented customers into the Sandbox. Running it twice creates nothing new. |
| `sbw play approve`, `action-required`, `referral` | Play the AWS side. |
| `sbw snapshot save`, `restore [--apply]`, `list` | Save the pipeline, put back what is missing. A restore is a dry run unless you add `--apply`. |
| `sbw events tail [--since 15m]` | Opportunities that changed. |
| `sbw ask`, `sbw decide` | Talk to the Partner Central agent. A write waits for a named person's decision. |
| `sbw contract run`, `report` | Check that the agent still answers the way we rely on, and compare with the last run. |
| `sbw record on NAME`, `off`, `sbw export-replay NAME --out DIR` | Record an agent session and turn it into a page with no network use. |
| `sbw serve [--port 8765] [--showcase]` | The screens, on `127.0.0.1` only. `--showcase` leaves the label (fictional) off the customer names. |
| `sbw mcp` | The same tools for a coding tool, over stdio. See `integrations`. |

Fixtures are in `fixtures` (`week-of-pipeline`, `revenue-month`, `launch-day`). Every company ends with "(fictional)" and every address is `example.com`.

### What the Sandbox allows today

The seed goes as far as the Sandbox lets it and prints the Sandbox's own words for each step it refuses. Found on the real Sandbox:
a past target close date is refused on create; an AWS referral is made but never listed; the stage can change only after the review status is set, and not while AWS asks for changes; an Approved review cannot be changed back, so playing the approve is one way only; Committed and Launched need a valid solution, and the Sandbox has none. See `docs/PROBE-RESULTS.md`.

### Gate

```
.venv\Scripts\python tools\gate.py
```

Lint, unit, contract on the fake, end to end in a headless browser (three sizes), the whole suite in one process, then a short run against the real Sandbox when `PCKIT_KEY_FILE` names a key file.

### Use it from a coding tool

`sbw mcp` is an MCP server over stdio with nine tools. The plugin works with any MCP client (a program that talks to tools over the MCP protocol). `integrations/mcp-client/mcp.example.json` is an example config. It was run in one coding tool on 22 Dec 2026: the server connected, listed its nine tools and answered a `sandbox_status` call from the real Sandbox. Run it from the repo folder, or change the command to the full path of `sbw.exe`. In the plugin, the person's yes is the coding tool's own approval step; then `agent_decide` sends the decision with the name that the coding tool passes as `by`. No other coding tool has been tried.

### Tidy up

The Sandbox cannot delete an opportunity. `sbw tidy` lists what is not in the seed set. `sbw tidy --yes` moves those records out of the way (review set to Approved, stage Closed Lost with a reason, one write a second). The board hides them by default and folds Closed Lost. A closed record keeps its identifier.
