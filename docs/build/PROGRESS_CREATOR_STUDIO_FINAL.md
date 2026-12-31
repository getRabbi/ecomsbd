# Creator Studio final UI, withdrawals and earnings dashboard: build ledger

Brief: `docs/build/CREATOR_STUDIO_FINAL_PROMPT.md`, design: `docs/design/creator-studio-final/` (both local files on the operator's machine, see L1) · Base: main `b796bae` · **One branch (`creator/studio-final`), one draft PR, one merge, in S7**

## Now

S7: main into the branch, every full suite once, the walk on a local stack, the release note, then stop and ask.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| S0 | Map, no code | done | "studio-final: S0 map" |
| S1 | Withdrawal rules, backend | done | "studio-final: S1 withdrawal rules" |
| S2 | Dashboard, links and setup data | done | "studio-final: S2 dashboard data" |
| S3 | Manual sending, staff side | done | "studio-final: S3 manual sending" |
| S4 | Home line, Earnings, withdraw (web) | done | "studio-final: S4 home, earnings, withdraw" |
| S5 | Payout method, verification, profile | done, e-mail code PARTIAL | "studio-final: S5 method, verification, profile" |
| S6 | My work, Messages, Settings, phone | done | "studio-final: S6 my work, messages, settings, phone" |
| S7 | Proof, then stop | next | |

**Migrations:** the head on main is `a88001`. Two open PRs add one: #227 (`a87001`, its parent must move to the head before its merge) and #229 (`a89001` on `a88001`). This branch takes `a90001` and up, on `a88001`. Look again in S7.

## S0: what the code already has, checked

Paths are under `backend/app/` unless they start with `apps/`.

| Line of the brief | Result |
| --- | --- |
| Withdrawal | Confirmed. `market_ledger/escrow.py` `request_payout` :430, `creator_view` :143, `_finish` :561; `POST /market/payout-requests` in `api/v1/market_money.py` :334; `BalanceCard` in `apps/web/components/market/MoneyViews.tsx`. `payment_rail` is `none` by default (`core/config.py` :828) and `rail_for` then answers `None` |
| Fee | Confirmed. `pricing/schema.py` :137, 0 when absent and left out of the stored body (:221) |
| Payout method | Confirmed, `creators/receive.py`. bKash and Nagad store **no name**; only a bank account has `account_name`. S5 adds it |
| Score | Confirmed. `network/service.py` `profile_strength` :389, `verification_view`; `VERIFY_ITEMS` in `apps/web/lib/personas.ts` |
| Chart | Confirmed, `apps/web/components/market/MonthlyBars.tsx` |
| Clicks | **Corrected.** `clicks_human` is one total per link for all time. Single clicks are in `market_link_clicks`, which a nightly job may delete after 35 days (`market_retention_click_days`). See L3 |
| Not verified | **Corrected.** `request_payout` never looks at the account's approval today. D3 adds it |

### Callers and readers

| What | Where |
| --- | --- |
| `request_payout` | `api/v1/market_money.py` :337 only. Client: the web's `BalanceCard`. The phone app never calls it |
| `EscrowService.creator_view` | `api/v1/market_money.py` :521 (`/market/money/summary`), `api/v1/market_earnings.py` :269 (`/market/earnings/summary`). `hire_campaigns/service.py` has another function with the same name |
| `set_receive_method` | `api/v1/market_money.py` :320 only |
| `read_receive_method` | `api/v1/hires.py` :370 and `api/v1/market_money.py` :629 (a shop that pays this creator), `promotions/people.py` :116, `escrow.py` `_destination` |
| `profile_strength` | `network/service.py` :477 (`GET /network/access`); the bucket event in `api/v1/network_access.py` :155 |
| `MarketRailOperation` | `escrow.py` (`_by_key`, `_new_operation`, `apply_rail_event`, `_finish`, `_mark_paid_out`, `recon`), `market/notify.py` :501, `api/v1/market_money.py` :222 and :681 |
| `market_min_payout_paisa` | `core/config.py` :787, `escrow.py` twice; both env examples say 50000 |

### Design blocks without a data source yet

| Block | What we do |
| --- | --- |
| Daily, weekly and monthly series, the period before, top links | S2 |
| Links table with returned, on the way and earned | S2 |
| One list of recent activity | S2 |
| `setup` score and steps | S2 |
| Receipt, TrxID and reason of a withdrawal, frozen number | S1 (columns), S3 (staff writes them) |
| "Checked" with its own time in the tracker | No such time exists. The step is shown as done without a time |
| Partner balance, "pause all withdrawals" | S3, new |
| "Name matches" for bKash and Nagad | S5 stores the name; S3 shows "no name saved" until then |
| Saved, Today, and the number beside Saved | No such studio route. Left out of the menu (L4) |
| Search box in the top bar | The studio has a command palette, no search over products and campaigns. S4 decides on what exists |
| "On time 96%", "Brands who looked this week" | S5 looks at the level and profile view data; no figure without a source |

## Decisions made while building

- **L1.** The brief and the design folder stay out of the commits: the repo is public and the brief holds business and legal plans. The operator decides in S7.
- **L2.** Migrations start at `a90001`, so #227 and #229 keep their numbers.
- **L3.** Clicks in a period: a link made inside the period uses its counter; for 7 and 30 days the single clicks are counted; for 90 days an older link answers "not known" instead of a number that is too low; "All" uses the counters.
- **L4.** `/studio/saved` and `/studio/today` do not exist, so neither is in the menu (brief, "The design"). The Today rail stays where it is on Home's pages.

- **L5.** Order of the checks in `request_payout`: switch and rail, approved account, payout method, then (after the lock) the same key again, the wait after a changed number, the 7 days, the minimum, the balance, the fee shown. The rail's own KYC check stays where it was. An account that is not approved answers `MARKET_KYC_REQUIRED` with `reason: not_verified`: no new code for an old phone app.
- **L6.** The state on the card is the first that applies: not verified, no method, in progress, method wait, the 7 days, failed, below the minimum, ready. A failure is no longer shown once the number was changed after it.
- **L7.** The Pricing Book's `payout_min_paisa` and `payout_cooldown_days` are optional and win over the settings. Without them nothing is written into the stored body, so an older build still reads it. A first value is always treated as "worse" (7 days' notice): the book does not know the setting it replaces.
- **L8.** Saving the same method again is no change: no wait and no notice.

