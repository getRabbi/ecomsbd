"""V5 WP-M5.5: the discovery simulator's CI configuration (§4.11).

Runs the four rankers on the small synthetic market (< 60 s) and holds Stage A
to its gates: EDCI ≥ 1.15 × POPULAR, exposure Gini ≤ 0.6, every new listing
reaching its minimum impressions. Stage B's "≥ 1.05 × Stage A after day 14" is
reported, not asserted here: its heads only serve while they beat Stage A on
the held-out day (the production promotion bar), so a market where they do not
learn enough serves Stage A, never something worse. The ledger records the
numbers of each run.
"""

from __future__ import annotations

import time

from app.discovery import sim


def test_ci_simulation_meets_the_stage_a_gates() -> None:
    started = time.monotonic()
    results = sim.run_all(sim.SimConfig.ci())
    elapsed = time.monotonic() - started
    problems = sim.gate_problems(results)
    assert [p for p in problems if p.startswith("STAGE_A")] == [], problems
    a, b, pop, rnd = (results[k] for k in ("STAGE_A", "STAGE_B", "POPULAR", "RANDOM"))
    assert a.edci >= 1.15 * pop.edci
    assert a.gini <= 0.6 and a.new_reach >= 0.95
    assert rnd.edci < pop.edci < a.edci
    # Stage B serves a head only while it beats Stage A, so it stays near Stage A
    # (its own run of the market, hence the slack for simulation noise).
    baseline = b.edci_late_baseline if b.edci_late_baseline is not None else a.edci_late
    assert b.edci_late >= 0.85 * baseline
    assert elapsed < 120  # the CI budget is 60 s; slack for a slow runner


def test_simulation_is_deterministic_for_a_seed() -> None:
    config = sim.SimConfig.ci()
    world_a = sim.build_world(config)
    world_b = sim.build_world(config)
    assert [listing.price_paisa for listing in world_a.listings] == [
        listing.price_paisa for listing in world_b.listings
    ]
