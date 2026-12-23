# Sandbox Window: decisions

Each entry: the date, the decision, the reason.

## 22 Dec 2026

1. **PyPI check.** Every pinned version exists on PyPI (checked 22 Dec 2026): boto3 and botocore 1.45.5, httpx 0.29.0, fastapi 0.168.3, uvicorn 0.58.0, Jinja2 3.1.6, python-multipart 0.0.37, pydantic 2.14.4, openpyxl 3.1.5, mcp 2.4.0, pytest 9.2.0, playwright 1.66.1. PyYAML newest is 6.0.5 and it is pinned. Newer patch releases of boto3, botocore and fastapi exist (1.45.6, 1.45.6, 0.168.4). The pins stay on the versions the service definitions were read from.
2. **Probe folder is not a package.** Probe scripts run alone, so they import each other by plain module name (`import _common`). Tests add the `probes` folder to the import path.
3. **Out files are masked.** `save()` masks every 12 digit run and removes credential fields before it writes. A saved file never holds a full account number or a key. The cost: ids that are exactly 12 digits show as `1234••••5678`.
4. **No account number in code.** The expected account for P1 comes from the env var `PCKIT_EXPECT_ACCOUNT` (optional). The customer account for P9 and P10 comes from `PCKIT_PROBE_CUSTOMER_ACCOUNT`. The default is `123456789012`, the example number from the AWS documentation. A test fails if any other 12 digit run appears in the code.
5. **Alliance lead contact.** P1 needs a contact to create a Sandbox partner. The probe reads it from a JSON file named in `PCKIT_ALLIANCE_LEAD_FILE`. The file stays outside git. With no file the probe stops with a clear message.
6. **Results note.** Each probe appends a masked summary to `docs/PROBE-RESULTS.md` as well as writing its out file.
7. **Facts between probes.** A probe saves values later probes need (opportunity id, attribution id, allocation ids) in the `facts` part of its out file. `load_fact()` reads the newest one.
8. **Revenue task polling.** The botocore definition shows `GetRevenueAttributionAllocationsTask` takes only the catalog and the attribution id, with no task id. P9 and P10 poll with those two fields until the status is `COMPLETE` or `FAILED`.
9. **P4 launch discovery.** The probe asks for `Launched` alone, then adds each field the refusal names (taken from the `ErrorList`), copying the value from the stored record. It stops after 15 rounds, or when a named field has no value in the record. A field that needs a human choice is listed, not guessed.
10. **P8 is off by default.** It makes a queue and a rule, so it needs `PCKIT_P8_YES=yes`. `--teardown` removes both.
11. **P10 case c.** The old revision is revision `1`. If the attribution is still on revision 1 the case is not a real test. The probe runs after P9 made two tasks, so the revision has moved.
12. **Retries.** `Config(retries={"max_attempts": 5})` means five retries after the first try (botocore counts it that way). The setting is kept as the design says.
13. **Days left.** `clock.days_left` counts a part day as a whole day and returns 0 once the month is locked.
14. **Example addresses.** `redact.scrub` leaves addresses that already end in `@example.com` as they are. Every other address becomes `user<n>@example.com`.
15. **Session fakes.** `redact.IdMap` gives each real account a fake 12 digit id from 100000000001 up, and keeps the map in a JSON file so a replay stays stable.

## 22 Dec 2026, after the first live runs

16. **New partner delay.** `INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE` right after `create_partner` is temporary (gone within a minute). The kit treats it as retryable for a short time after a partner is created. Other uses of that reason are not retried.
17. **Agent reply shape (probe P3 wins over the guide).** The reply is one text block holding JSON: `role`, `status`, `content` (blocks such as `serverToolUse`, `serverToolResult`, `ASSISTANT_RESPONSE`), `sessionId`. The probe helpers unwrap it, and still accept the guide's flat shape.

## 22 Dec 2026, after P4 to P14

18. **Updates send a full copy.** `selling.update_opportunity` merges the changes into the whole record (server fields dropped), because a partial body is refused. This matches plan 5.8.
19. **Approval request shape (probe P5 wins over the guide).** The request is a JSON string in `content.text` with snake_case keys, and the parameters sit in `input.payload`. The parser accepts this shape and the two the guide and a public rival describe.
20. **Revenue entries need a Launched opportunity**, which needs a valid Sandbox solution. Until one exists, the revenue and launch paths are tested on the fake only.
21. **Percent check.** The client refuses a percent with three decimals before sending. The kit checks the same pattern first, so the error is clear.
22. **No score on screen.** P7 shows no `OpportunityQuality.Score`, so no screen shows one.

