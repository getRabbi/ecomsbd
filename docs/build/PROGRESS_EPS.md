# EPS online payments: build ledger

Brief: `docs/build/EPS_PAYMENTS_PROMPT.md` (sanitized copy; the operator keeps the original) · Base: main `82a2477` · Branch `payments/eps`, one draft PR ("Pay online with EPS: plans, packs, fee invoices").

## Now

**E5: the release candidate is proven in the real EPS sandbox (2026-12-31).** The operator approved the text, the release and the switch for everyone on 2026-12-31.

| Phase | What | State |
| --- | --- | --- |
| E0 | Contract and code map | done |
| E1 | Client, settings, `eps_smoke` | done, seen in the sandbox |
| E2 | `online_payments`, start, verify, reconcile, refunds | done, seen in the sandbox |
| E3 | Web checkout, result page, staff list, labels | done, seen in the sandbox |
| E4 | Terms and privacy drafts, runbook, test matrix | done; the text is on the pages by the operator's decision, no lawyer has read it |
| E5 | Full suites, sandbox walk, **stop for the release decision** | in progress |

**Next action:** the operator's own live payment and its refund (step 8). Until then no live payment has been proven to the end.

## Blockers

| Name | What is missing | What it holds back |
| --- | --- | --- |
| `LEGAL_REVIEW` | A lawyer still has to read the Terms and Privacy text | Nothing any more: the operator approved the text on 2026-12-31 and it is on the pages |

## Operator actions

1. Done 2026-12-31: the sandbox values.
2. Not needed: EPS's test page has its own Success, Fail and Cancel buttons.
3. Legal review of the EN and BN text in `apps/web/lib/online-payment-terms.ts`. It is on no page until `ONLINE_PAYMENT_TEXT_REVIEWED` is set to true.
4. When still open after the sandbox session: send `docs/providers/eps/QUESTIONS.md` to EPS.
5. Optional, the operator's decision of 2026-12-31: bKash and Nagad receiving numbers in Admin > Payments. Without them nobody can pay while EPS is down or switched off.
6. In the approved release window: the seven live values, typed into Northflank for the API and the worker.

## Release plan (approved by the operator on 2026-12-31)

Follows `docs/runbooks/RELEASE_ORDER.md`. The operator took back the pause of 30 December to 2 January on 2026-12-31.

| Step | What | Good when | If not |
| --- | --- | --- | --- |
| 0 | main merged into the branch, one migration head, all CI checks on the exact commit; PR #227 (`a87001`) still open or, if it landed first, `a88001` re-pointed to it | 16 of 16 checks | stop |
| 1 | Read only: revision `a86001`, no `online_payments` table, the switch off everywhere, EPS settings all there or none, the running builds and web versions written down as rollback targets | as expected | stop |
| 2 | Full dump of the public schema, read back to the end | every table in it | stop |
| 3 | Migration `a88001`: one new table, nothing else changes | the running build stays ready, database `ahead` | stop; nothing has to be undone |
| 4 | The live values into Northflank, API and worker (the old build ignores them; part of the group would stop the new build) | names only: seven set | leave all seven out: paying online stays unavailable |
| 5 | Merge the PR once; API, then worker | ready 200, `at_head`, the job `online_payments_reconcile` in the worker's log | both back on the previous build |
| 6 | Web app, then the public site, **switch off** | smoke, 10-minute watch, no way to pay online on any page | previous web version |
| 7 | The switch on for every shop (D14, no pilot shop) | Admin shows it on; the plans page of a real shop can start a payment | switch off in the panel |
| 8 | The operator's own live payment from a phone, 100 taka (200 SMS or 100 calls), then the full refund in the EPS dashboard, recorded once confirmed | right name and amount, PAID, one pack, one notice, unused units taken back | switch off in the panel |

The database is never taken back: the previous build runs on the new schema. With an open payment the
seven values stay in place, also after a rollback, and the payment is asked about as soon as the new
build is back.

## Code map (main `82a2477`, paths under `backend/app/`)

