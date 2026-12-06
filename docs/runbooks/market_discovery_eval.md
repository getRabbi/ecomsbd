# Runbook: `discovery_eval` (V5 WP-M5.6)

Daily at 04:00 BDT (`cron(hour=22)` UTC, timeout 20 min). Scores every SHADOW,
INTERLEAVE and ACTIVE head on yesterday's samples (NE or Poisson deviance,
AUC, calibration, Stage A's numbers and the reference's), then:
- **SHADOW → INTERLEAVE** after 7 days if ≥ 1% better than the reference on
  ≥ 5 of 7 days and calibration within [0.9, 1.1];
- **INTERLEAVE → ACTIVE** when takes on interleaved feeds win a one-sided sign
  test (p < 0.05); → **REJECTED** when they lose significantly; after 14 days
  without a decision it waits for operator approval (`awaiting_approval`);
- **ACTIVE → ROLLED_BACK** if NE is > 2% worse than Stage A on 2 consecutive
  days or calibration leaves [0.8, 1.25]. Stage A serves that head at once.

## Detection
- Worker log `discovery eval` (`scored`, `moves`).
- ERROR `discovery learned head rolled back to Stage A` (Sentry, the ops alert).
- `awaiting_approval: true` in a model's metrics.

## Containment
- Turn `market_learned_ranker_enabled` off: every head stops serving, Stage A
  serves all requests. No restart needed.
- Roll one head back by hand: `POST /v1/admin/market/discovery/models/{id}/move`
  `{"to": "ROLLED_BACK", "reason": "…"}` (audited).

## Flag
`market_learned_ranker_enabled` (default off).

## Recovery
Approve a low-traffic INTERLEAVE head after reading its daily metrics:
`POST …/models/{id}/move {"to": "ACTIVE", "reason": "14 days, no loss"}`.

## Verification
At most one ACTIVE and one INTERLEAVE row per head; `metrics.daily` has a new
entry each day for every live head.
