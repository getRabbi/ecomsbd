"""Shared V6 test helpers: flags and platform doubles (imported by V6 test files)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa

from app.common.feature_flags import FeatureFlag, FlagKey
from app.creators.models import CreatorProfile
from app.db.session import system_session
from app.fees import rates as fee_rates
from app.social import registry
from app.social.fakes import FakePlatform

HIRE_GLOBAL = [
    str(FlagKey.HIRE_ENABLED),
    str(FlagKey.SOCIAL_YOUTUBE_ENABLED),
    str(FlagKey.HIRE_CAMPAIGNS_ENABLED),
    str(FlagKey.HIRE_DIRECT_ENABLED),
    str(FlagKey.HIRE_CPM_ENABLED),
    str(FlagKey.CREATOR_EXPLORE_ENABLED),
]


#: Creators :func:`set_level` raised in this test.
_RAISED: set[uuid.UUID] = set()


async def set_level(creator: dict[str, Any], level: int) -> None:
    """Until the test ends: the suite shares one database, and a creator left at a higher
    level ranks above the new ones that other files look for."""
    tenant_id = uuid.UUID(str(creator["tenant_id"]))
    await _levels({tenant_id}, level)
    _RAISED.add(tenant_id)


async def _levels(creators: set[uuid.UUID], level: int) -> None:
    async with system_session("test fixture: creator level") as db:
        await db.execute(
            sa.update(CreatorProfile)
            .where(CreatorProfile.tenant_id.in_(creators))
            .values(level=level)
        )


async def set_flags(keys: list[str], *, enabled: bool = True) -> None:
    async with system_session("test fixture: hire flags") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key.in_(keys)))
        for key in keys:
            # A disabled global row with a rollout still enables tenants in it: 0 %.
            db.add(FeatureFlag(key=key, enabled=enabled, rollout_percentage=100 if enabled else 0))


@pytest_asyncio.fixture(name="unprotected_on")
async def unprotected_on_fixture() -> AsyncIterator[None]:
    """A shop may pay a hire itself, without protected payment."""
    key = str(FlagKey.HIRE_DIRECT_UNPROTECTED_ENABLED)
    await set_flags([key])
    try:
        yield
    finally:
        async with system_session("test cleanup: unprotected flag") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))


@pytest.fixture(name="creator_fee")
def creator_fee_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    """New hires carry a 5 % creator fee, which the launch book does not charge."""
    book = fee_rates.current

    async def current(db: Any, *args: Any, **kwargs: Any) -> fee_rates.Rates:
        # Plans Q1: the seller's shop may be passed, for its plan's fee.
        return replace(await book(db, *args, **kwargs), creator_fee_bps=500)

    monkeypatch.setattr(fee_rates, "current", current)


@pytest_asyncio.fixture(name="hire_fakes")
async def hire_fakes_fixture(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[dict[str, FakePlatform]]:
    """V6 flags on globally and a fake adapter for every platform. A test shop is new and
    without protected payment, so publishing a paid job skips the check that it can hire;
    ``test_hire_campaigns`` tests that check itself."""

    async def may_hire(*_args: Any) -> None:
        return None

    monkeypatch.setattr("app.hire_campaigns.service.require_hiring", may_hire)
    fakes = {
        code: FakePlatform(code) for code in ("youtube", "facebook_page", "instagram", "tiktok")
    }
    for code, fake in fakes.items():
        registry.override(code, fake)
    await set_flags(HIRE_GLOBAL)
    try:
        yield fakes
    finally:
        registry.clear_overrides()
        async with system_session("test cleanup: hire flags") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key.in_(HIRE_GLOBAL)))
        await _levels(_RAISED, 1)
        _RAISED.clear()