## S1: what was built

`market_ledger/withdrawals.py` (rules and state, pure), migration `a90001` (number, masked label and note on a withdrawal; when the method was changed), settings `MARKET_MIN_PAYOUT_PAISA` 100000, `MARKET_PAYOUT_COOLDOWN_DAYS` 7, `MARKET_PAYOUT_METHOD_WAIT_HOURS` 24, codes `MARKET_PAYOUT_COOLDOWN` and `MARKET_PAYOUT_METHOD_WAIT`, a notice in the app and an e-mail to the owner after a change of number. Tests: `backend/tests/test_payout_rules.py` (10; the one with two requests at the same moment needs row locks, so it is skipped on SQLite and runs in CI on PostgreSQL), and the neighbours.

## S2: what was built

`commissions/dashboard.py` with `GET /market/earnings/series`, `/links` and `/activity`, and `setup` in `GET /network/access`. Tests: `test_earnings_dashboard.py` (10), read budgets in `test_perf_r3.py` (series 3, links 8, activity 3, network access 3), a network access and an analytics run. No migration, no new index: every query starts from an index on the creator that exists.

- **L9.** What is taken back later (a return after release, a dispute) leaves the day the commission was earned, as a void one already does. So a day never goes below zero because of a return, and "less clawbacks" holds for every period. The activity list shows the same thing on the day it happened.
- **L10.** Campaign money has two sources and a hire is in only one: the creator's side of the ledger entry when ecomsbd held the money (hires and sponsored posts), or the payment the creator confirmed when the shop paid straight. Nothing is added up from the settlement rows.
- **L11.** The period before is compared only when the creator had money on its first day or earlier. "Since the first money" is the only honest sign of "that whole period has data".
- **L12.** The links table follows orders by the order's date (clicks, orders, delivered, earned are one group of orders), the chart and "links that earned most" by the day the money was earned. For "All" both give the same sum.
- **L13.** 90 days in weeks are 12 full weeks that end today and one first week of 6 days, so the sum stays 90 days.
- **L14.** A hire's own link is not in the links table when the hire pays no commission: its orders are in the campaign's results.
- **L15.** In the setup score a channel counts as in the verification list, linked or connected. Otherwise a creator whose platform cannot be connected yet could never reach 100. While staff look at an account the blue tick step is locked and marked `waiting`.
- **L16.** `analytics.epoch_seconds` now takes the floor on PostgreSQL. A cast rounds, so the last half second before midnight went to the next day.

## S3: what was built

The `manual` rail (`payment_rails/manual.py`, `manifests/manual.yaml`), the staff's desk (`market_ledger/payout_desk.py`, `api/v1/payouts_admin.py`), migration `a91001` (one small append-only table for pause and the hand-entered balance, one TrxID for one withdrawal), the hourly watch, and the panel's page Money, "Withdrawals to send". Both ends of a withdrawal go through `_finish`. Tests: `backend/tests/test_payout_desk.py` (11), the admin web tests, price book fields for the least and the days.