| Area | What is true today | Where |
| --- | --- | --- |
| Purposes | `PaymentPurpose` is exactly PLAN, MARKET_FEE, CREDIT_PACK | `billing/manual_payments.py:101` |
| One grant path | `ManualPaymentReview.approve` grants all three and is what EPS reuses | `billing/manual_payments.py:663` |
| Plan race | `approve` reads the subscription without a lock, then sets the end from it: two approvals at once can lose a period. It needs a lock per shop | `billing/manual_payments.py:663`, `billing/service.py:133` |
| Submission row | method 16, trx_id 32, unique together over every shop; `payer_number_masked` is not null; `payer_key` may be null | `billing/models.py:455` |
| Manual methods | BKASH and NAGAD only; EPS stays out, so the manual API refuses it | `billing/models.py` `ManualPaymentMethod` |
| Channel | An unknown channel header falls back to the server default, so a phone can look like the web. A web-only check is needed at the server | `billing/providers/registry.py:43`, `api/deps.py:627` |
| Pack discount | Reserved by the payment's id, settled at approval. `settle` says nothing when the reservation was released | `promotions/offers.py:465`, `promotions/engine.py:710`, `:755` |
| Payer identity | `payer_key` is only one of several links between shops; without it the others still count | `promotions/people.py:109` |
| Fee invoice | `mark_paid` returns silently for a PAID invoice, so a second payment would look delivered | `market_ledger/fees.py:259` |
| Staff alert | Every payment that is not Nagad is called bKash | `admin/alerts.py:55` |
| Same label bug | Web and phone do it too | `apps/web/lib/manual-payment.ts:118`, `apps/web/components/admin/TrxPayments.tsx:76`, `apps/mobile_flutter/lib/data/billing/manual_payment.dart:61` |
| Logs | The API's own request line has no query. The server's access log does, so the return address needs its query taken out | `api/middleware.py`, `core/redaction.py` |

**Migrations:** the head on main is `a86001`. The open PR #227 adds `a87001`. This branch uses `a88001`; its parent is corrected to whatever the head is when it is merged.

## Decisions

| # | Decision | Why |
| --- | --- | --- |
| D1 | "Web" is proven by the browser's own `Origin` header being one of our web origins, together with no sign of the phone app (channel other than WEB, app version, install id, a session bound to a device) | Page scripts cannot set `Origin`, and the phone app sends none. A channel header alone is never enough |
| D2 | The sandbox checkout host list starts empty | The documents only show a live-looking host. A guess could send test values to the live page |
| D3 | A lock on the shop's row orders every plan approval, manual or EPS | There may be no subscription row to lock on a first purchase |
| D4 | The 20-digit payment number is both the EPS number and the submission's `trx_id` | One reference in every history, and the existing unique key then forbids a second submission |
| D5 | A retry carries `retry_of`, so all tries of one purchase share an order; a fee invoice is its own order. A pack discount moves to the newest try, and to whichever try is paid | One purchase is delivered once, and one offer is never held twice |
| D6 | Only `GRANT_FAILED` and `MANUAL_CLAIM_WAITING` can be resolved by asking EPS again. A mismatch, a double payment and a refunded payment never can | The brief: no automatic approval of those |
| D7 | A refund of a plan ends it only when that payment alone holds it up (newest subscription, latest payment, no earlier time or trial left). Otherwise the plan is kept and the answer says why | Never take away access that something else paid for |
| D9 | EPS's strip shows on the public site only when the switch is on for every shop, and in the app only for a shop that can pay. The static HTML never has it; the browser adds it at the very end of the page | A page must not show a way to pay that is not there |
| D10 | The pack form opens with a button, a TrxID form is folded below the online one | Two long forms at once are hard on a phone |
| D11 | The legal draft is in the site's own structure behind `ONLINE_PAYMENT_TEXT_REVIEWED = false`, and `eps_payments_enabled` stays off until it is true | The checkout asks the buyer to agree to it, and unreviewed text must not go out with an unrelated deploy |
| D12 | The operator's decision, 2026-12-30: when a shop changes plan, the days left become days of the same worth on the new plan, by the two monthly prices, rounded up to a whole day. The same plan keeps every day. It holds for EPS and TrxID alike (`time_left_on` in `billing/manual_payments.py`), and the page says it before the money | EPS delivers with nobody in between, so the rule has to be right by itself |
| D13 | The operator's decision, 2026-12-30: the plan a shop is on can be renewed from its own tile, at any time, in the 3 days of grace and during a trial. A plan that Google Play or bKash renews gets no such button | The reminder asks to pay again, and the page offered no way to do it |
| D14 | The switch goes on for every shop in the release itself, not after a pilot shop | The operator's decision, 2026-12-31. The first live payment is therefore the proof of the live page's host and of calls from our servers; the switch goes off again if it fails |
| D8 | A review with a different amount can be recorded as refunded for the amount that came in; one with no money is closed with a note | Both must be able to leave the queue without a grant |

## Evidence

