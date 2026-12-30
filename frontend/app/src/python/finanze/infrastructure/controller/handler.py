import json
import math
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

import urllib.parse

from infrastructure.controller.request_wrapper import RequestWrapper
from quart import Response, set_request

from domain.exception.exceptions import (
    INTEGRATION_SETUP_BAD_REQUEST_CODES,
    INTEGRATION_SETUP_UNAUTHORIZED_CODES,
    EntityNotFound,
    TransactionNotFound,
    LabelNotFound,
    LabelingRuleNotFound,
    InvalidLabelingRule,
    ExternalLabelingUnavailable,
    GoalNotFound,
    GoalAlreadyExists,
    InstrumentNotFound,
    InvalidGoal,
    InvalidInstrumentExposure,
    SavedCalculationNotFound,
    InvalidSavedCalculation,
    BenchmarkHistoryUnavailable,
    CloudAccessBlocked,
    CryptoAssetsUnavailable,
    AIProviderError,
    InvalidProvidedCredentials,
    InvalidUserCredentials,
    UnauthorizedToken,
    NoUserLogged,
    PermissionDenied,
    InvalidTemplateDefaultValue,
    InvalidToken,
    ExecutionConflict,
    BackupConflict,
    BackupTransferFailed,
    UnsupportedBackupProtocol,
    UnsupportedBackupVersion,
    ExternalIntegrationRequired,
    ExternalProviderAppNotLinked,
    ExternalProviderRedirectNotAllowed,
    IntegrationNotFound,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TemplateNotFound,
    TooManyRequests,
    AddressNotFound,
)
from domain.data_init import DataEncryptedError, MigrationAheadOfTime
from domain.dezimal import Dezimal


def _finite(value: float):
    return value if math.isfinite(value) else None


def _to_jsonable(value):
    if value is None:
        return None

    if is_dataclass(value):
        return _to_jsonable(asdict(value))

    if isinstance(value, float):
        return _finite(value)

    if isinstance(value, (str, int, bool)):
        return value

    if isinstance(value, Dezimal):
        return _finite(float(value))

    if isinstance(value, Decimal):
        return _finite(float(value))

    if isinstance(value, UUID):
        return str(value)

    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.isoformat()

    if isinstance(value, date):
        return value.isoformat()

    if isinstance(value, Enum):
        return _to_jsonable(value.value)

    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}

    if isinstance(value, (list, tuple)):
        return [_to_jsonable(v) for v in value]

    return value


# The Pyodide bridge turns None into undefined (dropping keys), so JSON travels as text
def _json_response(status, data, headers):
    try:
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        return {"status": status, "data": data, "headers": headers}
    return {"status": status, "json": body, "headers": headers}


