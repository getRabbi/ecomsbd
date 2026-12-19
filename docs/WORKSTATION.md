# The free workstation

Every shop has the whole workstation, free. ecomsbd earns only from the fee on creator deals.
This replaced the plans and Free Launch Mode (fees program P3 and P6, 2026-12).

## What a shop sees

- **Web** `/workstation`, **phone** Menu → "SMS, calls and offers". `/plans`, `/pricing`,
  `/subscription` and `/upgrade` lead there.
- What is free without a limit, this month's SMS and calls, the shop's offers and codes, and the
  packs. Packs and codes need `billing.manage` (the owner).
- While SMS and calls are free, the page says so and names what each month would start with later.
  No pack is sold then.
- A limit error (402 with `entitlement: sms_segments_monthly` or `voice_calls_monthly`) links to
  the page. Nothing else asks for money.

## The rules

- The plan codes `free`, `starter` and `pro` stay (subscriptions, counters and installed apps
  carry them) and all mean the same, at price 0: `backend/app/entitlements/catalog.py`.
- The only ceilings are in the Pricing Book (`docs/PRICING_BOOK.md`): risk checks a day, AI order
  reading and AI helpers a month (`fair_use`), and free SMS and automatic calls a month
  (`benefits`).
- SMS and calls are metered only under a version with `benefits.metered` on. Until then they are
  free within the daily caps `VOICE_DAILY_SHOP_CAP` and `VOICE_DAILY_GLOBAL_CAP`, which always
  apply. Turning metering on counts as a change for the worse: 7 days' notice.
- Metered, a message or call is paid by the month's benefit, then the ad bonus, promotion grants
  and the oldest pack (`backend/app/credits`). The ad bonus is worked out on the first days of a
  month: `docs/runbooks/ad_bonus_monthly.md`.
- A pack lasts 90 days. Web and direct APK: bKash or Nagad with a TrxID, checked by an operator
  (`docs/runbooks/MANUAL_PAYMENTS.md`). Google Play build: Play only. The app sends the purchase
  token; the server asks Google, adds the credit once and consumes the purchase. The app never
  consumes or acknowledges it.
- A shop cannot connect its own SMS gateway or voice provider. Only WhatsApp goes through the
  shop's own connection, and it is never counted.

## For installed apps

- `/billing/channel`, `/billing/web/checkout` and `/billing/manual-payments*` still answer, and
  always say no. Packs are at `GET /v1/billing/packs`.
- `GET /v1/billing/entitlements` still sends `free_launch_mode: true` and
  `effective_access: "full_access"`, so older apps keep showing everything as open.
- `FREE_LAUNCH_MODE` does nothing; the API logs one line at boot when it is set. Remove it with
  `RISK_CHECKS_DAILY_SAFETY_LIMIT`, `AI_PARSE_MONTHLY_SHOP_CAP`, `MARKET_AI_MONTHLY_SHOP_CAP`,
  `PLAN_PRICE_OVERRIDES` and `PLAN_ENTITLEMENT_OVERRIDES`, which are gone too.