## 22 Dec 2026, kit build

23. **Cassette wraps the client in a proxy**, not botocore event hooks. The hooks see the serialized body, not the Python arguments, and replay needs the arguments. Calls on the proxy are recorded or replayed by operation name. Datetimes are saved as text, so a replay gives text where the live call gave a datetime.
24. **The agent does not always ask for approval on the first message** (seen in the live contract run). The contract check sends one follow up in the same session.
25. **New partner delay.** `aws.invoke` retries `INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE` every 5 seconds, only if `aws.mark_partner_created` noted a new partner in the last 120 seconds. The marker is a small file in the data folder. Every selling, revenue, benefits and account call goes through `aws.invoke`.
26. **Fake rules that are not verified.** A task started with an old revision gives `ConflictException` (probe P10 case c has not run). The 100 percent cap counts ACTIVE shares for one attribution and month, as the plan words it. The December and January allocations of probe P9 could not be made, so no real allocation record has been read.
27. **Fake rules that come from probes.** Updates replace the record and fields lock after approval (P4). Launched needs a valid solution, use case, sales activities and state (P4). Revenue entries need a Launched opportunity (P9). Unknown opportunity gives `RESOURCE_NOT_FOUND` (P10 d). A percent with three decimals is refused before it is sent (P10 e). A task with any error fails and applies nothing (P9).
28. **Edit helper names.** `selling.update_opportunity` builds the body from the stored record with `to_update_body`, merges the changes, and on a conflict reads again. It sends again once, and only if none of the changed fields moved on the server.
29. **Reads and writes share one guard call.** Every function checks the catalog first, before it builds a client. A test runs each write against the `AWS` catalog and expects `LiveCatalogRefused`.

## 22 Dec 2026, Sandbox Window

30. **The plugin is written from the installed `mcp` 2.4.0 package.** Read: its README (the "server in 15 lines" example) and `mcp/server/mcpserver/server.py`. Facts used: `from mcp.server import MCPServer`; a tool is a plain function registered with `@server.tool()`, and the type hints make the schema; a `str` result becomes a text block (so every tool returns JSON text, with `structured_output=False`); `server.run("stdio")` starts it; `await server.list_tools()` and `await server.call_tool(name, arguments)` let a test call it with no process. A plain `ValueError` in a tool reaches the caller only as "Error executing tool", so errors are raised as `ToolError` with the plain text.
31. **Late stages start at Prospect.** The seed makes every opportunity at Prospect (or at its stage if the stage is Qualified, Technical Validation or Business Validation), then moves it up. The Sandbox may refuse Committed and Launched (no valid solution, probe P4), so those are separate steps whose refusal is reported in the service's own words.
32. **A refused step does not stop the others.** Link the solution, send to AWS, play the review and move the stage are each tried. The refusal is saved in the report as a note and shown on screen and in the command output.
33. **The attribution is seeded once.** If an attribution with the same name exists, the seed leaves it and its shares alone. Shares are started only for a new attribution.
34. **`sbw events tail` uses the poller.** The queue reader is used only with `--queue`, so nothing touches the event queue until the operator says yes.
35. **Snapshot restore** rebuilds only opportunities whose identifier starts with `sbw:` and that are missing. It does not restore attributions, shares, invitations or benefit applications. They are saved for reading.
36. **Date of a restored record.** A restored opportunity gets new dates from the service. Only the saved values (target close date, next steps) are sent.
37. **Events work (probe P8).** An event arrives in the queue after an update, in the shape the queue reader expects. The queue and rule `pc-sandbox-events` stay, so the queue reader may run live. `sbw events tail` still uses the poller unless `--queue` is given.
38. **The seed follows the Sandbox's own order** (found on the real Sandbox): make at Prospect with a future target date and an `OtherSolutionDescription`, link the solution, send to AWS, play the review, then move the stage. A step that is refused is reported in the service's words and the next one still runs.
39. **AWS referrals** are made and then left alone: the Sandbox never lists them or reads them back. A repeat seed skips them because their identifier is reserved ("unique value" refusal is read as "already there").
40. **The fake follows these rules** (each carries a source comment): future target date, unique identifier, unreadable referral, stage locked while Pending Submission or Action Required, review status locked once Approved, solution or description needed up to Business Validation, valid solution from Committed. The submit task leaves the status alone.
41. **Identical refusals are grouped** in the seed report with a count, so twelve opportunities do not print twelve identical lines.
42. **`play referral` returns `readable: false`**, since the Sandbox will not return the record.
43. **The mask lives in the kit** (`pckit.redact`) so every tool gets it. It catches 12 digits in a row and 4-4-4 groups joined by dashes or by spaces, keeps the first 4 and the last 4 digits, and leaves dates, opportunity ids (`O123...`), other ids with letters, hashes, uuids and money amounts alone. A run next to a letter, `$`, `.`, or `-` is not an account number; a group followed by another group (a 16 digit card style number) is left alone.
44. **Every text is masked on the way out**: templates, JSON answers (`mask_obj`), command output, tool answers and tool errors, and `error_text` itself (so AWS error words are masked at the source). Raw text stays only in the local data folder (database and recordings). The picture tools stop if a page shows a number in any form.
45. **Integrations.** Only the `integrations/mcp-client` example was run in a coding tool (connected, nine tools, one real `sandbox_status` answer). A second example for another coding tool was only imported, never used through a model, so it was removed.
46. **Empty Committed and Launched columns** say "Empty for now. AWS asks for a valid solution first." only while the Sandbox lists no solution and the column is empty.
47. **About page** (`/about`, in the navigation): what the tool is, that it works with the Sandbox catalog only, and which numbers it hides.

