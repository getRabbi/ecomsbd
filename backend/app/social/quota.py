"""Daily platform API budgets (V6 spec §1.4, Appendix A.5).

YouTube: ``YOUTUBE_DAILY_UNIT_BUDGET`` units per Asia/Dhaka day for every V6 job
together, split by purpose: snapshots ≤ 3,000, portfolio sync and interactive
calls (channel adds, ownership checks) ≤ 2,000. A unit is taken **before** the
call; an empty bucket raises :class:`QuotaExhaustedError` (readings wait for
tomorrow, never estimated). One ops alert a day per purpose at 70 %.
Counters live in Redis with a 2-day TTL, as V5's neuron budget does.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.common.cache import get_cache
from app.core.clock import business_date
from app.core.config import Settings
from app.core.logging import get_logger
from app.social.port import PlatformUnavailableError, QuotaExhaustedError

__all__ = ["ALERT_SHARE_BPS", "PORTFOLIO_RESERVE_UNITS", "PURPOSE_BUDGETS", "QuotaBucket", "usage"]

log = get_logger(__name__)

#: Units per day by purpose (spec §1.4); the platform total is the settings value.
PURPOSE_BUDGETS: dict[str, int] = {"snapshots": 3000, "portfolio": 2000}
ALERT_SHARE_BPS = 7000
#: Units of the portfolio share the nightly sync leaves for the day's interactive calls
#: (a creator adding a channel or proving it): the sync stops before it reaches them.
PORTFOLIO_RESERVE_UNITS = 500
_KEY = "social:quota:{platform}:{purpose}:{day}"
_ALERT_KEY = "social:quota:alert:{platform}:{purpose}:{day}"
_TTL = 2 * 86_400


def _purpose(purpose: str) -> str:
    return purpose if purpose in PURPOSE_BUDGETS else "portfolio"


class QuotaBucket:
    def __init__(self, platform: str, settings: Settings, *, today: date | None = None) -> None:
        self.platform = platform
        self.settings = settings
        self.today = today or business_date()

    def budget(self, purpose: str) -> int:
        share = PURPOSE_BUDGETS[_purpose(purpose)]
        if self.platform == "youtube":
            return min(share, self.settings.youtube_daily_unit_budget)
        return share

    async def take(self, units: int, *, purpose: str) -> int:
        """Reserve ``units`` for ``purpose``; returns the units used today for it."""
        purpose = _purpose(purpose)
        key = _KEY.format(platform=self.platform, purpose=purpose, day=self.today.isoformat())
        cache = get_cache()
        try:
            used = int(await cache.get(key) or 0)
            total = await self._total_used()
            if used + units > self.budget(purpose) or (
                self.platform == "youtube"
                and total + units > self.settings.youtube_daily_unit_budget
            ):
                raise QuotaExhaustedError(f"{self.platform} {purpose} budget used up today")
            for _ in range(units):
                used = await cache.incr_with_ttl(key, ttl_seconds=_TTL)
        except QuotaExhaustedError:
            raise
        except Exception as exc:  # Redis down: no unmetered calls
            raise PlatformUnavailableError(
                "quota counter unavailable", reason="QUOTA_COUNTER_DOWN"
            ) from exc
        if used * 10_000 >= self.budget(purpose) * ALERT_SHARE_BPS:
            await self._alert(purpose, used)
        return used

    async def used(self, purpose: str) -> int:
        """Units taken today for ``purpose`` (0 when the counter cannot be read)."""
        key = _KEY.format(
            platform=self.platform, purpose=_purpose(purpose), day=self.today.isoformat()
        )
        try:
            return int(await get_cache().get(key) or 0)
        except Exception:
            return 0

    async def _total_used(self) -> int:
        total = 0
        for purpose in PURPOSE_BUDGETS:
            raw = await get_cache().get(
                _KEY.format(platform=self.platform, purpose=purpose, day=self.today.isoformat())
            )
            total += int(raw or 0)
        return total

    async def _alert(self, purpose: str, used: int) -> None:
        key = _ALERT_KEY.format(platform=self.platform, purpose=purpose, day=self.today.isoformat())
        try:
            first = await get_cache().set_if_absent(key, "1", ttl_seconds=26 * 3600)
        except Exception:
            first = True
        if first:
            # ERROR reaches Sentry: the operator's signal (spec §1.4 "alert at 70 %").
            log.error(
                "ops alert: platform quota",
                extra={
                    "alert": "SOCIAL_QUOTA_70",
                    "platform": self.platform,
                    "purpose": purpose,
                    "used": used,
                    "budget": self.budget(purpose),
                },
            )


async def usage(platform: str, settings: Settings, *, today: date | None = None) -> dict[str, Any]:
    """Today's units by purpose (admin quota view)."""
    bucket = QuotaBucket(platform, settings, today=today)
    out: dict[str, Any] = {"platform": platform, "day": bucket.today.isoformat(), "purposes": {}}
    for purpose in PURPOSE_BUDGETS:
        raw = await get_cache().get(
            _KEY.format(platform=platform, purpose=purpose, day=bucket.today.isoformat())
        )
        out["purposes"][purpose] = {"used": int(raw or 0), "budget": bucket.budget(purpose)}
    return out
