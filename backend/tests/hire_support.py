"""Shared V6 test helpers: flags and platform doubles (imported by V6 test files)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest_asyncio
import sqlalchemy as sa

from app.common.feature_flags import FeatureFlag, FlagKey
from app.db.session import system_session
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


async def set_flags(keys: list[str], *, enabled: bool = True) -> None:
    async with system_session("test fixture: hire flags") as db:
        await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key.in_(keys)))
        for key in keys:
            # A disabled global row with a rollout still enables tenants in it: 0 %.
            db.add(FeatureFlag(key=key, enabled=enabled, rollout_percentage=100 if enabled else 0))


@pytest_asyncio.fixture(name="hire_fakes")
async def hire_fakes_fixture() -> AsyncIterator[dict[str, FakePlatform]]:
    """V6 flags on globally and a fake adapter for every platform."""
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
