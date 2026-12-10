"""Inspection records in DynamoDB.

Routes (API Gateway HTTP API, payload format 2.0):
    POST /inspections                 record an inspection result
    GET  /inspections                 list, newest first (?status=&limit=)
    GET  /inspections/{inspection_id} fetch one record

Table design (see template.yaml): partition key ``inspection_id``,
GSI ``status-created_at-index`` (``status`` + ``created_at``) so the
review queue can be listed by status without a scan. Listing without
a status uses a bounded scan — acceptable for this demo-scale table
and capped by ``limit``; production traffic should always pass status.
Writes are conditional (``attribute_not_exists``) so a retried POST
cannot silently overwrite an existing record: it returns 409.
"""

from __future__ import annotations

from datetime import datetime, timezone

from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError

from .common import (
    LABELS,
    SEVERITIES,
    STATUSES,
    ApiError,
    error_response,
    from_dynamo,
    inspections_table,
    logger,
    parse_json_body,
    require_fields,
    response,
    to_dynamo,
    validate_inspection_id,
)

MAX_LIMIT = 100
DEFAULT_LIMIT = 25
# Fields copied verbatim from the request when present (strings/objects).
_OPTIONAL_FIELDS = (
    "image_key", "line_id", "part_id", "route", "detector_mode",
    "detector_model", "report_markdown", "class_probs", "citations",
    "gate_reasons",
)


def lambda_handler(event: dict, context=None) -> dict:
    try:
        route = event.get("routeKey", "")
        method = (
            event.get("requestContext", {}).get("http", {}).get("method", "")
        ).upper()
        path_params = event.get("pathParameters") or {}

        if route == "POST /inspections" or (method == "POST" and not path_params):
            return _create(event)
        if "inspection_id" in path_params:
            return _get(validate_inspection_id(path_params["inspection_id"]))
        if method == "GET":
            return _list(event)
        raise ApiError(405, "method_not_allowed", f"unsupported route: {route or method}")
    except ApiError as exc:
        return error_response(exc)
    except (BotoCoreError, ClientError):
        logger.exception("DynamoDB operation failed")
        return error_response(ApiError(502, "storage_unavailable",
                                       "inspection storage is unavailable"))
    except RuntimeError:
        logger.exception("inspections handler misconfigured")
        return error_response(ApiError(500, "misconfigured",
                                       "storage is not configured"))


def _validate_payload(body: dict) -> dict:
    require_fields(body, ("inspection_id", "label", "confidence", "severity"))
    inspection_id = validate_inspection_id(body["inspection_id"])

    label = str(body["label"]).lower()
    if label not in LABELS:
        raise ApiError(422, "invalid_label",
                       "label must be one of: " + ", ".join(LABELS))

    confidence = body["confidence"]
    if (not isinstance(confidence, (int, float))
            or isinstance(confidence, bool)
            or not 0.0 <= float(confidence) <= 1.0):
        raise ApiError(422, "invalid_confidence",
                       "confidence must be a number between 0 and 1")

    # Accept either "HIGH" or the api's {"severity": "HIGH", ...} object.
    severity_raw = body["severity"]
    severity = (
        str(severity_raw.get("severity", "")).upper()
        if isinstance(severity_raw, dict)
        else str(severity_raw).upper()
    )
    if severity not in SEVERITIES:
        raise ApiError(422, "invalid_severity",
                       "severity must be one of: " + ", ".join(SEVERITIES))

    status = str(body.get("status", "pending_review")).lower()
    if status not in STATUSES:
        raise ApiError(422, "invalid_status",
                       "status must be one of: " + ", ".join(STATUSES))

    record = {
        "inspection_id": inspection_id,
        "label": label,
        "confidence": float(confidence),
        "severity": severity,
        "status": status,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    for field in _OPTIONAL_FIELDS:
        if body.get(field) is not None:
            record[field] = body[field]
    return record


def _create(event: dict) -> dict:
    record = _validate_payload(parse_json_body(event))
    try:
        inspections_table().put_item(
            Item=to_dynamo(record),
            ConditionExpression="attribute_not_exists(inspection_id)",
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise ApiError(409, "already_exists",
                           f"inspection {record['inspection_id']} already recorded") from exc
        raise
    logger.info("recorded inspection id=%s label=%s severity=%s",
                record["inspection_id"], record["label"], record["severity"])
    return response(201, {"inspection": record})


def _get(inspection_id: str) -> dict:
    item = inspections_table().get_item(Key={"inspection_id": inspection_id}).get("Item")
    if not item:
        raise ApiError(404, "not_found", f"inspection {inspection_id} not found")
    return response(200, {"inspection": from_dynamo(item)})


def _list(event: dict) -> dict:
    params = event.get("queryStringParameters") or {}
    status = (params.get("status") or "").lower() or None
    if status is not None and status not in STATUSES:
        raise ApiError(422, "invalid_status",
                       "status must be one of: " + ", ".join(STATUSES))
    try:
        limit = int(params.get("limit", DEFAULT_LIMIT))
    except (TypeError, ValueError) as exc:
        raise ApiError(422, "invalid_limit", "limit must be an integer") from exc
    if not 1 <= limit <= MAX_LIMIT:
        raise ApiError(422, "invalid_limit", f"limit must be 1-{MAX_LIMIT}")

    table = inspections_table()
    if status:
        result = table.query(
            IndexName="status-created_at-index",
            KeyConditionExpression=Key("status").eq(status),
            ScanIndexForward=False,  # newest first
            Limit=limit,
        )
        items = result.get("Items", [])
    else:
        items = table.scan(Limit=limit).get("Items", [])
        items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
    records = [from_dynamo(item) for item in items]
    return response(200, {"count": len(records), "status_filter": status,
                          "items": records})
