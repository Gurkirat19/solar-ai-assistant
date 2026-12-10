"""Shared helpers for the Solar AI Assistant AWS Lambda handlers.

Design notes
------------
* Clients are created lazily and cached at module scope so warm Lambda
  invocations reuse connections, while tests can inject moto-backed
  clients by resetting the cache (see ``reset_clients``).
* Every handler returns API Gateway HTTP API (payload format 2.0)
  responses: ``{"statusCode": int, "headers": {...}, "body": "<json>"}``.
* Errors are structured (``{"error": {"code": ..., "message": ...}}``)
  and never leak stack traces or AWS internals to callers; details go
  to CloudWatch Logs via the standard ``logging`` module.
"""

from __future__ import annotations

import json
import logging
import os
import re
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

LABELS = ("clean", "dust", "crack", "hotspot")
SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
STATUSES = ("pending_review", "approved", "rejected", "auto_accepted")
IMAGE_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # matches api max_upload_mb default
_INSPECTION_ID_RE = re.compile(r"^insp-[A-Za-z0-9_-]{6,64}$")

_clients: dict[str, Any] = {}


def reset_clients() -> None:
    """Drop cached boto3 clients/resources (used by tests with moto)."""
    _clients.clear()


def _boto3():
    import boto3  # local import: keeps module importable without boto3

    return boto3


def s3_client():
    if "s3" not in _clients:
        _clients["s3"] = _boto3().client("s3", region_name=region())
    return _clients["s3"]


def dynamodb_resource():
    if "dynamodb" not in _clients:
        _clients["dynamodb"] = _boto3().resource("dynamodb", region_name=region())
    return _clients["dynamodb"]


def inspections_table():
    name = os.environ.get("INSPECTIONS_TABLE", "").strip()
    if not name:
        raise RuntimeError("INSPECTIONS_TABLE environment variable is not set")
    return dynamodb_resource().Table(name)


def images_bucket() -> str:
    name = os.environ.get("IMAGES_BUCKET", "").strip()
    if not name:
        raise RuntimeError("IMAGES_BUCKET environment variable is not set")
    return name


def region() -> str | None:
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")


class ApiError(Exception):
    """Error that maps directly onto an HTTP response."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def response(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "content-type": "application/json",
            "cache-control": "no-store",
        },
        "body": json.dumps(payload, default=_json_default),
    }


def error_response(exc: ApiError) -> dict:
    return response(exc.status, {"error": {"code": exc.code, "message": exc.message}})


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        # DynamoDB numbers come back as Decimal; render integral values
        # as int and the rest as float so clients see plain JSON numbers.
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def parse_json_body(event: dict) -> dict:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        import base64

        try:
            raw = base64.b64decode(raw).decode("utf-8")
        except Exception as exc:  # noqa: BLE001 - mapped to 400 below
            raise ApiError(400, "invalid_body", "request body is not valid base64") from exc
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "invalid_json", "request body must be valid JSON") from exc
    if not isinstance(parsed, dict):
        raise ApiError(400, "invalid_body", "request body must be a JSON object")
    return parsed


def require_fields(body: dict, fields: tuple[str, ...]) -> None:
    missing = [f for f in fields if body.get(f) in (None, "")]
    if missing:
        raise ApiError(
            422, "missing_fields", f"missing required field(s): {', '.join(missing)}"
        )


def validate_inspection_id(value: Any) -> str:
    if not isinstance(value, str) or not _INSPECTION_ID_RE.match(value):
        raise ApiError(
            422,
            "invalid_inspection_id",
            "inspection_id must look like 'insp-<6-64 word characters>'",
        )
    return value


def to_dynamo(value: Any) -> Any:
    """Convert floats to Decimal (DynamoDB rejects float) recursively."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_dynamo(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_dynamo(v) for v in value]
    return value


def from_dynamo(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_dynamo(v) for v in value]
    return value
