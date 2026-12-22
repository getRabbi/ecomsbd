# The free workstation

Every shop has the whole workstation, free. ecomsbd earns from the fee on creator deals and,
since the plans program (2026-12-22, `docs/build/PROGRESS_PLANS.md`), from optional plans and
SMS / call top-ups. **Plans only lower the ad fee and add SMS, calls and AI readings**: Free
(15 % from its scheduled date, 10 % until then), Growth (৳499 a month, 7 %) and Pro (৳1,499,
5 %). The numbers are in the Pricing Book (`docs/PRICING_BOOK.md`).

## What a shop sees

- **Web** `/workstation`, **phone** Menu → "SMS, calls and offers". `/plans`, `/pricing`,
  `/subscription` and `/upgrade` lead there.
- What is free without a limit; **Plans** (three cards, the shop's plan and its end, monthly or
  yearly, the Growth 7-day trial after a phone check, and a calculator that starts at the shop's
  last 30 days of deals, or ৳10,000 as an example); **credit** per source (plan, ad bonus, grants,
  bought) with "about N days left"; the shop's offers and codes; and the packs (`#top-up`). Plans,
  packs and codes need `billing.manage` (the owner).
- Before the Free 15 % date, seller home, the Workstation page and the deal fee say "From {date}
  the Free fee is 15 % — Growth keeps it at 7 %". A deal's fee adds "On Growth this deal's fee
  would be ৳X (save ৳Y)" when that saves.
- Paying for a plan: web and direct APK, bKash or Nagad with a TrxID (checked by an operator; the
  plan runs to the paid end with 3 days of grace and does not renew by itself). Google Play build:
  Play subscriptions when they are live, until then "Subscribe on web" with no link.
- While SMS and calls are free, the page says so and names what each month would start with later.
  No pack is sold then.
- **Top up** is on every limit error (402 with `entitlement: sms_segments_monthly` or
  `voice_calls_monthly`, and `top_up: true`), the SMS campaign composer, the auto-call settings,
  a campaign paused for no credit ("Out of SMS — top up to continue") and the low-balance notice
  (at 20 % and at 0). It opens the page on the packs.

## The rules

- The plan codes are `free`, `starter` (shown as Growth) and `pro`. A plan changes only the fee,
  SMS, calls, AI readings and priority support (`plans` in the Pricing Book); everything else in
  `backend/app/entitlements/catalog.py` is the same on every plan.
- The only ceilings are in the Pricing Book (`docs/PRICING_BOOK.md`): risk checks a day, AI order
  reading and AI helpers a month (`fair_use`), and free SMS and automatic calls a month
  (`benefits`).
- SMS and calls are metered only under a version with `benefits.metered` on. Until then they are
  free within the daily caps `VOICE_DAILY_SHOP_CAP` and `VOICE_DAILY_GLOBAL_CAP`, which always
  apply. Turning metering on counts as a change for the worse: 7 days' notice.
- Metered, a message or call is paid by the plan's month, then the ad bonus, grants (admin and
  promotion), then bought packs, oldest first (`backend/app/credits`, `GET /v1/billing/credits`). The ad bonus is worked out on the first days of a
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
