"""P2 #6 (speed run 2): ``/me.voice_available`` tells Settings -> Voice whether to ask.

Without it the page called ``/v1/voice/intro`` on every shop and got a 403
``FEATURE_DISABLED`` back for shops without confirmation calls.
"""

from __future__ import annotations

import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient

from app.api import deps
from app.common.feature_flags import FeatureFlag, FlagKey
from app.db.session import system_session
from app.main import create_app
from tests.hire_support import set_flags
from tests.test_supabase_auth import supabase  # noqa: F401

SHOP = {
    "name": "Voice shop",
    "business_category": "OTHER",
    "pickup_contact_name": "Seller",
    "pickup_phone": "01712345678",
    "pickup_address": "Dhaka",
    "pickup_district": "Dhaka",
    "pickup_area": "Dhanmondi",
}


async def test_voice_available_follows_the_flag(settings, supabase):  # noqa: F811
    _verifier, token = supabase
    headers = {"Authorization": f"Bearer {token()}"}
    app = create_app(settings)
    app.dependency_overrides[deps.get_app_settings] = lambda: settings
    key = str(FlagKey.VOICE_CONFIRMATION_ENABLED)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            assert (await client.post("/v1/tenants", headers=headers, json=SHOP)).status_code == 201
            me = (await client.get("/v1/me", headers=headers)).json()
            assert me["voice_available"] is False
            assert (await client.get("/v1/voice/intro", headers=headers)).status_code == 403

            await set_flags([key])
            me = (await client.get("/v1/me", headers=headers)).json()
            assert me["voice_available"] is True
            assert (await client.get("/v1/voice/intro", headers=headers)).status_code == 200
    finally:
        async with system_session("test cleanup: voice flag") as db:
            await db.execute(sa.delete(FeatureFlag).where(FeatureFlag.key == key))