| Kind | What | Result |
| --- | --- | --- |
| Mock | E1 client against `httpx.MockTransport`; E2 lifecycle through the real API and worker code with a pretend EPS | pass, see Tests |
| PostgreSQL 16 (throwaway, local) | 11 race tests; migration up, down, up | pass |
| Local walk (pretend EPS, SQLite) | Plan, pack and invoice checkout, leaving for the payment page, the result page in each state, the staff page; 1440 px and 360 x 800, EN and BN | pass, no sideways scrolling, no page errors |
| Real Chrome on the operator's computer (pretend EPS, SQLite) | Signed out: back to the payment after signing in. A pack by keyboard only, with a wrong post code first. Coming back by the cancel address, then the page finds the payment by itself. An invoice in Bangla with a double click: one payment, delivered by the worker while the tab stood on the payment page. The same purchase paid twice: delivered once, the second to review, refund asked for and recorded. Switched off in the panel while a buyer was on the payment page: nothing new can start, TrxID stays, that buyer's pack was delivered | pass, after four fixes: focus and scroll of the pack form, day totals after a refund, two sentences on the refund form that promised too much, and the browser's Back button (pressing pay again now opens the payment page that is already open instead of a second one) |
| CI on `4cae2b6` | The full suites: backend on SQLite and PostgreSQL, web, phone app, secret scan, image, restore drill | all 16 checks pass |
| Real Chrome (pretend EPS, SQLite), change of plan (D12) | A year of Growth, then a month of Pro paid online; then a month of Growth by TrxID, in Bangla, approved over the staff API. Each time the end date said before paying was the one delivered (150 days, then 481) | pass |
| Real Chrome (pretend EPS, SQLite), renewal (D13) | A Growth plan one day past its end: **Renew**, paid online, paid for 30 days from that day; pressed again, the days left stay. EN and BN | pass |
| Release candidate `29a926f` on its own local build, 2026-12-31 (pages only, no EPS call) | Switch off by default, on and off again for one shop and for all from the panel's own route; Online (EPS) page, its menu entry and the switch in Admin > Flags; the staff list refuses a call without a key | pass |
| The five EPS pictures, same build | The button picture in the checkout; the light strip under the packs; the dark strip on the public site, wide at 1440 px and the narrow one at 360 px, and only while the switch is on for all; shapes as in EPS's files | pass, no sideways scrolling |
| Sandbox address, 2026-12-31 | Reached from this computer over a checked certificate, without credentials and without a payment call | reachable; this proves nothing about payments |
| **EPS sandbox, real calls**, 2026-12-31, this branch's API, worker loop and web on a local computer | **Paid:** a pack (EN, 1440 px), a month of Growth, a fee invoice (Bangla, 360 px): each delivered once, one notice each. **Cancelled** and **failed:** nothing delivered, stays "Checking". **Tab lost after paying** (the way back stopped in the browser): the worker asked at 2 minutes and delivered. **Double click:** one payment at EPS. **Two tries of one purchase, both paid:** one delivered, the other `PAID_TWICE`, one staff alert, the buyer is told of the full refund | pass |
| Refund records on those payments (the record only; no refund was asked of EPS) | A smaller amount refused; pressing twice changes nothing; a pack with 40 of 100 used gave back 60; the plan ended; the invoice stayed paid; day totals right: 6 paid, 4 refunded, 2 open | pass |
| **Live**, 2026-12-31 (30 December 20:16 to 20:28 UTC) | Backup read back whole; migration `a88001`; PR #228 merged as `b796bae`; API and worker rolled out without a failed readiness check; web `943dd6dc`, site `30418c23`; smoke 14 of 14 and 24 of 24; the test shop opened one real payment page (`pg.eps.com.bd`, right name, BDT 100.00) and left it unpaid; the worker's own check of it was answered by the live system | pass |
| Live payment and refund | not done yet: only the operator pays | open |

## Tests

Run from the repository root with `PYTHONPATH=backend python -m pytest <file> -p no:cacheprovider -q`; the race file needs `TEST_DATABASE_URL` of an empty PostgreSQL.

