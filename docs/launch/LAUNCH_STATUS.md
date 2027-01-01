# Launch status: what is live (29 December 2026)

Production: API `https://api.ecomsbd.com`, workspace `https://app.ecomsbd.com`, public site
`https://ecomsbd.com` (static, its own Worker), database migration `a85001`. A merge to `main`
builds and deploys the API and the worker (Northflank); the two Workers go out by hand.

## Now

| Part | State |
|---|---|
| Creator network (sellers, creators, deals, links, codes, statements) | live; a shop or creator starts deals after verification |
| Our fee | Free 10 % until 31 December 2026, **15 % from 1 January 2027**; Growth 7 %, Pro 5 %. Creators pay nothing |
| Workstation (orders, couriers, money, stock) | free on every plan |
| SMS and automatic calls | free until 31 December 2026; from 1 January each plan has a monthly amount, then packs (৳450 for 1,000 SMS or 500 calls) |
| Paying for a plan or a pack | bKash / Nagad with a TrxID, approved on Admin > Payments. On for every shop; opens when the receiving numbers are entered there |
| Intro video on a creator's profile | built, switch `creator_intro_enabled` off |
| Fee on a creator's withdrawal | built, 0. Has an effect only with protected payments |
| Google Play payments | built, not switched on |
| Campaigns and paid hires | built, "Early access" |
| Creator's intro video (a YouTube link, up to 3 minutes) | live since 29 December 2026, switched on for one test creator only (`creator_intro_enabled`). Ledger: `docs/build/PROGRESS_INTRO_LINK.md` |
| Protected (escrow) payments, Shopify / WooCommerce / own website, Messenger and WhatsApp inbox, iPhone app | not live |
| Android app | 3.1.0+314 |

Ledgers: `docs/build/PROGRESS_PLANS.md` (plans), `PROGRESS_FEES.md` (fees), `PROGRESS_AUDIT.md` (fixes of 22 December).

# The workstation launch of November 2026 (kept as written, runs 12 to 18)

Free Launch Mode of that time: every feature free, billing off. Exact flag changes, times and
rollbacks: `docs/build/PROGRESS.md` → "Launch log". Where a line below differs from the table
above, the table is right.

## Legal pages

