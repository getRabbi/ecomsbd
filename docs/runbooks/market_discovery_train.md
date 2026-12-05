# Runbook: `discovery_train` (V5 WP-M5.6)

Daily at 03:00 BDT (`cron(hour=21)` UTC, timeout 20 min; budget 15 min,
200 MB). For each head (`open`, `take`, `sales`) with ≥ 2,000 positive labels
and ≥ 14 days of samples, trains a hashed linear model (AdaGrad, 2^18 buckets,
3 epochs) on days ≤ D−2 in keyset chunks of 5,000, validates on D−1, and
stores a `discovery_models` row: **SHADOW** when sane (calibration within
[0.8, 1.25]), **REJECTED** otherwise, with NE/AUC/calibration, Stage A's NE on
the same day, PSI of the top features and the keep rate. Training runs even
with `market_learned_ranker_enabled` off: SHADOW is never served.

## Detection
- Worker log `discovery training` with each head's status.
- Admin `GET /v1/admin/market/discovery/models`: new rows nightly once heads
  are ready; repeated REJECTED rows (look at `history[].reason`).

## Containment
- Nothing a trained head does reaches users until it is promoted
  (SHADOW → INTERLEAVE → ACTIVE). To stop training, pause the cron.

## Flag
`market_learned_ranker_enabled` gates **serving** only.

## Recovery
A failed night: the next night retrains from the same samples. Old SHADOW/
REJECTED rows can stay; they are small.

## Verification
The newest row per head has `trained_to` = D−2 and `metrics.train_rows` > 0.