| When | What | Result |
| --- | --- | --- |
| E1 | `test_eps_client.py` | 139 passed |
| E1 | config, production check and redaction files | 279 passed |
| E2 | `test_online_payments.py` (start, who may, return address) | 57 passed |
| E2 | `test_online_payments_delivery.py` (three purchases, time table, reviews, discount, outage) | 30 passed |
| E2 | `test_online_payments_staff.py` (list, refunds, day totals) | 12 passed |
| E2 | `test_online_payments_races.py` on PostgreSQL 16 | 11 passed (skipped on SQLite) |
| E2 | billing, entitlements, credits, manual payments, admin (3 files), plans, referrals, migrations, promotions (3), bootstrap, realtime, worker budget, outbox, tenant isolation, market money, retention | 481 passed, 2 skipped |
| E2 | migration `a88001` up, down, up on SQLite and PostgreSQL | pass |
| E2 | `ruff`, `mypy` on every changed module | pass |
| E3 | web: `online-pay.test.mjs` (15) and 26 touched files | pass |
| E3 | web: types, lint on touched files, production build, static site build | pass |
| E3 | phone: `fees_screens_test.dart`, `flutter analyze` on the touched folders | 25 passed, no issues |
| E3 | backend: `test_online_payments.py` 58, `..._delivery.py` 30, `test_site_public.py` with `test_market_money.py` 45 | passed |

Full suites run once, on the release candidate (E5).

## Test matrix (brief, E4)

Files under `backend/tests/` unless said.

| Area | Where it is shown |
| --- | --- |
| Client | `test_eps_client.py`: signature from the key's own text, token life and 401, amounts, missing and double fields, V4 and V5 answers, checkout hosts per environment, nothing secret in logs or errors |
| Core | `test_online_payments.py`: who may start and from where, same click twice, changed price, lost answer, refusal, forged return. `test_online_payments_delivery.py`: the three purchases, answers that do not fit, a dead worker, an old answer, a price change after the start, delivery that failed and was repeated |
| Real database races | `test_online_payments_races.py`, PostgreSQL only: API, worker and staff at once; two tries of one purchase; plans at one moment; invoice paid both ways; refund against a late answer |
| Lifecycle | `test_online_payments_delivery.py`: the whole time table and a payment after it, discounts, no payer number, switch off, lost settings. `test_online_payments_staff.py`: refunds of the three purchases, a used pack, a newer plan, an extra charge |
| Regression and UI | the full suites in E5; `apps/web/tests/online-pay.test.mjs`, `online-payment-terms.test.mjs`; `apps/mobile_flutter/test/features/fees_screens_test.dart` (no way to pay on the EPS page) |

## Sessions

- 2026-12-30: E0. Read the two guides, the collection's shape and the code; wrote the contract, this ledger and the names in the env examples.
- 2026-12-30: E1 (`c20002c`) and E2. The client, the smoke tool, the payment table, start, verify, delivery, reconcile, refund records and their tests. Nothing was sent to EPS.
- 2026-12-30: E3. One checkout for plans, packs and invoices, the result page, the staff page, day totals, names of the payment on web, staff and phone. CI on E2 was red for two reasons, both fixed: an invented test password that looked real to the secret scan (one exact allowlist entry), and the public return address missing from the list of routes without a session.
- 2026-12-30: E4. Terms and Privacy drafts (unpublished), `EPS_PAYMENTS.md`, TrxID as the fallback in `MANUAL_PAYMENTS.md`, the questions for EPS, one missing test (a price change after the start).
- 2026-12-30: E5, first part. main has nothing new (`82a2477`), one migration head (`a88001`). The full suites run in CI on the pushed commit. A walk in real Chrome with the pretend EPS. The sandbox part waits for the operator's values.
- 2026-12-30: E5, change of plan (D12). The days left become days on the new plan by price, for EPS and TrxID; the plans page says it before the money; one more paragraph in the Terms draft for the legal review. Targeted tests: `test_manual_payments.py` 38, `test_plans.py` 27, the plan tests of the delivery file 3 and of the staff file 8, web 30. The full suites run in CI on this commit.
- 2026-12-30: E5, renewal (D13): the button, one sentence on the paid time before every plan payment, a test of a renewal in the days of grace. "Does not renew by itself" was also shown to shops on a Google Play plan; now only for a plan paid here. Charging by itself (auto renew) is open: the EPS documents have no such call, so it is the last question for EPS.
- 2026-12-31: E5, second look. PR and CI as written (16 of 16 on `29a926f`), nothing new on main, production ready at `a86001`. `EPS_SANDBOX` is still open: five values are empty. Checked on a local build of this branch: the panel page, the switch and the five pictures. `eps_smoke` now shows what each answer looks like and why EPS refused, in plain words without values, so the first real call can be read. The release plan above.
- 2026-12-31: E5, the real sandbox. The operator filled in the values; the first call worked as built. The only change to the code is the sandbox page's host. All rows of the walk above were made against EPS itself, none with a pretend one.
- 2026-12-31: released, and the switch is on for every shop since 20:27 UTC of 30 December (D14). Rollback: API and worker build of `82a2477`, web `da145185`, site `5a40cffd`; the seven values stay while a payment is open.