- **L17.** Production refuses to start with `PAYMENT_RAIL=manual` unless `MARKET_PAYOUT_LEGAL_OK=true`. It is false in both env examples and nothing in this branch sets it.
- **L18.** Its own permission, `admin.payout_send`, super admins only. The others see the list with masked numbers. A shared panel key can look but not send: it names nobody, so "the sender is not the creator who asked" could not be checked.
- **L19.** The TrxID is the audit entry's reason, and the day's statement of this rail is read from the audit log. So the nightly recon compares two records that are written apart, not the ledger with itself.
- **L20.** "Mark sent" sends back the sum the panel showed; another sum is refused. A phone number typed in the place of the TrxID is refused too.
- **L21.** A pause answers the code an old app already knows, `MARKET_RAIL_UNAVAILABLE`, with `reason: paused` and its own words. The same request again still answers with the withdrawal it made.
- **L22.** The first CI run was red on `test_product_events`: an old test in `test_marketplace_v2_reads.py` left a switch on, and a new test file moved both into one shard. The old test now cleans up.

## S4: what was built (web)

`components/studio/`: the setup line, the money card with its states, the four steps, the chart (own SVG, running total, daily bars, table), the split, the activity list, the withdraw panel, the withdrawals tab (tracker, 7 days, list, receipt, CSV), links and orders, claims, Home's paid campaigns and products, the balance chip. The arithmetic is apart from React in `lib/withdraw.ts`, `lib/earnings-chart.ts` and `lib/setup-line.ts`. Words in `lib/withdraw-strings.ts` and `lib/studio-final-strings.ts`. Gone: `MonthlyBars`, `BalanceCard`, `PhotoCard`, `StrengthMeter`, `DealsForYou` and their words. Tests: `apps/web/tests/studio-final.test.mjs` (25). Looked at in a browser with sample answers at 360, 390, 800, 1280 and 1440 px, EN and BN: nothing is wider than the screen.

- **L23.** "Checked" in the tracker is done as soon as the request is processing (the rules are checked at the request). It shows no time: the API has none.
- **L24.** Handle, topics, areas and terms of a new Studio are no part of the score, but nothing works without them. They are the line's first step ("basics"), and their form moved from Home to the top of Profile.
- **L25.** A paid campaign on Home has no shop name and no picture: the API keeps the shop's name from creators until they are hired, and there is no picture. It shows the platform, the format and the days left. The price is "Up to", what the brief says.
- **L26.** No numbers beside "My work" in the menu: they would cost one more read on every page.
- **L27.** `/me` has a new field `market_escrow`. The balance in the top bar is asked for only when it is true, so no page reads it today. It is not on phones: the design has none there.
- **L28.** A failed withdrawal offers "Check the number" first and "Withdraw again" beside it. While staff has paused withdrawals the ready card says so and its button is shut.
- **L29.** `/studio/disputes` answers with the tab "Claims and disputes" now. The app is a static export, so the redirect runs in the browser.
- **L30.** The Studio alone folds at 1024 and 768 px; the shop side keeps 1200 and 900. In the phone's bar "Profile" took the place of "More", the menu button in the top bar opens the rest, and Messages has its own button up there.
- **L31.** "Download statement" is not there: a statement has no file today. The withdrawals have a CSV and a receipt.
- **L32.** The CI run of S3 was red on four tests, two of them checks of our own habits: the hourly watch had no runbook, and the migration named its table by a variable. One new test left a ledger account below zero, and one old test counted another test's rows. All four are fixed.

## S5: what was built

`/studio/settings?s=receive` and `?s=verification` are pages of their own now (`components/studio/PayoutMethod.tsx`, `GetVerified.tsx`), loaded only in the Studio. Profile opens with what a brand reads (`ProfileOverview.tsx`): the person, channels, rate card, intro video, and beside it the score with the open steps first. The form is `?edit=1`. Rules apart from React and tested: `lib/payout-form.ts`, `lib/profile-overview.ts`, `scoreRows` in `lib/setup-line.ts`; tests in `tests/studio-profile.test.mjs`. Backend: the name on a bKash or Nagad account is kept with the number.

- **L33. PARTIAL: no code to the e-mail when the payout method changes.** The sign-in system's code for a signed-in user (`reauthenticate`) is checked only when a password changes, a one-time sign-in code would start a new session, and the phone apps in use could not send one. The 24 hours (D4) and the notice stay.
- **L34.** The design says "Only you see the full number, brands never do". That is true only when ecomsbd sends the money. While shops pay straight, a shop that owes sees the number on its statement, so the page says that instead, and it speaks of "24 hours" only where the wait exists.
- **L35.** The name on the account is asked for on the web. The API keeps it optional, because the phone apps in use do not send it. Adding or correcting only the name is no new number: no wait and no notice.
- **L36.** Left out of the design: "On time 96%" and "9 withdrawals sent" (no source a creator may read), "Added on" (only a change has a date). "Brands who looked" is there when the API gives it, from five shops up.
- **L37.** A channel says how it is known: connected, checked by a code, waiting for proof, or only a link. Links written by hand are still added and removed in Profile, in a fold under the channels.
- **L38.** Which numbers the public page shows is set in Settings, "Profile visibility", only. It was in Profile too.

