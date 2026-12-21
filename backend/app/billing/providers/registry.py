"""The billing providers, and which distribution channel a request comes from.

Master spec section 27.1 forbids a Play-distributed build from steering users to an external
payment channel. The channel is decided here, once, on the server; what may be offered in it
follows from that (``GET /billing/packs``). A provider that is allowed but not configured is
reported as unavailable *with its blocker code*.
"""

from __future__ import annotations

from app.billing.models import BillingProviderKind, DistributionChannel
from app.billing.providers.base import BillingProvider, ProviderAvailability
from app.billing.providers.bkash_web import BkashApiClient, BkashWebBillingProvider
from app.billing.providers.google_play import GooglePlayBillingProvider, PlayApiClient
from app.billing.providers.manual import AdminManualBillingProvider
from app.billing.providers.play_products import (
    GooglePlayProducts,
    GooglePlaySubscriptions,
    PlayProductsApi,
)
from app.common.feature_flags import FlagKey
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

__all__ = [
    "PROVIDER_FLAGS",
    "BillingProviderRegistry",
    "build_registry",
    "resolve_channel",
]


log = get_logger(__name__)

#: Kill switch per provider (master spec section 45). Public: the API needs it
#: to resolve flag state, which requires the tenant context this module lacks.
PROVIDER_FLAGS: dict[BillingProviderKind, FlagKey] = {
    BillingProviderKind.PLAY: FlagKey.PLAY_BILLING_ENABLED,
    BillingProviderKind.BKASH_WEB: FlagKey.BKASH_WEB_BILLING_ENABLED,
}


def resolve_channel(header_value: str | None, settings: Settings) -> DistributionChannel:
    """Decide the distribution channel for a request.

    A client may **narrow** the channel but never widen it. A build that says
    "I am a Play build" is believed, because that is the restrictive claim; a
    build that says "I am a web build" is not, because that claim would unlock
    an external payment CTA that Play policy may forbid.

    The server's configured channel is the ceiling. Nothing a client sends can
    raise it.
    """
    default = DistributionChannel(settings.distribution_channel)
    if header_value is None:
        return default
    try:
        claimed = DistributionChannel(header_value.strip().upper())
    except ValueError:
        return default
    if claimed is DistributionChannel.PLAY:
        return DistributionChannel.PLAY
    return default


class BillingProviderRegistry:
    """Looks up providers and answers "what may this build offer?"."""

    def __init__(
        self,
        providers: dict[BillingProviderKind, BillingProvider],
        *,
        settings: Settings | None = None,
    ) -> None:
        self._providers = providers
        self._settings = settings or get_settings()

    def get(self, kind: BillingProviderKind | str) -> BillingProvider:
        try:
            key = BillingProviderKind(kind)
        except ValueError as exc:
            raise KeyError(f"unknown billing provider '{kind}'") from exc
        provider = self._providers.get(key)
        if provider is None:
            raise KeyError(f"billing provider '{kind}' is not registered")
        return provider

    def __contains__(self, kind: object) -> bool:
        try:
            return BillingProviderKind(str(kind)) in self._providers
        except ValueError:
            return False

    def availability(self, kind: BillingProviderKind) -> ProviderAvailability:
        return self.get(kind).availability()


def _live_products(settings: Settings) -> PlayProductsApi | None:
    if settings.play_service_account_json is None:
        return None
    try:
        return GooglePlayProducts(settings.play_service_account_json.get_secret_value())
    except (ValueError, AttributeError):
        # Packs stay unavailable in Play; everything else keeps working.
        log.error("PLAY_SERVICE_ACCOUNT_JSON is not a usable service account")
        return None


def _live_subscriptions(settings: Settings) -> PlayApiClient | None:
    """Plans in Google Play: live as soon as the package and a service account exist."""
    if settings.play_service_account_json is None or not settings.play_package_name:
        return None
    try:
        return GooglePlaySubscriptions(settings.play_service_account_json.get_secret_value())
    except (ValueError, AttributeError):
        log.error("PLAY_SERVICE_ACCOUNT_JSON is not a usable service account")
        return None


def build_registry(
    settings: Settings,
    *,
    play_api: PlayApiClient | None = None,
    play_products: PlayProductsApi | None = None,
    bkash_api: BkashApiClient | None = None,
) -> BillingProviderRegistry:
    """Construct the registry.

    The subscription and bKash ports default to ``None``: neither has a live client, so
    both providers report themselves unavailable with a blocker code. Credit packs in
    Google Play have one, as soon as a service account is configured. Tests pass
    fixture clients to exercise the full verification path.
    """
    return BillingProviderRegistry(
        {
            BillingProviderKind.PLAY: GooglePlayBillingProvider(
                settings,
                api=play_api or _live_subscriptions(settings),
                products=play_products or _live_products(settings),
            ),
            BillingProviderKind.BKASH_WEB: BkashWebBillingProvider(settings, api=bkash_api),
            BillingProviderKind.MANUAL_ADMIN: AdminManualBillingProvider(),
        },
        settings=settings,
    )
