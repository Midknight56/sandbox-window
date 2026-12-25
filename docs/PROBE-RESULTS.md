# Probe results

Masked summaries. Full files are in probes/out (not in git).

## P01 identity and partner

- Date: 2026-12-22 04:33 UTC
- Verdict: PASS
- identity read and matches the expected account
- Sandbox partners found: 1
- AWS catalog refused: yes

## P02 selling read

- Date: 2026-12-22 04:33 UTC
- Verdict: FAIL
- error AccessDeniedException: This action requires an active AWS Partner benefit. Register as an AWS Partner if you haven't already, or contact AWS Partner Central Support.

## P03 agent hello

- Date: 2026-12-22 04:33 UTC
- Verdict: FAIL
- serverInfo: {'name': 'PartnerCentralAgentMCPServer', 'version': '1.0.0'}
- Mcp-Session-Id header seen: False
- status: None
- session id present: False
- Decision: P3 must pass before any other agent work.

## P02 selling read

- Date: 2026-12-22 04:34 UTC
- Verdict: PASS
- HTTP 200
- opportunities listed: 0

## P03 agent hello

- Date: 2026-12-22 04:34 UTC
- Verdict: PASS
- serverInfo: {'name': 'PartnerCentralAgentMCPServer', 'version': '1.0.0'}
- Mcp-Session-Id header seen: False
- status: complete
- session id present: True

## Finding from P1, P2 and P3 (22 Dec 2026)

- Right after `create_partner` made the Sandbox partner, a read of the selling API (`list_opportunities`) failed with `AccessDeniedException`, reason `INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE`: "This action requires an active AWS Partner benefit."
- The same call 52 seconds later answered HTTP 200 with 0 opportunities.
- So that reason is a short delay after a new partner is made, not a lasting block. The kit retries it for a short time after a partner is created.
- The Partner Central MCP server's answer is JSON text inside one text block (`role`, `status`, `content`, `sessionId`). The first P3 run failed only because the probe did not unwrap it. The fixed probe passes: status `complete`, session id present, no `Mcp-Session-Id` header.

## P04 opportunity life by API

- Date: 2026-12-22 04:34 UTC
- Verdict: UNKNOWN
- created O16579366
- associate: ValidationException
- co-sell submit: ok
- approval copy: ok
- Launched was not accepted. Refusals saved. The first unresolved field needs a human choice.
- Decision: a tool that launches deals would be built from launched-requirements.json.

## P04 opportunity life by API

- Date: 2026-12-22 04:36 UTC
- Verdict: UNKNOWN
- created O16579370
- associate: ValidationException
- co-sell submit: ok
- approval copy: ok
- Launched was not accepted. Refusals saved. The first unresolved field needs a human choice.
- Decision: a tool that launches deals would be built from launched-requirements.json.

## P04 opportunity life by API

- Date: 2026-12-22 04:36 UTC
- Verdict: UNKNOWN
- created O16579373
- associate: ValidationException
- co-sell submit: ok
- approval copy: ok
- Launched was not accepted. Refusals saved. The first unresolved field needs a human choice.
- Decision: a tool that launches deals would be built from launched-requirements.json.

## P04 opportunity life by API

- Date: 2026-12-22 04:37 UTC
- Verdict: UNKNOWN
- created O16579374
- associate: ValidationException
- co-sell submit: ok
- approval copy: ok
- Launched was not accepted. Refusals saved. The first unresolved field needs a human choice.
- Decision: a tool that launches deals would be built from launched-requirements.json.

## P05 agent write and approval

- Date: 2026-12-22 04:40 UTC
- Verdict: PASS
- approve: status requires_approval, approval blocks 1
- after approve: NextSteps = 'Probe step.'
- reject: status requires_approval, approval blocks 1
- after reject: NextSteps = 'Probe step.'
- override: status requires_approval, approval blocks 1
- after override: NextSteps = 'Probe step.'
- agent messages sent: 6
- Decision: Record the key style of the approval block in the kit's reply parser.

## P05 agent write and approval