## 22 Dec 2026, phase 5: tidying the real Sandbox

48. **What a partner may do with an unwanted opportunity (read in the service definition, the saved guide and tried live).**
    - The service definition (botocore 1.45.5, `partnercentral-selling`) has no operation that deletes an opportunity. Its operations with "Delete" in the name are `DeleteCustomerAccount` and `DeleteResourceSnapshotJob` only. The release notes list "Ability to delete opportunities that are pending submission" among things not available in the API.
    - The guide's way to end an opportunity is the stage `Closed Lost`, which needs a `ClosedLostReason` (a fixed list in the service definition, for example `Price`, `No Opportunity`, `Other`).
    - Live (22 Dec 2026): the stage cannot change while the review status is Pending Submission or Action Required. After the review status is Approved, a move to Closed Lost with a reason is accepted. So the only route is: set the review to Approved, then move to Closed Lost with a reason. 33 leftovers were closed this way with no failure (Pending Submission, Action Required and Approved all worked).
    - A closed record keeps its identifier, so its identifier cannot be used for a new record. An AWS referral cannot be reached at all.
49. **`sbw tidy`** lists the records that are not in the seed set (every shipped fixture's identifiers) and not already Closed Lost. Dry run by default. `--yes` closes them: one write a second, masked output, Sandbox only. `--keep-snapshot NAME` also keeps the records of a named snapshot. Snapshots protect nothing unless they are named, because a snapshot taken while the Sandbox was messy would otherwise protect the mess.
50. **The route is one kit helper** (`pckit.tidy.close_opportunity`, `close_many`, `leftovers`) with a `wait` hook before each write, so the other two tools can close their own live test records.
51. **The board shows the seed set by default**, with one control ("Show everything") and a count of hidden records. A stage column shows 6 cards, then a "Show n more" button. Closed Lost is a folded section. The review counts follow what is shown.
52. **A repeat seed brings an old record up to date.** Records left at Prospect or unapproved by an earlier seed (the order was wrong before 22 Dec) get the open steps: approve, then move to the stage (adding the other solution text when it is missing). It never undoes anything and never touches a record that AWS asked to change. A step the Sandbox refuses is a note, not an update.

## 22 Dec 2026, phase 6: diagrams

53. **Two diagrams as Mermaid source** in `docs/diagrams/architecture.mmd` (what talks to what) and `docs/diagrams/flow.mmd` (one working day, with the three approval points marked and the agent write shown as happening only after a person says yes). Pictures in `docs/pictures/` (png files there are allowed in git).
    - Tool: `@mermaid-js/mermaid-cli` 12.2.0 (npm, run with `npx -y`), source https://www.npmjs.com/package/@mermaid-js/mermaid-cli. It drew the pictures with the Chromium that Playwright already holds on this PC (a small puppeteer config file outside the repo), so nothing was downloaded for it.
    - Command used: `npx -y @mermaid-js/mermaid-cli -p <puppeteer config> -i docs/diagrams/<name>.mmd -o docs/pictures/<name>.png --size 1920 -b white -q`. In version 12.2.0 the option `-w` does not exist (it answers "unknown option"); `--size 1920` sets the largest side to 1920.
    - Sizes: `architecture.png` 1920 x 699 px, 90,777 bytes; `flow.png` 1147 x 1920 px, 171,383 bytes (a day reads top to bottom).
    - I looked at both pictures: no cut text, no crossing mess. The architecture is drawn left to right with no arrow going backwards; the event queue is reached by the signed clients like the other APIs.

## 22 Dec 2026: the look

54. **One theme.** Every colour, radius, shadow and font is a named value in the `:root` block at the top of `static/app.css`. No template writes a colour or a style. Two tests fail if one does (`test_theme_*`, `test_no_colour_or_style_written_in_a_template`).
55. **Font: Nunito, files in the repo.** Name Nunito (variable weight 200 to 1000), licence SIL Open Font License 1.1 (read in `static/fonts/LICENSE-Nunito.txt`), source the npm package `@fontsource-variable/nunito` 5.3.1 (https://fontsource.org/fonts/nunito, from https://github.com/googlefonts/nunito). Two files, latin and latin extended, 75 KB together, loaded from `/static/fonts`. A browser test blocks every outside request and loads every page: nothing outside is asked for and the font loads. The mono face stays the system one (no font file).
56. **The showcase switch.** `sbw serve --showcase`, or the environment variable `SBW_SHOWCASE=1`, leaves the label "(fictional)" off the customer names on every screen. The stored records and the JSON answers are not changed. The About page says in plain words that the customer names are invented (always, switch on or off). The picture tool takes `--showcase`. Recorded sessions in the pictures are named `morning-run`, not `demo`.
57. **Coral is only for Action Required.** The signal colour `--signal` is used for the Action Required count, tag and chip and the third number of the strip, and nowhere else. An error notice uses a dark bar, a warm up notice a grey bar. A browser test finds every element that uses the colour and fails on any that is not about Action Required.
58. **What the look added that is not in the data:** an initials circle on a card (first letters of the first two words of the company name, with the label left out), a lamp beside each review count, the strip of three numbers on the board (records shown with how many are hidden, Approved, Action Required, all read from the board's own data; left out when the board could not be read), and the small subtitles "Partner environment pipeline" and "Partner review status" on the board only. The cloud mark beside AWS and the layers mark in the header are drawings, not controls.
59. **Closed Lost** moved out of the stage grid to a folded line under it, so Committed and Launched can sit in the same row as the other stages. Same text, same test ids.
60. **Pictures in the repo, in the new look.** The two diagrams are drawn again in the look's colours (the same `mmd` sources with a theme block; sizes `architecture.png` 1920 x 743, `flow.png` 1292 x 1920; same command as entry 53 plus a style file that sets the font to Nunito with Segoe UI and Arial behind it, and `actorMargin` 110). `docs/pictures/board.png` (1440 wide) and `board-phone.png` (390 wide) are the board read from the real Sandbox on 22 Dec 2026 (2 reads, nothing written) with the showcase switch on, taken by `tools/look_pictures_live.py`. Committed and Launched are empty in them, as the Sandbox is. Every picture the README links is in `git ls-files`.

## 22 Dec 2026: the film

61. **The film is a real recording, run live.** The screens are the real app on the real Sandbox catalog. The terminal page types a command and the film server runs that exact command and prints what it returned (a film server with a fixed list of commands, kept outside this repo). Every call to the Sandbox is counted by name (204 in all, see `docs/FILM.md`). The label "(fictional)" is left off on screen the way the showcase switch does it. Captions come first, the score is made by code, the voice is made on the same computer.
62. **An Approved review cannot be changed back.** Found on camera: "ask for changes" on an Approved record was refused by AWS ("reviewStatus is not editable if status is Approved"). A play write that approves is one way only. The film shows the refusal (cue 12). The Sandbox was left as it ended (Kestrel Logistics Approved and, after the seed, in Qualified). The repo board pictures were taken again to match (Approved 12, Action Required 1).

