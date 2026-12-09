# Runbook: `metrics_integrity` (V6 WP-H3.3)

Hourly (minute 26, timeout 5 min). The deterministic view-integrity rules on posts with
new readings: `VIEW_SPIKE` (holds part of the money and puts the hire UNDER_REVIEW),
`ENGAGEMENT_ANOMALY`, `REGION_MISMATCH` (idle: no platform gives an audience breakdown
yet). A rule without the creator's baseline (≥ 3 / ≥ 5 own videos) stays silent.
Support decides flags at `/v1/admin/hire-metrics/flags` (audited).

## Detection
Worker log with the flags raised; the admin queue growing.

## Containment
A flag only holds money; it never moves it (V6 invariant 8). Clearing a flag releases
the hold at the next settlement step.

## Flag
None (rules decide nothing about amounts).

## Recovery
One flag per code and post: a re-run raises nothing twice.

## Verification
The admin queue is empty or each open flag is younger than a day.
