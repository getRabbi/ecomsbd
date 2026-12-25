"""Listing and avatar image URLs (object storage keys → short-lived links)."""

from __future__ import annotations

from app.core.config import Settings

__all__ = ["IMAGE_URL_SECONDS", "download_urls", "image_urls"]

#: Long enough for a cached public page (60 s + 300 s stale) to keep working.
IMAGE_URL_SECONDS = 3600


async def image_urls(settings: Settings, keys: list[str] | None, *, limit: int = 6) -> list[str]:
    """Presigned GET URLs for ``keys``; empty when storage is not configured.

    Presigning is computed locally (no request to the bucket), so a page of
    cards costs no storage round trips.
    """
    if not keys or not settings.r2_configured:
        return []
    from app.common.object_storage import ObjectStorage

    storage = ObjectStorage(settings)
    urls: list[str] = []
    for key in keys[:limit]:
        if key.startswith(("market/", "products/")):
            urls.append(await storage.presigned_get_url(key, expires_seconds=IMAGE_URL_SECONDS))
    return urls


async def download_urls(settings: Settings, keys: list[str], *, name: str) -> list[str]:
    """Links that save each file under ``name`` instead of showing it."""
    if not settings.r2_configured:
        return []
    from app.common.object_storage import ObjectStorage

    storage = ObjectStorage(settings)
    return [
        await storage.presigned_get_url(
            key,
            expires_seconds=IMAGE_URL_SECONDS,
            download_as=f"{name}-{number}.{key.rsplit('.', 1)[-1]}",
        )
        for number, key in enumerate(keys, 1)
        if key.startswith(("market/", "products/"))
    ]