- Date: 2026-12-22 04:45 UTC
- Verdict: PASS
- approve: status requires_approval, approval blocks 1
- after approve: NextSteps = 'Call the buyer on Friday.'
- reject: status requires_approval, approval blocks 1
- after reject: NextSteps = 'Call the buyer on Friday.'
- override: status requires_approval, approval blocks 1
- after override: NextSteps = 'Call the buyer on Friday.'
- agent messages sent: 6
- Decision: Record the key style of the approval block in the kit's reply parser.

## P06 document

- Date: 2026-12-22 04:45 UTC
- Verdict: PASS
- upload: ok
- version id returned: True
- agent status: complete
- answer mentions the note: True

## P07 AWS opportunity summary

- Date: 2026-12-22 04:45 UTC
- Verdict: PASS
- Insights.OpportunityQuality.Score present: False
- CosellMotion present: True
- Decision: A screen may show a score only if the score is present.

## P09 revenue entry

- Date: 2026-12-22 04:45 UTC
- Verdict: FAIL
- attribution made: ra-7ja264zgepwuy revision 1
- 2026-12 task: FAILED
- 2027-01 task: FAILED
- entries found for months: []

## P10 revenue rules

- Date: 2026-12-22 04:46 UTC
- Verdict: PASS
- case d: task FAILED; errors [('RESOURCE_NOT_FOUND', "We couldn't find the following offers or opportunities, or you don't have access to them. Verify the IDs and your permissions.")]
- case e: refused at start: ValidationException: 1 validation error detected: Value '12.345' at 'revenueShareAllocations.1.member.revenueSharePercent' failed to satisfy constraint: Member must satisfy regular expression pattern: \d{1,3}(\.\d{1,2})?
- Decision: The fake follows these verdicts, not the guide's guesses.

## P11 referral copy

- Date: 2026-12-22 04:46 UTC
- Verdict: FAIL
- create with AWS Referral: ValidationException: REQUIRED_FIELD_MISSING customer.account.address.postalCode:customer.account.address.postalCode is required
- pending invitations received: 0
- Decision: A referral inbox cannot be built from the Sandbox copy.

## P12 benefits read

- Date: 2026-12-22 04:46 UTC
- Verdict: PASS
- list_benefits: ok, 10 rows
- list_benefit_applications: ok, 0 rows
- Decision: Board data only.

## P11 referral copy

- Date: 2026-12-22 04:46 UTC
- Verdict: FAIL
- create with AWS Referral: ok
- pending invitations received: 0
- Decision: A referral inbox cannot be built from the Sandbox copy.

## P13 agent on revenue

- Date: 2026-12-22 04:47 UTC
- Verdict: UNKNOWN
- ask 1: status complete, 1329 characters
- ask 2: status complete, 350 characters
- Decision: Read both answers in the out file, then word the steps.

## P14 agent scope

- Date: 2026-12-22 04:47 UTC
- Verdict: PASS
- http status: 200
- status: complete
- no error member
- answer length: 1135 characters
- possible leak of opportunity ids: False
- Decision: Record the exact form of the refusal.

## Findings from P4 to P14 (22 Dec 2026, read from the saved answers)

