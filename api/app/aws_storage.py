"""Optional AWS storage integration (S3 + DynamoDB), env-gated.

The api works fully without AWS: inspections persist to SQLite and
uploads to local disk (see store.py). When the SAM stack in ``../../aws``
is deployed and the environment below is set, the same records can also
be mirrored to DynamoDB and panel images uploaded to S3:

    AWS_STORAGE_ENABLED=true
    AWS_REGION=ap-south-1                  (or AWS_DEFAULT_REGION)
    SOLAR_AI_S3_BUCKET=<ImagesBucketName output>
    SOLAR_AI_DYNAMODB_TABLE=<InspectionsTableName output>

Credentials are never read from code or env files by this module —
boto3's standard chain applies (instance/task role in production,
``~/.aws/credentials`` or SSO locally). ``get_aws_storage()`` returns
``None`` when disabled, unconfigured, or boto3 is unavailable, so
callers fall back to local storage with no behaviour change.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

_TRUE = {"1", "true", "yes", "on"}
_CONTENT_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                  ".png": "image/png", ".webp": "image/webp"}


def _to_dynamo(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_dynamo(v) for v in value]
    return value


def _from_dynamo(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    return value


class AwsInspectionStorage:
    """Thin boto3 wrapper mirroring the aws/ Lambda data model."""

    def __init__(self, bucket: str, table_name: str, region: str | None = None,
                 s3_client=None, dynamodb_resource=None) -> None:
        import boto3  # lazy: api must run where boto3 is not installed

        self.bucket = bucket
        self.table_name = table_name
        self.region = region
        self._s3 = s3_client or boto3.client("s3", region_name=region)
        dynamodb = dynamodb_resource or boto3.resource("dynamodb", region_name=region)
        self._table = dynamodb.Table(table_name)

    # -- S3 ------------------------------------------------------------
    def presign_upload(self, content_type: str, expires_in: int = 900) -> dict:
        suffix = {v: k for k, v in _CONTENT_TYPES.items()}.get(content_type)
        if suffix is None:
            raise ValueError(f"unsupported content_type {content_type!r}")
        now = datetime.now(timezone.utc)
        key = (f"panel-images/{now:%Y/%m/%d}/"
               f"{now:%H%M%S}-{uuid.uuid4().hex[:12]}{suffix}")
        url = self._s3.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=expires_in,
        )
        return {"upload_url": url, "image_key": key, "expires_in_seconds": expires_in}

    def upload_image(self, data: bytes, suffix: str) -> str:
        content_type = _CONTENT_TYPES.get(suffix.lower())
        if content_type is None:
            raise ValueError(f"unsupported image suffix {suffix!r}")
        now = datetime.now(timezone.utc)
        key = (f"panel-images/{now:%Y/%m/%d}/"
               f"{now:%H%M%S}-{uuid.uuid4().hex[:12]}{suffix.lower()}")
        self._s3.put_object(Bucket=self.bucket, Key=key, Body=data,
                            ContentType=content_type)
        return key

    # -- DynamoDB --------------------------------------------------------
    def put_inspection(self, record: dict) -> dict:
        """Mirror an inspection record; idempotent per inspection_id."""
        item = dict(record)
        item.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        # DynamoDB GSI keys must be scalars: flatten the severity object.
        severity = item.get("severity")
        if isinstance(severity, dict):
            item["severity"] = str(severity.get("severity", "")).upper()
        # Saliency overlays are large base64 blobs — they stay local.
        item.pop("saliency_png_base64", None)
        self._table.put_item(Item=_to_dynamo(item))
        return _from_dynamo(_to_dynamo(item))

    def get_inspection(self, inspection_id: str) -> dict | None:
        item = self._table.get_item(Key={"inspection_id": inspection_id}).get("Item")
        return _from_dynamo(item) if item else None

    def list_inspections(self, status: str | None = None, limit: int = 25) -> list[dict]:
        if status:
            from boto3.dynamodb.conditions import Key

            result = self._table.query(
                IndexName="status-created_at-index",
                KeyConditionExpression=Key("status").eq(status),
                ScanIndexForward=False,
                Limit=limit,
            )
            items = result.get("Items", [])
        else:
            items = self._table.scan(Limit=limit).get("Items", [])
            items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
        return [_from_dynamo(item) for item in items]

    def health(self) -> dict:
        return {"mode": "aws", "bucket": self.bucket, "table": self.table_name,
                "region": self.region}


def get_aws_storage(env: dict | None = None) -> AwsInspectionStorage | None:
    """Return configured AWS storage, or None to use local fallbacks."""
    env = os.environ if env is None else env
    if env.get("AWS_STORAGE_ENABLED", "").strip().lower() not in _TRUE:
        return None
    bucket = env.get("SOLAR_AI_S3_BUCKET", "").strip()
    table = env.get("SOLAR_AI_DYNAMODB_TABLE", "").strip()
    if not bucket or not table:
        logger.warning(
            "AWS_STORAGE_ENABLED is set but SOLAR_AI_S3_BUCKET / "
            "SOLAR_AI_DYNAMODB_TABLE are missing; using local storage")
        return None
    region = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION") or None
    try:
        return AwsInspectionStorage(bucket, table, region=region)
    except ImportError:
        logger.warning("boto3 not installed; using local storage")
        return None
