import asyncio
from typing import Self
from uuid import uuid4

import boto3

from src.core.config import settings
from src.core.storage import FileStorage


class CdnClient(FileStorage):
    """boto3 is synchronous and AWS-shaped, so this turns S3 and CloudFront calls into the async FileStorage."""

    def __init__(
        self,
        *,
        access_key_id: str,
        secret_access_key: str,
        region: str,
        bucket: str,
        base_url: str,
        distribution_id: str,
    ) -> None:
        session = boto3.Session(
            aws_access_key_id=access_key_id, aws_secret_access_key=secret_access_key, region_name=region
        )
        self._s3 = session.client("s3")
        self._cloudfront = session.client("cloudfront")
        self._bucket = bucket
        self._base_url = base_url
        self._distribution_id = distribution_id

    @classmethod
    def from_settings(cls) -> Self:
        return cls(
            access_key_id=settings.aws.access_key_id,
            secret_access_key=settings.aws.secret_access_key,
            region=settings.aws.default_region,
            bucket=settings.manuals.bucket,
            base_url=settings.manuals.cdn_url,
            distribution_id=settings.manuals.distribution_id,
        )

    async def put(self, key: str, data: bytes, *, content_type: str, cache_control: str) -> str:
        """PUT s3://bucket/key. S3 guesses no type for a key without an extension, so the type is always sent."""
        await asyncio.to_thread(
            self._s3.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            CacheControl=cache_control,
        )
        return f"{self._base_url}/{key}"

    async def delete(self, key: str) -> None:
        """DELETE s3://bucket/key. S3 answers 204 for a key that never existed."""
        await asyncio.to_thread(self._s3.delete_object, Bucket=self._bucket, Key=key)

    async def invalidate(self, *keys: str) -> None:
        """POST /distribution/{id}/invalidation. The edge keeps serving the old object until this lands, about a minute."""
        await asyncio.to_thread(
            self._cloudfront.create_invalidation,
            DistributionId=self._distribution_id,
            InvalidationBatch={
                "Paths": {"Quantity": len(keys), "Items": [f"/{key}" for key in keys]},
                "CallerReference": uuid4().hex,
            },
        )
