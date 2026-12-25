# The film

The film is 2:52 long, with a 15 second cut for phones. It shows Sandbox Window working on the real AWS Sandbox catalog, recorded on 23 Dec 2026 with the deal Alder Health Partners. Nothing in it is a mock up.

## What ran

| Part | What ran | Real data |
| --- | --- | --- |
| The board | The web screens (`sbw serve --showcase`) | 14 records read live from the Sandbox catalog |
| The two AWS guide pages | Loaded live, with the sentences marked | AWS's own words |
| Raw JSON, `sbw list opportunities --json` | The command line | The catalog's records |
| Play the AWS side | One approve that worked, and one change that AWS refused | AWS's own refusal text: an Approved review cannot be changed back |
| `sbw seed week-of-pipeline` | Run again on the real catalog | 0 made, 11 skipped, 1 deal brought up to date, and AWS's own refusals for Committed and Launched |
| `sbw snapshot save` and `restore` | Save is real, restore is a dry run | Every record read live |
| `sbw ask` and `sbw decide` | The Partner Central agent, 2 messages | A write that waits for a named person's yes (Maya), then changes the next steps in AWS |
| `sbw events tail` | The poller | The newest changes, the last one is the deal the agent updated |
| The plugin | `film/mcp_client.py` starts `sbw mcp` over stdio | Nine tools and one live read |
| The contract page and the outside check | `film/show_outside.py` prints `docs/outside-check/results-2026-12-22.json` | 7 checks: 5 matched, 2 refused with AWS's text, 0 wrong |

The film does not show any Committed or Launched card, any revenue entry, or a wipe of the Sandbox. The catalog refuses the first two and cannot delete a record.

## What the film left in the Sandbox

An Approved review cannot be changed back, so playing the approve is one way only. Alder Health Partners ended Approved, in Technical Validation, with the next steps "Send the revised plan to the buyer on Friday." The board then reads 14 records, 13 Approved, 0 Action Required.

## Live calls (counted by name, Sandbox catalog only)

204 in all: ListOpportunities 15, ListSolutions 12, GetOpportunity 92, GetAwsOpportunitySummary 73, UpdateOpportunity 5 (1 approve, 1 refused, 3 in the seed), CreateOpportunity 1 (the seed's AWS referral attempt, which changes nothing), revenue list 2, invitations list 1, benefits list 1, agent messages 2. The plugin client starts its own process and made a few more reads.

Calls and time for the commands the film shows, from the film server's own count: `sbw seed week-of-pipeline` 42 calls in 12.8 s, `sbw snapshot save film` 139 calls in 44.5 s, `sbw snapshot restore film` (dry run) 1 call in 0.4 s, `sbw ask` 1 call in 17.3 s, `sbw decide` 1 call in 9.0 s, `sbw events tail` 5 calls in 0.3 s.

## The files here

`film/mcp_client.py` and `film/show_outside.py` are the two small scripts the film runs on screen. The recorder, the cut and the sound were made with a separate film tool kit and are not part of this product.
