# Sandbox Window: test log

Each entry: the date, the command, the result in numbers.
Rule: each test is written first and run against an empty function (a stub that raises NotImplementedError). The red line is pasted here. Then the code is written and the green line is pasted.

## 22 Dec 2026: probe helpers, probe payload builders, kit parts (guard, errors, ratelimit, clock, redact, config)

Red, all tests against empty stubs:

```
.venv\Scripts\python -m pytest -q
158 failed, 1 passed in 1.54s
  tests\pckit   62 failed, 1 passed
  tests\probes  96 failed
```

Green, after the code was written:

```
.venv\Scripts\python -m pytest -q
192 passed in 1.6s
  tests\pckit                        63 passed  (guard, errors, ratelimit, clock, redact, config)
  tests\probes\test_common.py        22 passed
  tests\probes\test_mcp.py           23 passed
  tests\probes\test_builders.py      51 passed  (every probe body is checked against the AWS service definition)
  tests\probes\test_probes_offline.py 33 passed
```

Note on the red run: one test passed against the stubs (`test_approval_expired_message`, which only reads a message from a plain exception). It still means something once the real class exists.

The 33 tests in `test_probes_offline.py` were added after the code. Each kind was shown to fail with a deliberate break, then the break was undone:

| Break | Test that failed |
| --- | --- |
| P4 industry set to a value not in the service definition | `test_enums_used_in_probe_bodies_exist_in_the_service_models` |
| P7 body names the `AWS` catalog | `test_only_two_probes_name_the_live_catalog` |
| A key shaped string added to P6 | `test_no_key_like_text_in_source` |

Compile check: `.venv\Scripts\python -m compileall -q src probes tests` passes.
No test calls AWS or the network. A test fails if a probe starts a network call with no key file.

## 22 Dec 2026: probe parser fixes, then the rest of the kit

Probe code fixes made after live runs, each with a test first (red, then green): reply parser reads JSON inside text (3 red), approval request shape and error member (2 red), P4 full copy and launch defaults (5 red, then 1 red), P11 postal code (1 red). Offline total after these: 203 passed.

Kit parts `aws`, `agent_reply`, `mcp_client`, `approvals`, `fake`, `selling`, `revenue`, `benefits`, `account`, `documents`, `cassette`, plus `tests\contract`. Red, all against empty stubs:

```
.venv\Scripts\python -m pytest -q tests\pckit tests\contract
101 failed, 63 passed (the earlier kit tests), 5 skipped (live contract), 58 errors (fixtures that need the fake)
  agent_reply 10 failed | aws 13 failed | mcp_client 17 failed | approvals 15 failed
  fake 2 failed, 26 errors | selling 13 failed, 12 errors | revenue 4 failed, 8 errors
  benefits_account 1 failed, 5 errors | documents 16 failed, 2 errors | cassette 10 failed
```

Green, after the kit code was written:

```
.venv\Scripts\python -m pytest -q
362 passed, 5 skipped
  new groups: agent_reply 10, aws 13, mcp_client 18 (one added), approvals 15, fake 28, selling 25, revenue 12,
              benefits_account 6, documents 18, cassette 10, contract 5 (fake)
```

Live contract run (the key file and `PCKIT_CONTRACT_LIVE=yes`):

```
PCKIT_CONTRACT_LIVE=yes .venv\Scripts\python -m pytest -q tests\contract
8 passed, 2 skipped in 38.56 s
```

- The same create and get, review copy and approval shape checks pass on the fake and on the real Sandbox.
- Cap and lock are skipped live: they need a Launched opportunity, and the Sandbox has no valid solution (probe P4).
- The first live run of the approval check failed once: the agent answered `complete` with no approval on its first message. A second message in the same session fixes it. The check now allows that (3 agent messages at most).
- Agent messages used by the live checks: 1 + 2 (two runs). No limit error.

## 22 Dec 2026: Sandbox Window, part 1 (store, fixtures, seed, play, list and seed commands)

Red, against empty stubs: `.venv\Scripts\python -m pytest -q tests\sbw` gave `37 failed, 27 errors` (64 tests: store 7, fixtures 24, seed 13, play 7, cli 13).

Green after the code: `426 passed, 5 skipped` for the whole suite (tests\sbw: 64 passed).

Found by a test while writing the store: a plain `with sqlite3.connect(...)` leaves the file open, so it could not be deleted on Windows. Both stores (`sandbox_window.store` and `pckit.approvals`) now close the connection.

## 22 Dec 2026: Sandbox Window, part 2 (snapshot, events, contract, replay export, the other commands)

Red, against empty stubs: snapshot 10 failed, events 8 failed, contract runner 13 failed, replay export 6 failed (37 tests). The commands (`test_cli_more.py`): 20 failed, 1 passed.

Green after the code: `.venv\Scripts\python -m pytest -q tests\sbw` gave 122 passed.

Test mistakes caught on the first green run, fixed in the tests (not in the code): a fixture that shared one fake between two Sandboxes, a sample identifier that began with `sbw:` and so counted as ours, and a poller test that did not move the frozen clock.

## 22 Dec 2026: Sandbox Window, part 3 (plugin server, web screens, end to end)