## S6: what was built

**Backend.** Six topics a creator can switch off (`notifications/topics.py`): money available, a withdrawal sent or failed, you can withdraw again, a brand's invite or answer, a draft or post that is due, new work. `GET/PATCH /account/notification-preferences` has the new optional fields `topics` and `muted_topics`. A daily job (`market_ledger/withdraw_again.py`, runbook `market_withdraw_again.md`) says "you can withdraw again" once per waiting time, only when the balance is at least the minimum and only while ecomsbd holds the money. A hire says when the brand's answer and the post are due (`review_due_at`, `review_hours`, `publish_due_at`).

**Web.** `/studio/work` is one page with tabs (`WorkPage.tsx`): running jobs in five steps with one main button, applications, invites and offers, links, finished, samples. A chat opens with what it is about, what is due and short answers that fit (`ChatHead.tsx`). Settings start with the four groups of the design (`SettingsHome.tsx`). Rules apart from React and tested: `lib/studio-work.ts`. Every Studio route was looked at from 360 to 1280 wide, in both languages and with 130% text: nothing runs over the side.

**Phone app.** All eleven `Phone*` screens: the setup line and paid campaigns on Home, the money card, the running-total chart that a finger can read, withdraw, withdrawals with their steps, links and orders, payout method, Get verified, My work, a chat's head and answers, Settings. The rules are the web's, ported with the same test cases (`data/market/withdraw.dart`, `earnings_series.dart`, `setup_line.dart`, `data/hire/studio_work.dart`), and the words are the web's, key for key (`l10n/studio_final_strings.dart`). Every new API field is optional: an older server shows no chart, no link numbers and the old checklist instead of the setup line. In DIRECT there is no withdraw button, tab, page or switch.

**Tests.** Backend: notices, hires and withdrawal rules. Web: 41 neighbouring files. Phone: 25 rule tests, the money card in all eight states plus DIRECT and the withdraw page at 360 and 412 wide, EN and BN, text 1.0 and 1.3, every new screen from top to end at 360 wide, and 19 neighbouring files, 408 tests in all.

- **L39.** Topics are kept in the column that exists (`muted_kinds`, as `TOPIC:<name>`), so there is no migration. A topic that is off sends nothing to the phone; the notice stays in the list.
- **L40.** While ecomsbd holds the money, the notice per order "money is due" is replaced by one a day with the sum that became available.
- **L41.** While shops pay straight, the two withdrawal topics are not shown, and "money becomes available" reads "a shop owes me money".
- **L42.** The old pages `/studio/deals` and `/studio/hires` lead to the matching tab of My work. The pages of one hire and one deal stay.
- **L43.** A hire has no picture in the data: its first letter stands there. Quick answers only fill the box, nothing is sent by a tap on them.
- **L44.** The Hires tab, applications to campaigns and paid campaigns on Home are there only where paid jobs are open.
- **L45.** Left out of the design: the filters sheet on Brands (there are no filters there) and separate pages for Saved and Today (a tab of Opportunities and a block on Home).
- **L46. Phone app.** Steps that have no screen in the app (connect a channel, name, bio, rate card, videos, what brands can see) open the website, and the app reads the state again when the person comes back.
- **L47. Phone app.** The design has three tabs in Earnings. While ecomsbd holds the money there are four, because the shops' statements stay readable.
- **L48. Phone app.** The monthly bars and the line about the best month are gone: the running total took their place. Chats and the notices bell are in the top bar of a creator now, as in the design.
- **L49. Phone app.** The Studio's purple is the web's now. A chat about a paid job has no box for a commission, as on the web.

## Blockers

None that stop the work. PARTIAL: the e-mail code for a new payout method (L33).

## Operator actions

- [ ] Lawyer: may ecomsbd hold creators' money and pay it out after 7 days, and are the words "available" and "withdraw" fine? In writing.
- [ ] A permitted way for sellers' money to come in.
- [ ] `MARKET_MIN_PAYOUT_PAISA` was 50000 in the production env example. If it is set in Northflank, that value wins over the new default of 100000: change it there or remove it.
- [ ] Publish the withdrawal fee (2.5%) only shortly before withdrawals open.
- [ ] Who sends the money, on which days, by what hour. The screens promise no hour until this is decided.
- [ ] Say whether the brief and the design folder may be committed (L1).

## Log

- 2026-12-31, session 1: S0 map, S1 withdrawal rules, S2 dashboard data, S3 manual sending, S4 Home, Earnings and withdraw on the web, S5 payout method, verification and profile.
- 2026-12-31, session 2: S6 My work, Messages, Settings, notices, the phone pass on the web and the phone app's Studio.
