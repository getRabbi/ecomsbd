"""Private R2 objects; business authorization stays in the calling services."""

from __future__ import annotations

import asyncio
import threading
import uuid
from contextlib import closing
from datetime import datetime
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from app.core.config import Settings

#: The client that signs links, one per set of credentials. Making a client costs twenty
#: times the signing, and one page has up to thirty pictures: that was more CPU than the
#: rest of the page. Signing opens no connection, so there is nothing to close.
_SIGNERS: dict[tuple[str | None, str, str], Any] = {}
_SIGNERS_LOCK = threading.Lock()


class ObjectStorage:
    def __init__(self, settings: Settings) -> None:
        if not settings.r2_configured:
            raise RuntimeError("R2 application credentials are required")
        self._settings = settings

    @staticmethod
    def key(tenant_id: uuid.UUID, kind: str, object_id: uuid.UUID) -> str:
        if kind not in {"imports", "exports", "payouts", "feedback"}:
            raise ValueError("Invalid object category")
        return f"{kind}/{tenant_id}/{object_id}"

    @staticmethod
    def voice_intro_key(tenant_id: uuid.UUID, version: int, extension: str) -> str:
        """V4 WP3.3: ``voice/<tenant>/intro-v<n>.<wav|mp3>``."""
        if extension not in {"wav", "mp3"} or version < 1:
            raise ValueError("Invalid voice intro key")
        return f"voice/{tenant_id}/intro-v{version}.{extension}"

    def _client(self) -> Any:
        settings = self._settings
        assert settings.r2_access_key_id and settings.r2_secret_access_key  # noqa: S101
        return boto3.client(
            "s3",
            endpoint_url=settings.r2_endpoint_url,
            region_name="auto",
            aws_access_key_id=settings.r2_access_key_id.get_secret_value(),
            aws_secret_access_key=settings.r2_secret_access_key.get_secret_value(),
            config=Config(
                signature_version="s3v4",
                connect_timeout=5,
                read_timeout=20,
                retries={"max_attempts": 2, "mode": "standard"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def _signer_key(self) -> tuple[str | None, str, str]:
        settings = self._settings
        assert settings.r2_access_key_id and settings.r2_secret_access_key  # noqa: S101
        return (
            settings.r2_endpoint_url,
            settings.r2_access_key_id.get_secret_value(),
            settings.r2_secret_access_key.get_secret_value(),
        )

    def _signer(self) -> Any:
        key = self._signer_key()
        with _SIGNERS_LOCK:
            if key not in _SIGNERS:
                _SIGNERS[key] = self._client()
            return _SIGNERS[key]

    async def _request(self, method: str, key: str, **kwargs: Any) -> Any:
        def run() -> Any:
            with closing(self._client()) as client:
                result = getattr(client, method)(Bucket=self._settings.r2_bucket, Key=key, **kwargs)
                if method == "get_object":
                    with result["Body"] as body:
                        return body.read()
                return result

        try:
            return await asyncio.to_thread(run)
        except (BotoCoreError, ClientError):
            raise RuntimeError("R2 object operation failed") from None

    async def put(
        self, key: str, content: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        await self._request("put_object", key, Body=content, ContentType=content_type)

    async def get(self, key: str) -> bytes:
        return bytes(await self._request("get_object", key))

    async def delete(self, key: str) -> None:
        await self._request("delete_object", key)

    async def head(self, key: str) -> tuple[int, str] | None:
        """An object's size and ETag; ``None`` when it is not there."""

        def run() -> tuple[int, str] | None:
            with closing(self._client()) as client:
                try:
                    found = client.head_object(Bucket=self._settings.r2_bucket, Key=key)
                except ClientError as exc:
                    if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                        return None
                    raise
                return int(found["ContentLength"]), str(found["ETag"])

        try:
            return await asyncio.to_thread(run)
        except (BotoCoreError, ClientError):
            raise RuntimeError("R2 object operation failed") from None

    async def get_range(self, key: str, start: int, length: int, *, etag: str) -> bytes:
        """A part of the object, only while it is still the one with ``etag``."""
        return bytes(
            await self._request(
                "get_object", key, Range=f"bytes={start}-{start + length - 1}", IfMatch=etag
            )
        )

    async def copy(self, source: str, key: str, *, etag: str, content_type: str) -> None:
        """Copy inside the bucket, only while ``source`` is still the one with ``etag``."""
        await self._request(
            "copy_object",
            key,
            CopySource={"Bucket": self._settings.r2_bucket, "Key": source},
            CopySourceIfMatch=etag,
            ContentType=content_type,
            MetadataDirective="REPLACE",
        )

    async def keys_before(self, prefix: str, before: datetime) -> list[str]:
        """The objects under ``prefix`` last written before ``before``."""

        def run() -> list[str]:
            with closing(self._client()) as client:
                pages = client.get_paginator("list_objects_v2").paginate(
                    Bucket=self._settings.r2_bucket, Prefix=prefix
                )
                return [
                    item["Key"]
                    for page in pages
                    for item in page.get("Contents", [])
                    if item["LastModified"] < before
                ]

        try:
            return await asyncio.to_thread(run)
        except (BotoCoreError, ClientError):
            raise RuntimeError("R2 object operation failed") from None

    async def presigned_put_url(
        self, key: str, *, content_type: str, size: int, expires_seconds: int
    ) -> str:
        """A short-lived PUT link for one object of exactly this type and size: both are
        signed, so the bucket refuses anything else."""
        return await self._signed(
            "put_object",
            {"Key": key, "ContentType": content_type, "ContentLength": size},
            expires_seconds,
        )

    async def presigned_get_url(
        self, key: str, *, expires_seconds: int = 600, download_as: str | None = None
    ) -> str:
        """A short-lived GET link to one object (SigV4 query signature; no
        request is made). Launch run 19: Twilio's ``<Play>`` fetches a shop's
        intro with it, so the bucket itself stays private. ``download_as``: the
        browser saves the file under this name instead of showing it."""
        params = {"Key": key}
        if download_as:
            params["ResponseContentDisposition"] = f'attachment; filename="{download_as}"'
        return await self._signed("get_object", params, expires_seconds)

    async def _signed(self, method: str, params: dict[str, Any], expires_seconds: int) -> str:
        if not 1 <= expires_seconds <= 3600:
            raise ValueError("a presigned link lives 1 s to 1 hour")

        try:
            client: Any = _SIGNERS.get(self._signer_key())
            if client is None:
                client = await asyncio.to_thread(self._signer)
            # Not in a thread: it is a third of a millisecond and reads nothing.
            return str(
                client.generate_presigned_url(
                    method,
                    Params={"Bucket": self._settings.r2_bucket, **params},
                    ExpiresIn=expires_seconds,
                )
            )
        except (BotoCoreError, ClientError):
            raise RuntimeError("R2 link could not be signed") from None

    async def delete_tenant(self, tenant_id: uuid.UUID) -> None:
        """Remove personal imports/exports, the shop's voice intros (they speak
        the shop's name) and feedback screenshots; payout evidence follows
        financial retention."""

        def run() -> None:
            with closing(self._client()) as client:
                for kind in ("imports", "exports", "voice", "feedback"):
                    pages = client.get_paginator("list_objects_v2").paginate(
                        Bucket=self._settings.r2_bucket, Prefix=f"{kind}/{tenant_id}/"
                    )
                    for page in pages:
                        objects = [{"Key": obj["Key"]} for obj in page.get("Contents", [])]
                        if objects:
                            result = client.delete_objects(
                                Bucket=self._settings.r2_bucket,
                                Delete={"Objects": objects, "Quiet": True},
                            )
                            if result.get("Errors"):
                                raise RuntimeError("R2 deletion incomplete; retry required")

        try:
            await asyncio.to_thread(run)
        except (BotoCoreError, ClientError):
            raise RuntimeError("R2 account deletion failed; retry required") from None
