# Free launch mode: retired

Since the fees program (P3, 2026-12) `FREE_LAUNCH_MODE` does nothing. The API logs one line at
boot when it is set. Remove it from the environment whenever convenient, together with
`RISK_CHECKS_DAILY_SAFETY_LIMIT`, `AI_PARSE_MONTHLY_SHOP_CAP`, `MARKET_AI_MONTHLY_SHOP_CAP`,
`PLAN_PRICE_OVERRIDES` and `PLAN_ENTITLEMENT_OVERRIDES`, which are gone too.

What replaced it:

- Every workspace has the whole workstation. The plan codes `free`, `starter` and `pro` stay
  (subscriptions, counters and installed apps carry them) and all mean the same, at price 0:
  `backend/app/entitlements/catalog.py`.
- The only ceilings are in the Pricing Book: risk checks a day, AI order reading and AI helpers a
  month (`fair_use`), and free SMS and automatic calls a month (`benefits`).
- SMS and calls are metered only under a version with `benefits.metered` on. Until then they are
  free, within the daily caps `VOICE_DAILY_SHOP_CAP` and `VOICE_DAILY_GLOBAL_CAP`, which always
  apply. Turning metering on counts as a change for the worse: 7 days' notice.
- Metered, a message or call is paid by the month's benefit, then the ad bonus, promotion grants
  and the oldest pack (`backend/app/credits`).
- Nothing sells a plan: `/billing/channel`, `/billing/web/checkout` and
  `/billing/manual-payments*` still answer installed apps, and always say no. Packs are at
  `GET /v1/billing/packs`.
- `GET /v1/billing/entitlements` still sends `free_launch_mode: true` and
  `effective_access: "full_access"`, so installed apps keep showing everything as open.