async def handle_request(router, method, path, body, headers):
    parsed = urllib.parse.urlparse(path)
    clean_path = parsed.path
    query_params = urllib.parse.parse_qs(parsed.query)

    req = RequestWrapper(method, clean_path, body, headers, query_params)

    handler, path_params = router.match(method, clean_path)

    if not handler:
        return {"status": 404, "data": {"code": "NOT_FOUND", "message": "Not Found"}}

    try:
        set_request(req)
        req.view_args = path_params
        res = await handler(req)

        status = 200
        headers = {}
        data = res

        explicit_status = None
        if isinstance(res, tuple):
            if len(res) == 2:
                data, explicit_status = res
            elif len(res) >= 3:
                data, explicit_status, headers = res[0], res[1], res[2]
        elif isinstance(res, Response):
            data = res.data
            status = res.status_code
            headers = dict(res.headers)
            if res.mimetype:
                headers.setdefault("Content-Type", res.mimetype)

        if isinstance(data, Response):
            headers = dict(data.headers)
            if data.mimetype:
                headers.setdefault("Content-Type", data.mimetype)
            if explicit_status is None:
                status = data.status_code
            data = data.data

        if explicit_status is not None:
            status = explicit_status

        if is_dataclass(data):
            data = asdict(data)

        if isinstance(data, (bytes, bytearray)):
            return {"status": status, "data": data, "headers": headers}

        data = _to_jsonable(data)

        if data is None or data == "":  # 204
            return {"status": status or 204, "data": None, "headers": headers}

        if "Content-Type" not in headers:
            headers["Content-Type"] = "application/json"

        return _json_response(status, data, headers)

    except Exception as e:
        status = 500
        original = getattr(e, "original_exception", e)
        data = {"code": "UNEXPECTED_ERROR", "message": str(original)}

        if isinstance(e, EntityNotFound):
            status = 404
            data = {"code": "ENTITY_NOT_FOUND", "message": str(e)}
        elif isinstance(e, TransactionNotFound):
            status = 404
            data = {"code": "TX_NOT_FOUND", "message": str(e)}
        elif isinstance(e, LabelNotFound):
            status = 404
            data = {"code": "LABEL_NOT_FOUND"}
        elif isinstance(e, LabelingRuleNotFound):
            status = 404
            data = {"code": "LABELING_RULE_NOT_FOUND"}
        elif isinstance(e, InvalidLabelingRule):
            status = 400
            data = {"code": "INVALID_LABELING_RULE", "message": e.details}
        elif isinstance(e, ExternalLabelingUnavailable):
            status = 502
            data = {"code": "EXTERNAL_LABELING_UNAVAILABLE", "message": e.details}
        elif isinstance(e, GoalNotFound):
            status = 404
            data = {"code": "GOAL_NOT_FOUND"}
        elif isinstance(e, GoalAlreadyExists):
            status = 409
            data = {"code": "GOAL_ALREADY_EXISTS"}
        elif isinstance(e, InvalidGoal):
            status = 400
            data = {"code": "INVALID_GOAL", "message": e.details}
        elif isinstance(e, InstrumentNotFound):
            status = 404
            data = {"code": "INSTRUMENT_NOT_FOUND"}
        elif isinstance(e, InvalidInstrumentExposure):
            status = 400
            data = {"code": "INVALID_INSTRUMENT_EXPOSURE", "message": e.details}
        elif isinstance(e, SavedCalculationNotFound):
            status = 404
            data = {"code": "SAVED_CALCULATION_NOT_FOUND"}
        elif isinstance(e, InvalidSavedCalculation):
            status = 400
            data = {"code": "INVALID_SAVED_CALCULATION", "message": e.details}
        elif isinstance(e, BenchmarkHistoryUnavailable):
            status = 503
            data = {"code": "BENCHMARK_UNAVAILABLE", "message": str(e)}
        elif isinstance(e, CryptoAssetsUnavailable):
            status = 503
            data = {"code": "CRYPTO_ASSETS_UNAVAILABLE", "message": str(e)}
        elif isinstance(e, AIProviderError):
            status = 502
            data = {
                "code": "AI_PROVIDER_ERROR",
                "reason": e.code.value,
                "message": e.details,
            }
        elif isinstance(e, InvalidUserCredentials):
            status = 401
            data = {"code": "INVALID_CREDENTIALS", "message": str(e)}
        elif isinstance(e, InvalidProvidedCredentials):
            status = 400
            data = {"code": "INVALID_CREDENTIALS", "message": str(e)}
        elif isinstance(e, (DataEncryptedError, NoUserLogged)):
            status = 401
            data = {"code": "NOT_LOGGED"}
        elif isinstance(e, UnauthorizedToken):
            status = 401
            data = {
                "code": "UNAUTHORIZED_TOKEN",
                "message": "Token is invalid or expired",
            }
        elif isinstance(e, IntegrationNotFound):
            status = 404
            data = {"code": "INTEGRATION_NOT_FOUND", "message": str(e)}
        elif isinstance(e, IntegrationSetupError):
            if e.code in INTEGRATION_SETUP_UNAUTHORIZED_CODES:
                status = 401
            elif e.code in INTEGRATION_SETUP_BAD_REQUEST_CODES:
                status = 400
            elif e.code == IntegrationSetupErrorCode.UNREACHABLE:
                status = 502
            else:
                status = 500
            data = {"code": e.code.value}
        elif isinstance(e, ExternalIntegrationRequired):
            status = 409
            data = {
                "code": "REQUIRED_INTEGRATION",
                "details": {"required": e.required_integrations},
            }
        elif isinstance(e, TemplateNotFound):
            status = 404
            data = {"code": "TEMPLATE_NOT_FOUND", "message": "Template not found"}
        elif isinstance(e, InvalidTemplateDefaultValue):
            status = 400
            data = {"code": "INVALID_TEMPLATE_DEFAULT_VALUE", "message": str(e)}
        elif isinstance(e, InvalidToken):
            status = 400
            data = {"code": "INVALID_TOKEN", "message": str(e)}
        elif isinstance(e, ValueError):
            status = 400
            data = {"code": "INVALID_VALUE", "message": str(e)}
        elif isinstance(e, ExecutionConflict):
            status = 409
            data = {"code": "ALREADY_EXECUTING"}
        elif isinstance(e, TooManyRequests):
            status = 429
            data = {"code": "TOO_MANY_REQUESTS"}
        elif isinstance(e, AddressNotFound):
            status = 404
            data = {"code": "ADDRESS_NOT_FOUND", "message": str(e)}
        elif isinstance(e, BackupConflict):
            status = 409
            data = {"code": "BACKUP_CONFLICT", "message": str(e)}
        elif isinstance(e, BackupTransferFailed):
            status = 502
            data = {"code": "BACKUP_TRANSFER_FAILED", "message": str(e)}
        elif isinstance(e, UnsupportedBackupVersion):
            status = 409
            details = {}
            if e.remote_schema_revision is not None:
                details["remote_schema_revision"] = e.remote_schema_revision
            if e.remote_schema_hash is not None:
                details["remote_schema_hash"] = e.remote_schema_hash
            data = {"code": "UNSUPPORTED_BACKUP_VERSION", "message": str(e)}
            if details:
                data["details"] = details
        elif isinstance(e, UnsupportedBackupProtocol):
            status = 409
            data = {"code": "UNSUPPORTED_BACKUP_PROTOCOL", "message": str(e)}
        elif isinstance(e, MigrationAheadOfTime):
            status = 503
            data = {"code": "UNSUPPORTED_BACKUP_VERSION", "message": str(e)}
        elif isinstance(e, PermissionDenied):
            status = 403
            data = {"code": "PERMISSION_DENIED", "message": str(e)}
        elif isinstance(e, CloudAccessBlocked):
            status = 403
            data = {"code": "CLOUD_ACCESS_BLOCKED", "message": str(e)}
        elif isinstance(e, ExternalProviderAppNotLinked):
            status = 409
            data = {"code": "EXTERNAL_PROVIDER_APP_NOT_LINKED"}
        elif isinstance(e, ExternalProviderRedirectNotAllowed):
            status = 409
            data = {"code": "EXTERNAL_PROVIDER_REDIRECT_NOT_ALLOWED"}

        router.logger.exception(f"Error handling {method} {path}")

        reporter = getattr(router, "error_reporter", None)
        if reporter is not None and data["code"] == "UNEXPECTED_ERROR":
            reporter.capture_exception(
                original, tags={"http_method": method, "route": clean_path}
            )

        return _json_response(
            status,
            _to_jsonable(data),
            {"Content-Type": "application/json"},
        )
