# Test marketplace and fixes: build ledger

Base: main `0d19688` · **One branch (`market/test-run`), one draft PR, one merge, in Part D**

## Now

| Part | What | State |
| --- | --- | --- |
| A | Fixes from the 20-account run (A1-A10) | done |
| B | One video per listing | next |
| C | Preview of a test shop's deal and order page | open |
| D | Full suites, release, test accounts, report | open |

## Process

- One commit per part. Targeted tests per part, the full suites once, in Part D.
- Old phone apps stay installed: API fields are only added.
- Public repo: no secrets, emails or passwords here.
- Asked in chat first: the bucket's CORS rule, the production migration, the merge, the seed run.

## Decisions

- **T-D1 Masking on read as well as on write (A1).** `masked_note` is used in both places, so rows from before this release need no data migration.
- **T-D2 Which briefs wait (A2).** A brief that pays anything besides commission is refused at publish while the shop cannot hire; commission-only briefs go out. This is the rule the web notice already used. Swarms keep their own wallet check. Briefs that are open stay open. The refused brief stays one draft, and the screen opens it.
- **T-D3 The inbox line (A3)** is worded from the message body, which every API version sends. The phone's inbox list shows only the deal title, so it needed no change.
- **T-D4 `deal_full` (A4)** is one count per list, not one per invite.
- **T-D5 Categories (A7).** A shop's old free-text category stays selectable until the shop picks one; a saved name is matched to its category.
- **T-D6 Singular forms (A8)** are written in the text itself: `{n|click|clicks}`, on web and phone.
- **T-D7 Who holds the money (A9).** Also reworded: "ecomsbd pays this out to you" on the creator's home. The line for unprotected hires ("this money is not with ecomsbd") was already right and stays.
- **T-D8 Hires (A10).** The feature list now follows the rule of the hire routes: the global row or the workspace row. `/me` has `hires_open`: true when hires are open here or the workspace already has one. Reading the list then works, also after the switch is turned off; making a new hire does not.

## Log

- Part A: targeted backend, web and Flutter tests pass; web types and lint clean, `flutter analyze` clean.
