"""Staged HTTP load on the marketplace's hot paths (V5 WP-M7.1).

``python -m app.capacity.load --api URL [--web URL] --stages 2:30,5:60,10:60 ...``

Scenarios (``--scenarios``, comma-separated):

* ``feed`` — ``GET /v1/discovery/feed`` for each surface, as the creators in
  ``LOADTEST_CREATOR_TOKENS`` (comma-separated access tokens of test creators).
  The response's ``cached`` splits it into ``feed_hit`` and ``feed_miss``.
* ``public_api`` — the public network reads (``/v1/public/market/...``).
* ``public_pages`` — the same pages through the web Worker (``--web``).
* ``landing`` — ``POST /v1/public/market/landing-orders`` signed like the web
  route's (WP-M7.1 follow-up D3: the API refuses unsigned landing posts), with
  the honeypot filled: guard, rate limit and validation, nothing written. With
  ``--allow-writes`` it places real orders (fake ``017000000xx`` phones) in the
  listing's shop: a test shop on staging only.
* ``go`` — the signed ``POST /v1/public/market/go/{code}`` the web route makes.
  It records a click, so it needs ``--allow-writes`` (a test contract).

The public endpoints are rate-limited per visitor address (120/min reads,
60/min ``/go``, 5/hour landing). One machine is one address, so with
``LOADTEST_LINK_HMAC_KEY`` (the ``MARKET_LINK_HMAC_KEY`` of that environment)
every request carries a signed address from TEST-NET-3 (203.0.113.0/24),
the way the web Worker forwards a visitor; without it the 429s are counted
and reported, not hidden.

Production hosts (``*.ecomsbd.com``) are refused: the spec forbids touching
production data, and the Worker's free-plan requests are shared with the live
site. Targets (spec §4.12 and G-M2): feed p95 ≤ 400 ms on a miss and ≤ 80 ms on
a hit, ``/go`` p95 ≤ 400 ms; the other targets are this WP's (ledger).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import math
import os
import random
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

__all__ = [
    "PRODUCTION_SUFFIXES",
    "TARGETS_MS",
    "LoadConfig",
    "ProductionRefusedError",
    "Stage",
    "check_target",
    "parse_stages",
    "percentile",
    "run_load",
]

PRODUCTION_SUFFIXES = ("ecomsbd.com",)
#: p95 targets in milliseconds.
TARGETS_MS: dict[str, float] = {
    "feed_miss": 400,  # §4.12
    "feed_hit": 80,  # §4.12
    "go": 400,  # G-M2
    "public_api": 400,  # WP-M7.1: the cached read path, same as /go
    "public_pages": 1200,  # WP-M7.1: SSR + one API call on the Worker
    "landing": 1000,  # WP-M7.1: guard + Intake capture
}
WRITE_SCENARIOS = frozenset({"go"})
SCENARIOS = ("feed", "public_api", "public_pages", "landing", "go")
FEED_SURFACES = ("for_you", "trending", "new", "following")
USER_AGENT = "ecomsbd-loadtest/1 (WP-M7.1)"
TIMEOUT_SECONDS = 10.0


class ProductionRefusedError(RuntimeError):
    """A target host is production."""


@dataclass(frozen=True, slots=True)
class Stage:
    concurrency: int
    seconds: float


def parse_stages(text: str) -> list[Stage]:
    """``"2:30,5:60"`` → two stages (concurrency:seconds)."""
    stages = []
    for part in text.split(","):
        users, _, seconds = part.strip().partition(":")
        stage = Stage(int(users), float(seconds))
        if stage.concurrency < 1 or stage.seconds <= 0:
            raise ValueError(f"bad stage {part!r}")
        stages.append(stage)
    if not stages:
        raise ValueError("no stages")
    return stages


def refuse_production(*urls: str | None) -> None:
    for url in urls:
        if not url:
            continue
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
        if any(host == s or host.endswith("." + s) for s in PRODUCTION_SUFFIXES):
            raise ProductionRefusedError(
                f"{host} is production: load tests run on staging or a local API only"
            )


@dataclass(slots=True)
class LoadConfig:
    api: str
    web: str | None = None
    stages: list[Stage] = field(default_factory=lambda: [Stage(2, 10)])
    scenarios: tuple[str, ...] = ("public_api",)
    creator_tokens: list[str] = field(default_factory=list)
    listing_slug: str | None = None
    handle: str | None = None
    link_code: str | None = None
    hmac_key: str | None = None
    allow_writes: bool = False
    think_seconds: float = 0.0
    seed: int = 7

    def validate(self) -> None:
        refuse_production(self.api, self.web)
        unknown = set(self.scenarios) - set(SCENARIOS)
        if unknown:
            raise ValueError(f"unknown scenarios: {', '.join(sorted(unknown))}")
        if "feed" in self.scenarios and not self.creator_tokens:
            raise ValueError("feed needs LOADTEST_CREATOR_TOKENS")
        if "public_pages" in self.scenarios and not self.web:
            raise ValueError("public_pages needs --web")
        if {"landing", "go"} & set(self.scenarios) and not self.listing_slug:
            raise ValueError("landing and go need --listing")
        if "landing" in self.scenarios and not self.hmac_key:
            raise ValueError("landing is signed like the web route: needs LOADTEST_LINK_HMAC_KEY")
        if "go" in self.scenarios:
            if not self.allow_writes:
                raise ValueError("go records clicks: pass --allow-writes (test contract only)")
            if not (self.link_code and self.hmac_key):
                raise ValueError("go needs --code and LOADTEST_LINK_HMAC_KEY")


def _sign(key: str, message: str) -> str:
    timestamp = int(time.time())
    digest = hmac.new(key.encode(), f"{timestamp}.{message}".encode(), hashlib.sha256)
    return f"t={timestamp},v1={digest.hexdigest()}"


@dataclass(frozen=True, slots=True)
class Sample:
    scenario: str
    status: int  # 0: no response
    ms: float


@dataclass(slots=True)
class _Plan:
    """Which request each virtual user sends next."""

    config: LoadConfig
    rng: random.Random
    feed_turn: int = 0

    def address(self) -> str:
        return f"203.0.113.{self.rng.randint(1, 254)}"

    def signed_client(self) -> dict[str, str]:
        if not self.config.hmac_key:
            return {}
        address = self.address()
        return {
            "X-Market-Client-IP": address,
            "X-Market-Client-Signature": _sign(self.config.hmac_key, f"client.{address}"),
        }

    def request(self, scenario: str) -> tuple[str, str, str, dict[str, str], bytes | None]:
        """``(key, method, url, headers, body)``."""
        c = self.config
        api = c.api.rstrip("/")
        if scenario == "feed":
            token = c.creator_tokens[self.feed_turn % len(c.creator_tokens)]
            surface = FEED_SURFACES[(self.feed_turn // len(c.creator_tokens)) % len(FEED_SURFACES)]
            self.feed_turn += 1
            return (
                "feed",
                "GET",
                f"{api}/v1/discovery/feed?surface={surface}",
                {"Authorization": f"Bearer {token}"},
                None,
            )
        if scenario == "public_api":
            paths = ["/deals", "/categories", "/deals?sort=new"]
            if c.listing_slug:
                paths.append(f"/deals/{c.listing_slug}")
            if c.handle:
                paths.append(f"/creators/{c.handle}")
            path = self.rng.choice(paths)
            return (
                "public_api",
                "GET",
                f"{api}/v1/public/market{path}",
                self.signed_client(),
                None,
            )
        if scenario == "public_pages":
            web = (c.web or "").rstrip("/")
            pages = ["/deals", "/earn"]
            if c.listing_slug:
                pages.append(f"/deals/{c.listing_slug}")
            if c.handle:
                pages.append(f"/u/{c.handle}")
            return ("public_pages", "GET", web + self.rng.choice(pages), {}, None)
        if scenario == "landing":
            body: dict[str, Any] = {
                "listing_slug": c.listing_slug,
                "link_code": c.link_code,
                "name": "Load Test",
                "phone": f"017000000{self.rng.randint(10, 99)}",
                "address": "House 1, Road 2, Load Test Lane",
                "district": "Dhaka",
                "note": "WP-M7.1 load test",
            }
            if not c.allow_writes:
                body["hp"] = "loadtest"  # the honeypot: answered like a success, kept nowhere
            assert c.hmac_key  # noqa: S101 - validated
            # The web route's post: the visitor's address inside the signed body.
            raw_landing = json.dumps({**body, "ip": self.address()})
            headers = {
                "Content-Type": "application/json",
                "X-Market-Signature": _sign(c.hmac_key, f"landing.{raw_landing}"),
            }
            return (
                "landing",
                "POST",
                f"{api}/v1/public/market/landing-orders",
                headers,
                raw_landing.encode(),
            )
        # go
        assert c.link_code and c.hmac_key  # noqa: S101 - validated
        raw = json.dumps({"ip": self.address(), "ua": USER_AGENT, "referrer": None, "vid": None})
        return (
            "go",
            "POST",
            f"{api}/v1/public/market/go/{c.link_code}",
            {
                "Content-Type": "application/json",
                "X-Market-Signature": _sign(c.hmac_key, f"go.{c.link_code}.{raw}"),
            },
            raw.encode(),
        )


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile (``q`` in 0–100)."""
    if not values:
        return math.nan
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def _key_for(sample_key: str, response: httpx.Response | None) -> str:
    if sample_key != "feed" or response is None or response.status_code != 200:
        return sample_key
    try:
        cached = bool(response.json().get("cached"))
    except ValueError:
        return "feed_miss"
    return "feed_hit" if cached else "feed_miss"


