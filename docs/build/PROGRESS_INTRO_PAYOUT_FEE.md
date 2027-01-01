# Creator intro video and withdrawal fee: build ledger

Brief: `docs/build/CREATOR_INTRO_PAYOUT_FEE_PROMPT.md` (a local file on the operator's machine, committed after W5, see W-D4; Parts 1 and 2 are final) · Base: main `250cfe5` · **One branch (`creator/intro-payout-fee`), one draft PR ("Creator intro video and withdrawal fee"), one merge, in W5**

## Now

**Released 2026-12-29 (W5, steps 1 to 4): main `0a313d4`, database `a84001`. The switch `creator_intro_enabled` is off and `payout_fee_bps` is 0. Next: step 5, the switch for one test creator and a real phone video. It waits for the operator's yes in chat.** All phases run on without a stop between them (operator, 2026-12-29); W5 still asks for a yes before production.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| W0 | Map (no code) | done | "intro+fee: W0 map" |
| W1 | Intro video, backend | done | "intro+fee: W1 intro video backend" |
| W2 | Intro video, web and phone | done | "intro+fee: W2 intro video on web and phone" |
| W3 | Withdrawal fee, backend | done | "intro+fee: W3 withdrawal fee backend" |
| W4 | Withdrawal fee, screens and words | done | "intro+fee: W4 withdrawal fee on the screens" |
| W5 | Full suites, walk, release (the only merge) | released; the switch waits for a yes | PR #219, main `0a313d4` |

**Migrations:** the head on main is `a82001` (`20261231_0100_a82001_market_today.py`). No open PR adds one (checked #207, #211, #213, #217, #218). W1 chains from `a82001`, W3 from W1's. Look again in W5.

## Process (from the brief's WORKING RULES)

- Each phase: one commit + push, no merge, no deploy, no production migration until W5. CI runs on push; read it only in W5.
- Targeted tests per phase. Each full suite once, in W5. Long output through `tail -n 30`.
- Installed phone apps stay in use: only add fields. Migrations only add.
- Public repo: no secrets, real phone numbers, shop or creator names, or counts. Production is read-only until the operator's yes in W5.

## Findings, checked on main `250cfe5`

Paths are under `backend/app/` unless they start with `apps/`.

| # | Result | Where |
| --- | --- | --- |
| F1 | Confirmed | `market/video.py` (`check_size` :78, `_read_index` :131, `mp4_seconds` :154, `market_video_cleanup` :205); `market/listings.py` `start_video` :986, `confirm_video` :1010, `remove_video` :1041; `apps/web/lib/video.ts` `sendVideo` :61, used only by `components/listings/ListingWizard.tsx` :245. The cleanup takes the whole prefix `market-uploads/`, so `market-uploads/{tenant}/intro/` is covered |
| F2 | Confirmed | `creators/models.py` :43 `CreatorProfile` (photo :58, bio :56); `creator_profiles/models.py` :26 `PortfolioItem` holds links |
| F3 | Confirmed | `api/v1/market_public.py` `creator_answer` :414, `channel` :452; `creator_profiles/public.py` `hires_on` :217 |
| F4 | Confirmed for videos (`market/listings.py` :1034). The half about photos differs from the code in part; told to the operator in chat. It changes nothing in V5 | |
| F5 | Confirmed | `market_ledger/escrow.py` `request_payout` :391; `payment_rails/registry.py` (`none` is the default); `core/config.py` :750, :812 (`DIRECT`, `none`); `docs/launch/LAUNCH_STATUS.md` :18 |
| F6 | Confirmed | `pricing/schema.py` :134; `hires/settlement.py` :394, :460 |
| F7 | Confirmed, and one more case | `escrow.py` `request_payout`: minimum (:409) and balance are checked before `_operation` (:336) looks for the key. A repeat **with** an amount can also answer `MARKET_INSUFFICIENT_BALANCE`. The new order fixes both |
| F8 | Confirmed | `pricing/schema.py` :29 (`extra="forbid"`); `pricing/service.py` `_book` :72 validates every published version, :88 |
| F9 | Confirmed | `pricing/service.py` `create_draft` :207 copies `in_force()`; `_publish` :297 answers `scheduled_exists` (:320); `docs/build/PROGRESS_PLANS.md` :7 |
| F10 | Confirmed, and two more pairs of texts | the list under "Words" |

No finding contradicts a decision of Part 2.

## Callers

**`request_payout`** (`escrow.py` :391): only `api/v1/market_money.py` :331 (`POST /market/payout-requests`). Its only client is the web, `components/market/MoneyViews.tsx` :417, which sends no amount and a new key for every click. The phone never calls it.

**`payout_paid_lines`** (`market_ledger/book.py` :224): `escrow.py` `_finish` :526; `tests/test_market_money.py` :280 (the random-order test). `payout_request_lines` :217 and `payout_failed_lines` :231 have the same two callers.

**`MarketRailOperation.amount_paisa`:**

| Reader | W3 |
| --- | --- |
| `escrow.py` `request_payout` → `rail.payout` :429 | the net |
| `escrow.py` `recon` :742, :752 | `amount_paisa - fee_paisa` |
| `market/notify.py` :503 (`PAYOUT_PAID`, `PAYOUT_FAILED`; deposits use the same line) | the net for `PAYOUT_PAID` only |
| `api/v1/market_money.py` `_operation_view` :221 | stays A; add `fee_bps`, `fee_paisa`, `net_paisa` |
| `escrow.py` `_finish` :526, :528 and the refund and deposit lines | A, and the fee to `payout_paid_lines` |
| `escrow.py` `_operation` :347 (the key check), `_mark_paid_out` :564 | stays A |
| `tests/test_market_money.py` :759 (own operations against the rail's statement) | stays green at fee 0 |

`LedgerService.check_invariants` compares no operation with the ledger, and no report reads `PLATFORM_FEES`, so M5's four places are all.

**`PriceBody` / `creator_fee_bps`:** raw JSON is read only in `pricing/jobs.py` :68-:120 (`kinds`, `old[fee]`, `new[fee]`). Through the model: `pricing/service.py` (`parse_body` :138 refuses it in DIRECT, `_book`, `compare`, `create_draft`, `_publish`, `announce`), `pricing/schema.py` `_COSTS` :226, `site/config.py` :135 and :159, `fees/rates.py` :55, `api/v1/pricing.py` :130, `entitlements/catalog.py`, `pricing/impact.py`, `pricing/plan_preview.py`, `promotions/stats.py`, `capacity/bench.py`. Hires keep their own copy (`hires.creator_fee_bps`). Web: `lib/admin-promos.ts` :505, :540, `app/admin/pricing/page.tsx` :110, `lib/site-config.ts` :245, `components/site/FeeTable.tsx` :38-:60, `FeesPage.tsx` :267, `RolePages.tsx` :121, `live.tsx` :89. Phone: nobody.

## Traps found, for the later phases

- **W1** `realtime/topics.py`: a table is in `TABLE_TOPICS` or in `SILENT_TABLES`, never both (`tests/test_market_deals.py` :344). `market_today_reports` is silent, so `creator_intro_reports` is too.
- **W1** `privacy/market.py`: `sync_creator` runs before the Today cards are deleted. The handle is already empty there, so the public row goes. Delete the intro's file, reports and row next to the Today cards, and the reports this workspace made about others.
- **W1** `MARKET_PUBLIC_PROFILE_CHANGED` is written in five places (`api/v1/market.py` :739, `creator_profiles/service.py` :98, `creator_profiles/jobs.py`, `market/listings.py` :335, `admin/repair.py`). Only the intro's own event carries `drop`.
- **W3** `site/config.py` `_pricing` reads `body = version.body.dump()`. `dump()` will leave the key out at 0, so read `version.body.payout_fee_bps`, never `body["payout_fee_bps"]`.
- **W3** `pricing/jobs.py` gives a creator the notice with old and new **creator** fee. With only the withdrawal fee changed both are equal, and the notice would say "Free limits or pack prices changed": the own sentence has to come first.
- **W4** `lib/admin-promos.ts` `priceBody` :648: the loop for optional numbers (`fallback`) takes every path as `group.key`. For a top-level path `Object.keys(250).length` is 0, so it **deletes the number the admin typed**, and a 2.5 % draft would go out without its fee and without an error. Handle a path without a dot there, with a test: typed 2.5 is sent as 250, untouched 0 is left out.
- **W4** `lib/site-config.ts` `parsePricing` :245: a missing key in `numbers(...)` makes the whole pricing null. Read `payout_fee_bps` on its own, missing = 0.
- **W4** `apps/web/tests/terms.test.mjs` :31 wants the words "Creators pay us no fee". The new Terms sentence keeps them.

## Words (W4.3)

Texts that are no longer true once `payout_fee_bps` is above 0, EN / BN line:

| File | Key | Lines | In the brief |
| --- | --- | --- | --- |
| `apps/web/lib/fees.ts` | `creatorsFree` (shown by `components/fees/FeeBreakdown.tsx` :58) | 178 / 258 | yes |
| | `feeLine` (`workstation/page.tsx` :71) | 209 / 289 | yes |
| | `creatorPage` (`workstation/page.tsx` :54) | 246 / 326 | yes |
| `apps/web/lib/site-copy.ts` | `fees.creatorNote` | 859 / 251 | yes |
| | `fees.oneLine` (shows the hire fee as "creators {creator}") | 869 / 261 | yes |
| | fees page description | 1006 / 398 | yes |
| | `models.commission.who` | 1069 / 461 | yes |
| | `models.hire.who`, `hire.example` | 1075, 1077 / 467, 469 | yes |
| | `models.billing.escrow`: "the creator gets the whole price" | 1083 / 475 | **no, added** |
| | home FAQ `pay.escrow`: "the whole commission goes to the creator" | 885 / 277 | **no, added** |
| | fees page FAQ `creators` | 1099-1100 / 491-492 | yes |
| | earn page description | 1132 / 524 | yes |
| | earn page FAQ `fee` | 1141-1142 / 533-534 | yes |
| `apps/web/lib/market-v2-strings.ts` | `mv.sp.noFee` (`ShopProfile.tsx` :344) | 398 / 783 | yes |
| `apps/web/app/terms/content.ts` | section 3, second paragraph | 38 / 47 | yes |
| `apps/mobile_flutter/lib/l10n/fees_strings.dart` | `fee.creatorsFree` (`fee_breakdown.dart` :71), the fee line | 12, 43 / 151, 181 | yes |
| `apps/mobile_flutter/lib/l10n/market_v2_strings.dart` | `mv.sp.noFee` (`shop_page_screen.dart` :493) | 398 / 869 | yes |
| `docs/legal/TERMS_PRIVACY_FEES_DRAFT.md` | "Creators pay us no fee" | 34 / 56 | yes |
| `docs/legal/V5_CREATOR_TERMS_DRAFT.md` | says nothing about a fee today: add the sentence | | yes |

Shown only while `creator_fee_bps === 0`: `FeesPage.tsx` :267, `RolePages.tsx` :121. Not public text: `pricing/seed.py` :5, `site/config.py` :136, `docs/launch/LAUNCH_STATUS.md` :12 (W5).
Still true, so left alone: "no commission and no fee" on a returned order, "the full price" a buyer or a shop pays, promotions ("no ecomsbd fee on your first deal": the shop's fee), courier and refund texts.

## Decisions

The brief's V1-V9 and M1-M9 are final. Working decisions, made where the brief leaves a gap:

- **W-D1 Topics.** `creator_intro_videos` in `TABLE_TOPICS` (MARKET), `creator_intro_reports` in `SILENT_TABLES`, as the Today tables are. Both get a row in `capacity/projection.py`.
- **W-D2 The two extra pairs** (`billing.escrow`, `pay.escrow`) change with the others: they describe the very mode in which the fee is taken.
- **W-D3 A repeated request** returns the first withdrawal whatever `expected_fee_paisa` it brings: the fee of the request was fixed when it was made (M5).
- **W-D4 The brief stays out of the commits** until W5 is done, then it is committed (operator, 2026-12-29).
- **W-D5 W2 also redraws every photo on the web**, whatever its size (operator, 2026-12-29).
- **W-D6 The row outlives its video** (`creator_intro_videos`, one per creator): `needs_check` is what stops a creator from getting past a decision by deleting and adding again (V7).
- **W-D7 The profile answer asks the row again.** The public row follows through the outbox a moment later; a hidden, removed or reported video is gone at once. A creator without a video costs no read.

- **W-D8 No confirm step while there is no fee.** One click withdraws, as before, and now keeps its key for a second try. The request always says the fee it was shown, so a fee that begins meanwhile opens the step instead of being taken.
- **W-D9 The creator's card lists their withdrawals** (the route was already theirs, no screen used it), with the fee and what was sent. A failed one shows no fee.
- **W-D10 The site's search descriptions** carry the rate from the site build; the visible words follow the live price.

## Operator actions

- [x] Say in chat whether the brief may be committed to this public repo: yes, after W5 (W-D4).
- [x] Say yes in chat in W5 to the release (2026-12-29).
- [ ] Say yes in chat to the intro switch: first one test creator, then everyone.
- [ ] Update the Play Console "Data safety" form (photos and videos) before the next Android build. The phone part reaches people only with that build.
- [ ] Have a lawyer read the changed fee sentence in the Terms.
- [ ] On the day the fee begins, run one build of the public site, so its search descriptions name the rate too.
- [ ] The 2.5 %, only when withdrawals are about to open. Never start the draft before version 5 is in force (1 January 2027, 00:00 BDT). The preview must show **only** the withdrawal fee changing. Publish with a start at least 7 days ahead. From then on the API cannot go back to a build older than this release (F8).

## Log

- 2026-12-29 · W0 · Read main `250cfe5`: F1 to F10, callers, words, traps. No code, no tests, nothing read or written on production. **Checkpoint saved: start a new session with Prompt B.**
- 2026-12-29 · W1 · Migration `a83001`, `creator_profiles/intro.py`, the creator's, shop's and staff routes, the switch `creator_intro_enabled` (off), account deletion. Tests: `test_creator_intro.py` 17 passed; the touched files around it passed (listing video, foundations, today, network access, perf, migrations, admin, public pages). Migration up/down/up on SQLite; PostgreSQL runs in CI (W5).
- 2026-12-29 · W2 · Web: the creator's card, the shop's block with Report, the public page, the staff section and queue; every photo is drawn again before it is sent. Phone: `core/video.dart`, the card, the block, one shared player. Docs: Play data safety, privacy. The blanked test videos decode to the same frames. Tests: web `npm test` 657 passed, `intro_video_test.dart` 18 passed and the four touched screen files passed; tsc, eslint, analyzer clean.
- 2026-12-29 · W3 · Migration a84001 (two columns, default 0). `payout_fee_bps` in the price book, left out of a stored body at 0. A repeated request is answered before the balance is read; the rail, the recon and "sent to you" use the net; a failed withdrawal gives all of it back. Creators alone get the notice. Tests: `test_market_money.py`, `test_pricing.py`, site, plans, notifications, migrations and perf files passed (7 skipped: PostgreSQL only); migration up, down, up on SQLite.
- 2026-12-29 · W4 · Web: the balance card with its confirm step, the list of withdrawals, the admin field (a typed top-level number was dropped before: fixed), every sentence of the word table, terms and the creator terms draft marked for legal review. Phone: fee and "You receive" under the balance, the same words. Tests: web `npm test` 661, phone 110 in the seven touched files, tsc, eslint and the analyzer clean.
- 2026-12-29 · W5 steps 1 and 2 · Main is still `250cfe5`, so there was nothing to merge; no open PR has a migration. Suites: backend on SQLite and PostgreSQL, Flutter and web in CI; the web app and the public site were built here. Walk on a local stack (EN and BN, 1440 and 360): a 64-second file is refused; upload, replace, watch, three reports hide it, staff keep it, staff remove it, the next one waits, the creator removes it. Withdrawals of ৳500.20 on the fake rail: at 0 all of it is sent in one click; at 2.5 % the fee is ৳12.51 and ৳487.69 is sent; a fee that changed while the page was open took nothing until the new sums were confirmed; the ledger balances. The site built with a fee names the rate everywhere. Fixed on the way: room around the withdrawal buttons. Seen and left: after a new price book is published, each API process may use the old one for up to a minute; the creator pays what the page showed. Pictures: `docs/design/intro-payout-fee/`.
- 2026-12-29 · W5 steps 3 and 4 · **Released on the operator's yes, 09:30 to 09:42 UTC.** Order: backup (read back completely), migrations `a83001` and `a84001` by hand (the running build stayed ready, `ahead`), web `56a6db17` (rollback `a66ce3fa`), merge of PR #219 as main `0a313d4` (API and worker; rollback build `null-memory-7866`), public site `04c1cf97` (rollback `e721e5c5`). Checks: health 200 through the whole rollout and `at_head`; 74 of 74 addresses; no published price book holds `payout_fee_bps`; the switch has no row; the public settings only gained `payout_fee_bps` = 0; the fees, earn, terms and privacy pages answer as before. Watch of 10 minutes: 74 of 74 answers good, no error line of the API or the worker. Not checked on production: anything behind a sign-in, a real phone video (step 5).
