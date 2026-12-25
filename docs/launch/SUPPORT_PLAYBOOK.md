# Support playbook — the 11 most likely seller problems (launch, 2026-11)

Admin API: `https://api.ecomsbd.com/v1/admin/…`, header `X-Admin-Token: <token>` (never paste it in a
ticket). Phones in admin answers are masked; `admin.pii_reveal` is audited. Every flag change goes
through `POST /v1/admin/repairs/disable_provider_capability` with a reason:

```json
{"reason": "support: <ticket> <why>", "tenant_id": "<shop id or null for global>",
 "idempotency_key": "<unique>", "params": {"flag": "<flag>", "enabled": false}}
```

A tenant row overrides the global one, so switching a feature off for one shop leaves everyone else as
they are. First step for every ticket: find the shop.

```
GET /v1/admin/tenants?q=<shop name or owner email>      (slow: ~35 s, use a long timeout)
GET /v1/admin/tenants/{tenant_id}                       (masked summary)
GET /v1/admin/flags?tenant_id={tenant_id}               (what is on for this shop right now)
GET /v1/admin/ops/audit?tenant_id={tenant_id}           (who changed what)
GET /v1/admin/tenants/{tenant_id}/support-bundle        (one export for a hard case)
```

| # | Seller says | Check | Fix / flag to turn off |
|---|---|---|---|
| 1 | "Steadfast connect fails" | `GET /v1/admin/ops/provider-health` (steadfast row; a refused key is on that shop's own row, `?tenant_id=`, never the platform `*` row that every shop's Autopilot reads); bundle → courier account `last_validation_result` | Wrong key/secret → seller re-copies from the Steadfast panel. Provider outage → `refresh_provider_health` repair; if bookings fail for everyone: `steadfast_enabled` off globally (manual courier still works) |
| 2 | "Parcel status not updating" | Steadfast has no webhook: the poller runs every ~10 min. Worker logs `poll_courier_statuses` (`errors`), bundle → consignment `last_polled_at` + courier account `status`. The poller only asks for shops whose account is `CONNECTED`: after 3 failed daily key checks the account becomes `NEEDS_RECONNECT` and that shop's parcels stop being polled (no error in the logs, `checked` stays 0) | Wait one cycle; if `errors` > 0 for that shop → `refresh_provider_health`; account `NEEDS_RECONNECT` → the seller pastes the current API key + secret from the Steadfast panel (Settings → Courier accounts → Reconnect); the next poll picks up every overdue parcel by itself, no repair needed |
| 3 | "Booked by mistake, cancel it" | Steadfast cancel is not in the API (manifest `cancel: false`) | Seller cancels in the Steadfast panel; the next poll brings the status back |
| 4 | "COD is wrong / delivery charge added twice" | `GET /v1/shop/delivery-rules` as the seller (or bundle): zone charges; the draft's `cod_source` (`CATALOG` / `CHAT` / `CHAT_MISMATCH`) | Seller edits the COD before saving, or fixes the zone charges. Wide problem: `delivery_rules_enabled` off for that shop |
| 5 | "Auto order detect shows nothing" | `GET /v1/admin/flags?tenant_id=` (`intake_device_enabled`); bundle → device link `listener_state` (`NO_PERMISSION` = Notification access off) and last heartbeat; `GET /v1/admin/intake-rules` (active version) | Seller turns Notification access on / picks the chat app in Settings → Auto order detect. Bad detection everywhere → activate the previous rules version (`POST /v1/admin/intake-rules/{version}/activate`); last resort `intake_device_enabled` off |
| 6 | "Too many / wrong order alerts" | Rule set version; seller's chosen apps | Seller uses "Ei sender ke ar na" / turns an app off; rule fix = a new rules version (no app release) |
| 7 | "Call queue empty / order not in it" | The order was created with **Confirm & call customer**? `GET /v1/orders/{id}/confirmation` as the seller; quiet hours 21:00–09:00 | Orders made with plain Create do not enter the queue (by design). Engine misbehaving: `confirmation_engine_enabled` off for the shop (orders stay plain orders) |
| 8 | "Customer got an SMS they did not want" / "SMS not arriving" | `GET /v1/admin/sms/providers` (account, health); shop flags `confirmation_sms_link_enabled`; messaging channel SMS on? Attempts: outcome `SENT` / `FAILED` / `UNKNOWN` | Per shop: `confirmation_sms_link_enabled` off, seller switches SMS off in Messaging → Channels. Gateway problem for all: `alpha_sms_enabled` off globally (links and SMS updates stop; nothing else changes). UNKNOWN is never re-sent automatically |
| 9 | "Invoice / label prints wrong" | Reproduce with `GET /v1/orders/{id}/documents/label?size=4x6` as the seller; Bangla needs the embedded Noto Sans Bengali (print from the browser's dialog, scale 100 %) | Printer margins → seller's print dialog. Broken template → `order_documents_enabled` off for the shop |
| 10 | "Extension won't link / capture fails" | `GET /v1/admin/flags?tenant_id=` (`extension_enabled` and `intake_device_enabled`, both needed); code expires in 10 min; claim limit per IP | New code from Settings → Browser extension; unlink + relink. Wide problem: `extension_enabled` off |
| 11 | "Courier says no / can't book, but my key is right" | `GET /v1/admin/courier-accounts?reason=CREATE_NOT_PERMITTED` (support role): shop, courier, `since`, `book_again_allowed`, `order_id`. Means the courier accepted the saved key on a safe read (Steadfast `get_balance`) and refused the create. Account stays `CONNECTED` with the key saved; it is **not** a bad key (a bad key is `INVALID_COURIER_CREDENTIALS` → `NEEDS_RECONNECT`). `COURIER_CHECK_UNAVAILABLE` on a booking = the courier did not answer the re-check: nothing to fix, book again later | Nothing to change on our side, and no automatic retry exists. Send the seller the message below. Clears by itself when the next booking for that courier succeeds; until then new bookings with that courier wait for **Check again**, and Autopilot + the "confirmed → book" recipe skip it (`CREATE_NOT_PERMITTED`), leaving orders for the seller |

Message for row 11 (replace `<Courier>`):

> EN: <Courier> accepts your API key, but it refused to create parcels for your account, so nothing was
> booked. Please open the API page of your <Courier> merchant panel (or ask <Courier> support) and make
> sure order creation through the API is allowed for this account. Then open Couriers in ecomsbd, press
> **Check again**, and book the order again. You don't need a new key.
>
> BN: আপনার API key <Courier> গ্রহণ করে, কিন্তু আপনার অ্যাকাউন্টে পার্সেল তৈরি করতে দেয়নি, তাই কিছু বুক
> হয়নি। <Courier> মার্চেন্ট প্যানেলের API পেজে (বা <Courier> সাপোর্টে) দেখুন এই অ্যাকাউন্টে API দিয়ে অর্ডার
> তৈরির অনুমতি আছে কিনা। তারপর ecomsbd-এর কুরিয়ার পেজে **আবার যাচাই করুন** চেপে অর্ডারটি আবার বুক করুন।
> নতুন key লাগবে না।

## Someone wants a review removed

1. **Staff never remove a review because the rating is low or the two sides disagree.** Tell the person
   they can answer it once: open the review and press **Reply** (300 characters, final, 30 days).
2. If it is abusive, shows private information, is fake or is about another deal, the **reviewed side**
   presses **Report** on the review. Nobody else can, and only once. Support does not report for them.
3. Staff panel → **Listings, briefs, reviews** → "Reviews reported":
   - **Keep it**: nothing changes for readers; the report is closed.
   - **Hide the text**: the words are the problem, the experience is real. Stars and tags still count.
   - **Remove it**: fake, or about another deal. It counts nowhere: the average, the bars and the count
     change at once, and both sides see that it was removed.
   - Every decision needs a written reason and is audited. **Show it again** undoes it.
4. The author cannot edit or delete a review, and support cannot do it for them.

> EN: We read your report and decided. We remove a review only when it is abusive, shows private
> information, is fake or is about another deal; a low rating is not a reason. You can still reply once,
> and everyone who reads the review reads your reply.
>
> BN: আপনার রিপোর্ট পড়ে আমরা সিদ্ধান্ত নিয়েছি। রিভিউ অপমানজনক হলে, ব্যক্তিগত তথ্য থাকলে, ভুয়া হলে বা অন্য কাজের হলেই
> শুধু আমরা তা সরাই; কম রেটিং রিভিউ সরানোর কারণ নয়। আপনি একবার উত্তর দিতে পারেন, যাঁরা রিভিউ পড়েন, তাঁরা উত্তরও পড়েন।

Queues to look at daily: `GET /v1/admin/ops/counts` (outbox / notification / webhook failures),
`GET /v1/admin/ops/webhooks`, `GET /v1/admin/support-cases`. Repairs list: `GET /v1/admin/repairs`
(`retry_outbox_event`, `retry_notification`, `refresh_provider_health`, `revoke_courier_credential`, …).

## Open cases

- **Steadfast parcel with no status since 2026-10-29** (found run 12, cause found run 13, 2026-11-25).
  Shop `01a18256-…`, consignment `01a1825d-…` (Steadfast id `•••••553`), booked 2026-10-28 11:55 UTC,
  still `BOOKED` / raw `in_review` from the booking answer. Cause: the **seller's Steadfast key**. It
  passed the connect check at 11:50 and booked at 11:55. From 12:12 Steadfast rejected it on every call:
  payments 29×, status lookup 11×, the daily key check 3×. The account went `CONNECTED` →
  `NEEDS_RECONNECT` on 2026-10-29 17:25 UTC, so the poller skips the shop (by design, table row 2).
  It is not our code: the same worker validates other shops' keys (382 successes, the last
  2026-11-25 05:25 UTC). Nothing was changed. To do: contact the seller and ask them to reconnect Steadfast
  with the current key + secret, and whether the parcel shipped. After the reconnect, check
  `last_polled_at` moves on the next run. This is the only non-terminal provider parcel with no check in 24 h.
  The other two are `manual` parcels, which are never polled.
- **Two courier accounts already in `NEEDS_RECONNECT`** (run 13 D2, 2026-11-25). The Steadfast one above
  and a Pathao account of shop `01a196e1-…` (since 2026-11-01 12:39 UTC). Neither seller was ever told:
  the daily alert scan times out before it reaches them (draft PR #59). From PR #57 a seller gets **one
  push** the moment an account enters `NEEDS_RECONNECT`, and the Couriers page (web + phone) shows a red
  banner with Reconnect. These two entered the state before that, so they get the banner but no push:
  contact both sellers and ask them to reconnect with a fresh API key + secret from the courier panel.

Escalate (operator): anything about money moving (ledger, payouts, reconciliation reversals), a
cross-shop data report, a provider-wide outage longer than an hour, or a request to switch a feature
on for one shop (SMS confirm link is per shop on request).