- **Plugin server** (`test_server_mcp.py`, 17 tests). Red against an empty stub: 4 failed, 2 passed (the two example config files), 11 errors. Green: 17 passed. One test failed on first green: a test helper named a parameter `name`, which clashed with a tool argument (fixed in the test).
- **Web screens** (`test_web_app.py`, 41 tests). Red against an empty stub: 8 failed, 33 errors. Green: 41 passed. One failure on first green was a real bug: a service error on a page was not shown in the error box (fixed in the code).
- **End to end in a headless browser** (`tests\e2e`, three sizes: 1366x768, 1920x1080, 390x844). First full run: 34 passed, then 1 failed because three sizes approved the same opportunity (fixed in the test: each size has its own). Then 6 errors: Chrome logs a 400 or 404 answer as a console error, so the two tests that expect those answers now list them as allowed. Final: **55 passed, 2 skipped** (two phone only checks skipped at the other sizes), 46 s.
- **The measuring checks were shown to catch a fault.** With the gap set to 4px, the edge space to 6px and the button padding to 2px, `board`, `phone board` and `every page` gave `31 failed`. With the real CSS they pass. The checks measure: 16px from the edge, 8px padding, 12px between neighbours, text inside its box, no sideways scroll, and no console error.
- Pictures: `tools\screenshots.py` wrote 26 pictures (13 screens at 1920x1080 and at 390x844) into a pictures folder outside the repo.
- Whole suite after this part: see the next entry.

## 22 Dec 2026: the real Sandbox changed the rules; gate

Seeding the real Sandbox showed rules the fake did not have (see `docs/PROBE-RESULTS.md`). Each was added to the fake as a test first:

- Fake rules, red then green: 8 failed against the old fake, then all passed (future target date, unique identifier, unreadable AWS referral, submit leaves the status alone, stage locked while Pending Submission and while Action Required, review status locked once Approved, solution or description up to Business Validation).
- Seed and fixture changes, red then green: fixtures 2 failed (other solution text, future create date; the third new test already held), seed 6 failed. After the code, whole suite except end to end: `566 passed, 5 skipped`.
- A real run showed `sbw serve` refused every request: the command did not pass its port to the app, so the host check used 8765. A test (`test_serve_binds_the_local_address...`) failed first, then passed after the fix. Then `sbw serve` served the real Sandbox board and `sbw mcp` listed 9 tools over stdio.
- The gate starter stopped on a launcher helper (`EOSOverlayRenderer-Win64-Shipping.exe`) that is not a game. A test failed first, then the helper words were excluded.
- Fixes in the end to end tests: each test makes its own opportunity so no test depends on another.

Gate, run once at the end (`python tools\gate.py`):

```
lint                  pass        0.2s
unit                  pass       17.2s  564 passed
contract on the fake  pass        1.0s  5 passed, 5 skipped (live)
end to end            pass       48.6s  55 passed, 2 skipped
live smoke            pass      112.3s  agent messages used: 2
```

## 22 Dec 2026: phase 4 (live pictures, About, masking)

- **Mask in the kit.** `tests\pckit\test_redact.py`: 11 failed first (grouped forms, the new edges for ids, hashes, uuids and money, `mask_obj`), then passed. One more failed on the way: a fake id made by the first pass was masked again by the second, so the two forms of one number got different fakes (fixed by running the plain pass first).
- **Masking on every path** (`tests\sbw\test_masking.py`, 24 tests): red first 6 failed (AWS error texts, tool errors, the three JSON answers). The page, command and replay paths already masked the contiguous form and now also the grouped forms. Green: 24 passed.
- **A real mistake caught by a test:** a test file I wrote held a real account number copied from a queue event. The "no account numbers in source" test failed on it. It was never committed. It now uses an invented number.
- **Empty late columns and About:** 4 failed first (`test_web_app.py`), then 47 passed.
- Browser tests with the About page added to every size: 58 passed, 2 skipped.

## 22 Dec 2026: phase 5 (tidy, a clean board)

- **Kit helper** `pckit.tidy` (`tests\pckit\test_tidy.py`, 10 tests): 10 failed first against an empty stub, then passed.
- **`sbw tidy`** (`tests\sbw\test_tidy_cmd.py`, 13 tests): written against stubs, then green.
- **Board** (7 new tests in `test_web_app.py`; they were written in the same pass as the code and run once red before it: 18 failed with the tidy tests): seed set by default, one control for everything, column cap, folded Closed Lost, hidden count, review counts that follow what is shown.
- **Seed catch up** (5 tests): 5 failed first, then 23 passed in `test_seed.py`.
- **End to end:** 4 new tests (default board, caps, fold, height at desktop width). First run found two test faults, fixed in the tests: a record made by a test is not in the seed set, and the number of records depends on test order.
- **Real run:** `sbw tidy` listed 33 leftovers, `--yes` closed 33 with 0 failures, a second run said "Nothing to tidy". `sbw seed week-of-pipeline` then brought 5 old records up to date. The real board is one screen high at 1920 wide (1080 px) and 2139 px on a phone.

## 22 Dec 2026: the look (branch look-concept), tests first

Written before any change to the screens. Run on `main`'s screens:

| Command | Red result |
| --- | --- |
| `.venv\Scripts\python -m pytest -q tests/sbw/test_look_static.py tests/sbw/test_web_app.py` | 39 failed, 59 passed |
| `.venv\Scripts\python -m pytest -q tests/e2e/test_e2e_look.py` | 124 failed, 12 passed (the 12 that pass are the contrast checks on the old look and the check that the contrast test can fail) |

Second round (the second look: full height pane, one frosted strip across the page, softer glass), tests first:

| Command | Red result | Green result |
| --- | --- | --- |
| `.venv\Scripts\python -m pytest -q tests/sbw/test_look_static.py -k "glass or glow"` | 2 failed | 46 passed (whole file) |
| `.venv\Scripts\python -m pytest -q tests/e2e/test_e2e_look.py -k "run_from_the_header or frosted_bar or contrast_even or pale_glow"` | 18 failed, 8 passed, 7 skipped | whole `tests/e2e`: 278 passed, 35 skipped |