async def _user(
    client: httpx.AsyncClient,
    plan: _Plan,
    scenarios: Sequence[str],
    deadline: float,
    out: list[Sample],
    think: float,
    offset: int,
) -> None:
    turn = offset
    while time.monotonic() < deadline:
        scenario = scenarios[turn % len(scenarios)]
        turn += 1
        key, method, url, headers, body = plan.request(scenario)
        started = time.perf_counter()
        response: httpx.Response | None = None
        try:
            response = await client.request(method, url, headers=headers, content=body)
            status = response.status_code
        except httpx.HTTPError:
            status = 0
        ms = (time.perf_counter() - started) * 1000
        out.append(Sample(_key_for(key, response), status, ms))
        if think:
            await asyncio.sleep(think)


def summarize(samples: Sequence[Sample], seconds: float) -> dict[str, dict[str, Any]]:
    by: dict[str, list[Sample]] = defaultdict(list)
    for sample in samples:
        by[sample.scenario].append(sample)
    summary: dict[str, dict[str, Any]] = {}
    for key, rows in sorted(by.items()):
        ok = [s.ms for s in rows if 200 <= s.status < 400]
        statuses: dict[str, int] = defaultdict(int)
        for s in rows:
            statuses[str(s.status)] += 1
        errors = sum(1 for s in rows if s.status == 0 or s.status >= 500)
        summary[key] = {
            "requests": len(rows),
            "rps": round(len(rows) / seconds, 2) if seconds else 0.0,
            "p50_ms": round(percentile(ok, 50), 1) if ok else None,
            "p95_ms": round(percentile(ok, 95), 1) if ok else None,
            "p99_ms": round(percentile(ok, 99), 1) if ok else None,
            "max_ms": round(max(ok), 1) if ok else None,
            "rate_limited": statuses.get("429", 0),
            "error_rate": round(errors / len(rows), 4),
            "statuses": dict(sorted(statuses.items())),
        }
    return summary