| Page | Status |
|---|---|
| Privacy Policy `/privacy-policy` + `/privacy-policy/bn` | live (updated 2026-11-25, run 12) |
| Account deletion `/account-deletion` + `/account-deletion/bn` | live |
| Terms of Service `/terms` + `/terms/bn` | **draft, pending legal review** — written 2026-11-25 (launch run 13 D3) from what the product does (Free Launch Mode, the seller owns their data, courier accounts are the seller's, no guarantee of courier delivery). Linked from the site footer, the sign-up form, the sign-in footer, the legal pages and the workspace menu. Not reviewed by a lawyer: have it reviewed, then change this row to live. |

## Live for every shop

| Feature | Flag (scope) | Since | What the seller does |
|---|---|---|---|
| Steadfast, Pathao, RedX booking + status + COD | `steadfast_enabled`, `pathao_enabled`, `redx_enabled` (global) | 2026-10-01 (V3) | connects their own courier account |
| First-party usage milestones (funnel) | `product_events_enabled` (global) | 2026-11-25 01:00 | nothing (no customer data) |
| Delivery charges by zone + default courier | `delivery_rules_enabled` (global) | 2026-11-25 01:32 | Settings → Delivery rules; nothing changes until saved |
| Invoice + 4×6 label print (Bangla, barcode) | `order_documents_enabled` (global) | 2026-11-25 02:03 | Print invoice / Print label |
| SMS order updates through Alpha SMS | `alpha_sms_enabled` (global platform switch) | 2026-11-25 01:48 | turns SMS on in Messaging → Channels (default off) |
| Paste / share / Auto order detect into drafts | `intake_device_enabled` (global) | 2026-11-25 11:17 | links a phone (Android 3.1) and grants Notification access; paste on the web works now |
| Browser extension pairing + capture | `extension_enabled` (global, needs intake) | 2026-11-25 11:28 | installs the extension once the Chrome Web Store approves it (unpacked for testing) |
| Confirmation call queue | `confirmation_engine_enabled` (global) | 2026-11-25 ~11:40 | picks "Confirm & call customer" per order; calls from their own phone (no automatic calls or SMS) |
| SMS confirm link (after an unanswered call the customer gets a link to Confirm / Cancel) | `confirmation_sms_link_enabled` (global) + the shop's own switch | 2026-11-26 01:03 (run 14) | turns it on in Settings → SMS (default off; every link is an SMS from the SMS balance); nothing is sent during quiet hours |
| Smart alerts (daily scan 09:30 + 15:30) | no flag; first full scan 2026-11-26 09:30 in quiet mode (`SMART_ALERTS_PUSH_FROM`) | 2026-11-26 | nothing; alerts are in the notification centre. **Push delivered since 2026-11-26 ~14:50** (run 16, new FCM key). A push that arrives while the app is open is not shown yet: the handler (PR #68) ships with Android 3.1.0+314 |
| Customer contact number (Settings → SMS, owner or manager) | no flag; used only where `sms_call_line_enabled` / `voice_routing_enabled` are on | 2026-11-29 12:08 (run 18, PR #70) | sets the number customers should call; default the pickup phone |

## Seller opt-in, switched on per shop on request

| Feature | Flag | Why not global |
|---|---|---|
| "Call: <shop number>" line in the confirm-link and order-update SMS | `sms_call_line_enabled` — **test shop "Launch Test 2511" only** (2026-11-29 12:27, run 18) | first check on the operator's test phone: link SMS arrived with the Call line, 1 segment (run 18). Turn on for more shops once they have set their customer contact number |
| Callback SMS after the customer presses 3 | `callback_sms_enabled` — **test shop only** (2026-11-29 12:27, run 18) | needs voice confirmation calls, which are not live: nothing is sent yet |

## Not live, and why

| Feature | Why | Next step |
|---|---|---|
| Autopilot | no courier has `live_verification` yet; G4 pilot | first real Steadfast parcel with a poller status (ledger WATCH item) |
| Voice confirmation calls | no voice provider contract | provider docs (`docs/providers/voice/`) |
| Callback SMS after press 3 (`callback_sms_enabled`) | off for every shop except the test shop (run 18); press 3 needs voice calls first, so nothing is sent | turn on per shop once voice calls run (needs the shop's SMS on + allowance) |
| Call routing: press 3 → shop, inbound calls to a platform number (`voice_routing_enabled`) | off; no provider has verified `call_transfer` / `inbound_calls` | the provider must answer call transfer, the inbound webhook and a hotline / masked number + price (`docs/providers/voice/README.md` §9–11) |
| AI order parser | holdout has 8 messages (< 30 needed) | add 30–50 masked real messages, run the live eval |
| Meta official path (Messenger / WhatsApp API) | Meta App Review | G6 |
| BD Courier risk lookup | BD Courier's written OK + policy text | email support@bdcourier.com |
| Carrybee | no live credentials checked | sandbox → production check (runbook `COURIER_CARRYBEE.md`) |
| Referrals | off in Free Launch Mode | after Free Launch |
| Shopify / WooCommerce / website | launch gate | later |
| Reconciliation auto-match | shadow mode only; no real statements yet | real payout statements |
| iPhone app | skipped for now (operator) | — |

## Known limits (tell sellers)

- **Steadfast has no webhook:** parcel status is polled about every 10 minutes.
- **Steadfast bookings cannot be cancelled through the API:** cancel in the Steadfast panel; the next poll brings it back.
- **Saving an order never books a courier;** booking needs the seller's tap unless the seller turns on the Automation recipe "Order confirmed → book courier → send update" (or "Customer confirmed → book courier → send tracking") or Autopilot (not live yet). Both are the seller's own opt-in.
- **Zone delivery charges** are added only to orders made from a chat message (paste, share, phone, extension); a COD the customer stated in chat is never replaced (a mismatch is flagged). The web's **Orders → Paste** box does not add it yet: the seller types the delivery charge (COD then follows). The extension's quick-order page keeps it since run 18 (PR #71).
- **Call queue and "Confirm & call customer"** are on the phone app only; the web shows the order but has no queue.
- **Quiet hours** 21:00–09:00 (per shop, Settings → Delivery rules): no confirmation SMS is sent, and "call now" asks for an override (audited).
- **SMS cost:** Alpha SMS returns no price per message; segments are estimated and recorded, money is the portal balance.
- **Shop number in SMS** (`sms_call_line_enabled`, off until switched on): the confirm link and order-update SMS end with "Call: <customer contact number>" (Settings → SMS, owner or manager; default the pickup phone) only when the whole SMS stays one GSM segment; a Bangla shop name or a long text leaves it out.
- **Auto order detect** needs the Android 3.1 app, build 3.1.0+314 (closed testing first; the run 14 AAB 3.1.0+313 must **not** be uploaded: it crashes on start) and reads only the chat apps the seller turns on; nothing leaves the phone before the seller taps Create.
- **Chrome extension** works only after Chrome Web Store approval (or unpacked for testing).
- **Email** (Resend) is not configured: no business emails are sent. **Backend Sentry** is off (no DSN); the Android build sends crash reports only if built with a DSN.