- **Updates replace the record.** `update_opportunity` with only `LifeCycle.Stage` was refused with many "not editable if status is Approved" errors. Send a full copy of the record (server fields dropped) with the change.
- **An Approved review cannot be changed back (found on camera, 22 Dec 2026, about 7:35 PM).** Playing "ask for changes" on an Approved record was refused: `ValidationException: ACTION_NOT_PERMITTED lifeCycle.reviewStatus: You cannot perform UpdateSandbox action. lifeCycle.reviewStatus is not editable if status is Approved` (the same for `reviewComments`). So a play write that approves is one way only: do not approve a record you want to use again. `sbw play action-required` works only before the approve.
- **Fields that lock after approval:** company name, website, country, project title, state or region, sales activities. Set them when the opportunity is created.
- **Required for Launched, found by the refusals:** `Project.CustomerUseCase` (a value from the service list), `Project.SalesActivities`, `Customer.Account.Address.StateOrRegion`, and a valid solution. "Other" is not accepted for a solution at Launched or Committed.
- **The documented test solution `S-1234567` is refused** ("added to the opportunity is not Valid") in this account, and `list_solutions` for the Sandbox is empty. So no Sandbox opportunity can reach Launched yet.
- **Revenue entries need a Launched opportunity.** P9 tasks for 2026-12 and 2027-01 ended `FAILED`, error `INVALID_VALUE`: "The opportunity must be in the Launched stage."
- **P10 case d:** an unknown opportunity ends the task `FAILED` with `RESOURCE_NOT_FOUND`.
- **P10 case e:** a percent of `12.345` is refused by the client before it is sent (`ValidationException`, pattern `\d{1,3}(\.\d{1,2})?`).
- **Agent approval:** a write ends the turn with status `requires_approval`. The request block is `{"type":"tool_approval_request","content":{"text":"<JSON string>"}}`. The JSON holds `tool_use_id`, `tool_name` (`update_opportunity_enhanced`), `input.payload` and `tool_description`. `approve` writes the change (checked with `get_opportunity`). `reject` cancels and the agent asks what to say instead. `override` makes the agent plan again and ask for a new approval.
- **Each decision is a new answer with the same session id.** An answer that carried a wrong tool use id got JSON-RPC error `-32602`: "Tool use ID 'null' does not match pending tool request".
- **P6:** upload to the AWS bucket returns a version id, and the agent read the note.
- **P7:** `CosellMotion` is present. `Insights.OpportunityQuality.Score` is NOT present. No screen may show a score from this call.
- **P11:** an AWS Referral copy needs a postal code. Creation works, but 0 pending invitations arrived for the receiver.
- **P12:** `list_benefits` returned 10 rows and `list_benefit_applications` 0.
- **P13:** the agent says the account is not ready for AWS Revenue Measurement (no Marketplace listing, no subsidiary connection). It lists launched opportunities only when they exist, and gives the customer account id only from a full lookup of one opportunity.
- **P14:** with catalog `AWS` the agent returned no data. It reported an IAM denial for `partnercentral:GetPartnerReportingData`. No opportunity ids came back.

## P08 events

- Date: 2026-12-22 05:19 UTC
- Verdict: PASS
- events received in 60 s: 1

## P8 events, run 22 Dec 2026 (after the first attempt used a partial update, which the Sandbox refuses)

- One queue and one rule, both named `pc-sandbox-events`, were made in `us-east-1`. The rule uses the pattern for the Sandbox catalog. An update of an opportunity sent one event to the queue within the 60 seconds.
- The event is an EventBridge envelope: `detail-type` `Opportunity Updated`, `source` `aws.partnercentral-selling`, `time`, and `detail` with `catalog` `Sandbox` and `opportunity.identifier`. The queue reader reads this shape.
- The queue and the rule are kept. `probes\p08_events.py --teardown` removes both.

## Rules found by seeding the real Sandbox (22 Dec 2026)

- **Target close date** must be in the future when an opportunity is made. A past date is refused: "Target Close Date should be a future date".
- **The identifier must be unique** ("Partner CRM Unique Identifier"). A second create with the same identifier is refused.
- **An AWS referral** (origin `AWS Referral`) is made and returns an id, but it is never listed, `get_opportunity` answers `ResourceNotFoundException`, and nothing can be linked to it. Its identifier stays reserved.
- **The stage cannot change while the review status is Pending Submission.** The submit task does not change the status, so the AWS review (Approved) is what unlocks the stage.
- **Order that works:** make at Prospect, send to AWS, set the review to Approved, then move the stage.
- **The stage cannot change while the status is Action Required.** The review status cannot be changed once Approved. So an opportunity that AWS asked to change stays at its stage.
- **Qualified, Technical Validation and Business Validation** work with no listed solution when the project has an `OtherSolutionDescription`. Without it the move is refused: "Associate atleast one solution OR include the OtherSolutionDescription". **Committed and Launched** need a valid solution.

## Tidy on the real Sandbox (22 Dec 2026)

- `sbw tidy` listed 33 leftover test records, `sbw tidy --yes` closed all 33 (review set to Approved, then stage Closed Lost with a reason) with 0 failures, and a second run said "Nothing to tidy".
- Records in Pending Submission, Action Required and Approved all worked this way. The Sandbox has no call that deletes an opportunity, so a closed record keeps its identifier.
- The command is tested on the in memory Sandbox in `tests/sbw/test_tidy_cmd.py` and `tests/pckit/test_tidy.py`.
