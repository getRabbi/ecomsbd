# ADR 0008 — ML ranks, rules move money; free-tier budgets

Status: Accepted · 2026-12-03 · V5 WP-M0.1

## Context

The V5 marketplace has two kinds of decisions. Some only change **what people see**:
which listings a creator is shown, which creators a seller is invited to look at,
which notification goes first. Others change **money**: whether a commission is
earned, held, released or paid, and how much. A model that is wrong about the first
kind costs a little attention; a model that is wrong about the second kind pays the
wrong person, and nobody can explain why.

The platform also runs on free tiers (V5 §1.7): 0.2 shared vCPU and 512 MB per
Northflank service, a 500 MB Supabase database that turns read-only above its limit,
15 session-pooler clients, 10,000 Cloudflare Workers AI neurons a day. A
recommendation system that logs every impression or loads every listing into memory
would take the core order product down with it.

## Decision

**ML ranks, rules decide money** (V5 locked decisions M8–M10).

1. No model output changes a commission state, a hold or an amount. Commission
   amounts come only from `commissions.engine.compute()` with the contract's frozen
   terms. Integrity rules (V5 §3.10) are deterministic, explainable and store a
   reason code; a statistical test may raise a hold only through such a rule.
2. **The ranker is a port with versioned models.** Stage A is a Bayesian, explainable
   baseline that needs no training data and is always available. A learned model
   moves `TRAINING → SHADOW → INTERLEAVE → ACTIVE` on measured gates (V5 §4.5), and
   one flag (`market_learned_ranker_enabled`) rolls back to Stage A; the training job
   flips it off by itself when the active model degrades.
3. **Served lists are auditable.** Every discovery response carries a
   `model_version`; sampled impressions record position and propensity.
4. **The objective is delivered value** (creator earnings × seller contribution),
   never time spent or clicks alone (M11).
5. **Free-tier budgets are requirements**, tested like behaviour (M10, V5 §1.7):
   - jobs stay under `DISCOVERY_JOB_MAX_RSS_MB` (200 MB), read in chunks of
     ≤ 5,000 rows, run ≤ 15 minutes and yield between chunks;
   - no raw impression rows in Postgres: counts are rolled up and only a sample
     (`DISCOVERY_NEG_SAMPLE_RATE`) is stored, pruned after
     `DISCOVERY_SAMPLE_RETENTION_DAYS`; a size guard alerts at 350 MB, cuts sampling
     at 400 MB and stops sample writes at 450 MB;
   - no new database engine or pool; jobs reuse the worker session and never hold a
     connection while computing;
   - every discovery Redis key has a TTL, total ≤ 300 MB;
   - embeddings stay inside `MARKET_EMBED_DAILY_NEURON_BUDGET` (8,000 of the 10,000
     free neurons) and fall back to category vectors when it is spent.

## Alternatives considered

**Let a fraud or quality model hold or claw back commissions.** Rejected: an
unexplainable hold on someone's earnings is a support and trust failure, and a
model's error rate becomes a money error rate.

**Start with a learned ranker.** Rejected: there is no training data at launch, and a
cold model is worse than a calibrated prior. Stage A ships first; Stage B earns its
place in shadow.

**Log every impression and train on the raw table.** Rejected: at 1,000 daily active
creators it would exhaust the free database within weeks. Rollups plus a propensity-
logged sample give unbiased training data at a bounded size.

**A hosted vector database or search service.** Rejected for launch: a new paid
dependency and a new failure mode. The vector index lives inside the existing stack
(V5 §4.7) with the same port, so a later move does not change callers.

## Consequences

- Money code never imports discovery code; reviewers reject any path from a model
  score to a commission transition.
- Each job WP includes budget checks (memory, time, rows written per run) in its
  definition of done (V5 §1.5 item 11).
- Turning the learned ranker off is always safe: Stage A serves every surface.
- Ranking quality is bounded by sampled data; that is the accepted cost of staying
  inside the free tiers.

## Migration / rollback

No schema change in this ADR. Discovery tables arrive in `a55001`. Rollback of a
model is the flag above; rollback of the whole engine is `market_enabled` off.
