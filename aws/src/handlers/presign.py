"""POST /uploads/presign — presigned S3 PUT URL for a panel image.

The client uploads bytes directly to S3 (never through Lambda/API
Gateway, which have small payload limits), then records the inspection
result referencing the returned ``image_key``. The bucket stays private:
the URL is short-lived, bound to one object key, one content type and
a maximum content length.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from botocore.exceptions import BotoCoreError, ClientError

from .common import (
    IMAGE_CONTENT_TYPES,
    MAX_UPLOAD_BYTES,
    ApiError,
    error_response,
    images_bucket,
    logger,
    parse_json_body,
    require_fields,
    response,
    s3_client,
)

PRESIGN_EXPIRY_SECONDS = 900  # 15 minutes


def lambda_handler(event: dict, context=None) -> dict:
    try:
        body = parse_json_body(event)
        require_fields(body, ("content_type",))
        content_type = str(body["content_type"]).lower().strip()
        suffix = IMAGE_CONTENT_TYPES.get(content_type)
        if suffix is None:
            raise ApiError(
                422,
                "unsupported_content_type",
                "content_type must be one of: " + ", ".join(sorted(IMAGE_CONTENT_TYPES)),
            )
        size = body.get("content_length")
        if size is not None:
            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                raise ApiError(422, "invalid_content_length",
                               "content_length must be a positive integer")
            if size > MAX_UPLOAD_BYTES:
                raise ApiError(
                    413, "image_too_large",
                    f"image exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit",
                )

        now = datetime.now(timezone.utc)
        image_key = (
            f"panel-images/{now:%Y/%m/%d}/"
            f"{now:%H%M%S}-{uuid.uuid4().hex[:12]}{suffix}"
        )
        params = {
            "Bucket": images_bucket(),
            "Key": image_key,
            "ContentType": content_type,
        }
        if size is not None:
            params["ContentLength"] = size
        upload_url = s3_client().generate_presigned_url(
            "put_object", Params=params, ExpiresIn=PRESIGN_EXPIRY_SECONDS
        )
        logger.info("presigned upload key=%s type=%s", image_key, content_type)
        return response(200, {
            "upload_url": upload_url,
            "image_key": image_key,
            "method": "PUT",
            "headers": {"content-type": content_type},
            "expires_in_seconds": PRESIGN_EXPIRY_SECONDS,
            "max_upload_bytes": MAX_UPLOAD_BYTES,
        })
    except ApiError as exc:
        return error_response(exc)
    except (BotoCoreError, ClientError):
        logger.exception("S3 presign failed")
        return error_response(ApiError(502, "storage_unavailable",
                                       "could not create upload URL"))
    except RuntimeError:
        logger.exception("presign misconfigured")
        return error_response(ApiError(500, "misconfigured",
                                       "storage is not configured"))