def check_target(key: str, stats: dict[str, Any]) -> str:
    target = TARGETS_MS.get(key)
    if target is None or stats.get("p95_ms") is None:
        return "n/a"
    if stats["error_rate"] > 0.01:
        return "FAIL (errors)"
    return "PASS" if stats["p95_ms"] <= target else "FAIL"


async def run_load(
    config: LoadConfig,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    config.validate()
    rng = random.Random(config.seed)  # noqa: S311 - load shaping, not security
    stages: list[dict[str, Any]] = []
    limits = httpx.Limits(max_connections=max(s.concurrency for s in config.stages) + 4)
    async with httpx.AsyncClient(
        transport=transport,
        timeout=TIMEOUT_SECONDS,
        follow_redirects=False,
        limits=limits,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for number, stage in enumerate(config.stages, start=1):
            samples: list[Sample] = []
            plan = _Plan(config, rng)
            deadline = time.monotonic() + stage.seconds
            started = time.monotonic()
            await asyncio.gather(
                *(
                    _user(
                        client,
                        plan,
                        config.scenarios,
                        deadline,
                        samples,
                        config.think_seconds,
                        offset=i,
                    )
                    for i in range(stage.concurrency)
                )
            )
            elapsed = time.monotonic() - started
            summary = summarize(samples, elapsed)
            stages.append(
                {
                    "stage": number,
                    "concurrency": stage.concurrency,
                    "seconds": round(elapsed, 1),
                    "scenarios": summary,
                }
            )
            if progress:
                progress(f"stage {number}: {stage.concurrency} users, {len(samples)} requests")
    last = stages[-1]["scenarios"]
    return {
        "api": config.api,
        "web": config.web,
        "allow_writes": config.allow_writes,
        "signed_addresses": bool(config.hmac_key),
        "stages": stages,
        "verdict": {key: check_target(key, stats) for key, stats in last.items()},
        "targets_ms": TARGETS_MS,
    }


def render(report: dict[str, Any]) -> str:
    lines = [
        f"API {report['api']}  web {report['web'] or '-'}  writes {report['allow_writes']}  "
        f"signed addresses {report['signed_addresses']}",
        "",
        "| stage | users | scenario | req | rps | p50 | p95 | p99 | 429 | errors |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for stage in report["stages"]:
        for key, s in stage["scenarios"].items():
            lines.append(
                f"| {stage['stage']} | {stage['concurrency']} | {key} | {s['requests']} | "
                f"{s['rps']} | {s['p50_ms']} | {s['p95_ms']} | {s['p99_ms']} | "
                f"{s['rate_limited']} | {s['error_rate']:.1%} |"
            )
    lines += ["", "Last stage against the p95 targets:"]
    for key, verdict in report["verdict"].items():
        target = report["targets_ms"].get(key)
        lines.append(f"- {key}: {verdict}" + (f" (target {target:.0f} ms)" if target else ""))
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Staged load on the marketplace hot paths")
    parser.add_argument("--api", required=True, help="API base URL (not production)")
    parser.add_argument("--web", help="web base URL for public_pages (not production)")
    parser.add_argument("--stages", default="2:30,5:60,10:60", help="users:seconds,...")
    parser.add_argument("--scenarios", default="public_api,landing", help=",".join(SCENARIOS))
    parser.add_argument("--listing", help="a live deal's slug")
    parser.add_argument("--handle", help="a creator handle with a storefront")
    parser.add_argument("--code", help="a test contract's tracking-link code")
    parser.add_argument("--allow-writes", action="store_true")
    parser.add_argument("--think", type=float, default=0.0, help="seconds between requests")
    parser.add_argument("--out", help="write the JSON report here")
    args = parser.parse_args(argv)
    tokens = [t for t in os.environ.get("LOADTEST_CREATOR_TOKENS", "").split(",") if t.strip()]
    config = LoadConfig(
        api=args.api,
        web=args.web,
        stages=parse_stages(args.stages),
        scenarios=tuple(s.strip() for s in args.scenarios.split(",") if s.strip()),
        creator_tokens=[t.strip() for t in tokens],
        listing_slug=args.listing,
        handle=args.handle,
        link_code=args.code,
        hmac_key=os.environ.get("LOADTEST_LINK_HMAC_KEY") or None,
        allow_writes=args.allow_writes,
        think_seconds=args.think,
    )
    try:
        report = asyncio.run(run_load(config, progress=lambda m: print(m, file=sys.stderr)))
    except (ProductionRefusedError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
    sys.stdout.write(render(report) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
