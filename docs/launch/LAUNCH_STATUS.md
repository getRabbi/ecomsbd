# Launch status — what is live (written 2026-11-25, launch run 12; updated 2026-11-30, run 19)

Production: API `https://api.ecomsbd.com` (alias `https://api.scalemyprints.com`), web
`https://app.ecomsbd.com` + `https://ecomsbd.com`, database migration `a48001`. Free Launch Mode:
every feature free, billing off. Exact flag changes, times and rollbacks: `docs/build/PROGRESS.md`
→ "Launch log".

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
| Settings → Features: the shop's own switches (Automatic confirmation call, AI order reading, Fraud check with my BD Courier key, SMS confirm link, Shop number in SMS, Callback SMS; Autopilot shown) | no flag; each switch is visible only while its platform flag is on | 2026-11-30 11:58 (run 19, PR #78; web 12:23) | everything is **off until the owner or a manager turns it on**: a global flag only shows the switch; nothing calls, SMSes or spends before that |
| Send feedback ("Feedback pathan": text + optional screenshot, app version + screen attached) | no flag | 2026-11-30 12:12 (run 19, PR #79; web account menu 12:23; phone Settings → Send feedback in the next Android build) | sends it; the team sees it in `GET /v1/admin/feedback`; one push to the operator once `FEEDBACK_NOTIFY_TENANT_ID` is set |

## Seller opt-in, switched on per shop on request

| Feature | Flag | Why not global |
|---|---|---|
| "Call: <shop number>" line in the confirm-link and order-update SMS | `sms_call_line_enabled` — **test shop "Launch Test 2511" only** (2026-11-29 12:27, run 18) + since run 19 the shop's own switch "Shop number in SMS" (test shop switched on 2026-11-30 11:59) | first check on the operator's test phone: link SMS arrived with the Call line, 1 segment (run 18). Turn on for more shops once they have set their customer contact number |
| Callback SMS after the customer presses 3 | `callback_sms_enabled` — **test shop only** (2026-11-29 12:27, run 18) + the shop's own switch "Callback SMS" (test shop on 2026-11-30 11:59) | needs voice confirmation calls, which are not live: nothing is sent yet |

## Not live, and why

| Feature | Why | Next step |
|---|---|---|
| Autopilot | no courier is live-verified yet; G4 pilot. Since run 19 the worker records it **in the database** (`courier_live_verified:<provider>` row in `feature_flags`, evidence = order + status + time) the first time any shop's real booking gets a polled status — no deploy needed; the gate reads that row or the manifest. Needs 5 confirmed orders (`AUTOPILOT_MIN_CONFIRMED_ORDERS`, was 20); at most 20 a day per shop (`AUTOPILOT_DAILY_SHOP_CAP`) | first real parcel with a poller status |
| Voice confirmation calls (Twilio + Google TTS intro) | built and deployed (run 19: Twilio adapter PR #76, `docs/providers/voice/twilio/CONTRACT.md`; Google TTS PR #77, `docs/providers/tts/google/CONTRACT.md`), **off**: no keys yet (`VOICE_TRANSPORT=disabled`) | operator adds `VOICE_TRANSPORT=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_CALLER_ID`, `TTS_PROVIDER=google`, `GOOGLE_TTS_CREDENTIALS_JSON`; then the run 19 Part 5 live smoke on the test shop |
| Callback SMS after press 3 (`callback_sms_enabled`) | off for every shop except the test shop (run 18); press 3 needs voice calls first, so nothing is sent | turn on per shop once voice calls run (needs the shop's SMS on + allowance) |
| Call routing: press 3 → shop (`voice_routing_enabled`) | off. Twilio verifies `call_transfer` (press 3 → `<Dial callerId=verified>` the shop's customer contact number); `inbound_calls` is **false** (verified caller ID only, no Twilio number), so inbound calls are never routed | voice calls live first (above) |
| AI order parser ("AI order reading" switch) | holdout has 8 messages (< 30 needed); no `AI_PARSE_API_KEY` / `AI_PARSE_MODEL` in production | key + model, then 30–50 masked real messages and the live eval. Limits (run 19): 2000 model calls a day for all shops (`AI_PARSE_DAILY_GLOBAL_CAP`), 300 a month per shop in Free Launch Mode (`AI_PARSE_MONTHLY_SHOP_CAP`); past either the rules read the order and the seller sees "limit reached" |
| Meta official path (Messenger / WhatsApp API) | Meta App Review | G6 |
| BD Courier risk lookup | BD Courier's written OK + policy text | email support@bdcourier.com |
| Carrybee | no live credentials checked | sandbox → production check (runbook `COURIER_CARRYBEE.md`) |
| Manual payments, referrals | billing is off in Free Launch Mode | after Free Launch |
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
- **Global limits (run 19, server-side):** confirmation calls 300 a day for all shops and 30 a day per shop (Free Launch Mode); AI order reading 2000 a day for all shops and 300 a month per shop; Autopilot 20 orders a day per shop. Past a limit the manual path keeps working and the seller is told why.
- **Call intro:** a shop's call intro is made by Google TTS (`bn-IN-Wavenet-A`, Google has no `bn-BD` voice) once calls are switched on; the seller listens and turns it on on the **web** (Settings → Confirmation call voice; the phone has no player). A rename makes a new one.
- **Call cost:** Twilio reports the price only after the call (fetched 1, 5 and 30 minutes later), in USD; it is stored in taka at `VOICE_COST_BDT_PER_USD` (124.35, Bangladesh Bank 2026-11-08).
- **Shop number in SMS** (`sms_call_line_enabled`, off until switched on): the confirm link and order-update SMS end with "Call: <customer contact number>" (Settings → SMS, owner or manager; default the pickup phone) only when the whole SMS stays one GSM segment; a Bangla shop name or a long text leaves it out.
- **Auto order detect** needs the Android 3.1 app, build 3.1.0+314 (closed testing first; the run 14 AAB 3.1.0+313 must **not** be uploaded: it crashes on start) and reads only the chat apps the seller turns on; nothing leaves the phone before the seller taps Create.
- **Chrome extension** works only after Chrome Web Store approval (or unpacked for testing).
- **Email** (Resend) is not configured: no business emails are sent. **Backend Sentry** is off (no DSN); the Android build sends crash reports only if built with a DSN.
