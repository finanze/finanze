from typing import Optional

from quart import jsonify, request

from application.ports.error_reporter_port import ErrorReporterPort
from domain.data_init import DataEncryptedError, MigrationAheadOfTime
from domain.exception.exceptions import (
    INTEGRATION_SETUP_BAD_REQUEST_CODES,
    INTEGRATION_SETUP_UNAUTHORIZED_CODES,
    AddressNotFound,
    AIProviderError,
    AITaskFailed,
    AITaskFailure,
    BackupConflict,
    BenchmarkHistoryUnavailable,
    BackupTransferFailed,
    CloudAccessBlocked,
    CryptoAssetsUnavailable,
    EntityNotFound,
    ExecutionConflict,
    ExternalIntegrationRequired,
    ExternalLabelingUnavailable,
    ExternalProviderAppNotLinked,
    ExternalProviderRedirectNotAllowed,
    GoalAlreadyExists,
    GoalNotFound,
    IntegrationNotFound,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    InvalidBudgetLabel,
    InstrumentNotFound,
    InvalidGoal,
    InvalidInstrumentExposure,
    InvalidLabelingRule,
    InvalidProvidedCredentials,
    InvalidSavedCalculation,
    InvalidTemplateDefaultValue,
    InvalidToken,
    LabelingRuleNotFound,
    LabelNotFound,
    LocalModelError,
    LocalModelErrorCode,
    SavedCalculationNotFound,
    TemplateNotFound,
    TooManyRequests,
    TransactionNotFound,
    UnauthorizedToken,
    UnsupportedBackupProtocol,
    UnsupportedBackupVersion,
    NoUserLogged,
    PermissionDenied,
    ProtectedLabel,
    InvalidUserCredentials,
)

LOCAL_MODEL_ERROR_STATUSES = {
    LocalModelErrorCode.MISSING_SERVER_URL: 400,
    LocalModelErrorCode.INVALID_URL: 400,
    LocalModelErrorCode.INVALID_MODEL: 400,
    LocalModelErrorCode.INVALID_FILE: 400,
    LocalModelErrorCode.DOWNLOAD_FAILED: 400,
    LocalModelErrorCode.NOT_DELETABLE: 400,
    LocalModelErrorCode.UNSUPPORTED_MODEL: 400,
    LocalModelErrorCode.MODEL_NOT_FOUND: 404,
    LocalModelErrorCode.HUGGING_FACE_REPO_NOT_FOUND: 404,
    LocalModelErrorCode.IMPORT_UNSUPPORTED: 409,
    LocalModelErrorCode.INSUFFICIENT_SPACE: 507,
    LocalModelErrorCode.RUNTIME_FAILED: 500,
}


def build_unexpected_error_handler(error_reporter: Optional[ErrorReporterPort] = None):
    def handle_unexpected_error(e):
        original = getattr(e, "original_exception", e)

        if error_reporter:
            error_reporter.capture_exception(
                original,
                tags={
                    "http_method": request.method,
                    "route": str(request.url_rule) if request.url_rule else "unknown",
                },
            )

        return {"code": "UNEXPECTED_ERROR", "message": str(original)}, 500

    return handle_unexpected_error


def handle_invalid_authentication(e):
    return {"code": "INVALID_CREDENTIALS"}, 401


def handle_entity_not_found(e):
    return jsonify({"code": "ENTITY_NOT_FOUND", "message": str(e)}), 404


def handle_tx_not_found(e):
    return jsonify({"code": "TX_NOT_FOUND", "message": str(e)}), 404


def handle_label_not_found(e):
    return jsonify({"code": "LABEL_NOT_FOUND"}), 404


def handle_protected_label(e):
    return jsonify({"code": "PROTECTED_LABEL"}), 403


def handle_invalid_budget_label(e):
    return jsonify({"code": "INVALID_BUDGET_LABEL"}), 400


def handle_labeling_rule_not_found(e):
    return jsonify({"code": "LABELING_RULE_NOT_FOUND"}), 404


def handle_invalid_labeling_rule(e: InvalidLabelingRule):
    return jsonify({"code": "INVALID_LABELING_RULE", "message": e.details}), 400


def handle_external_labeling_unavailable(e: ExternalLabelingUnavailable):
    return jsonify({"code": "EXTERNAL_LABELING_UNAVAILABLE", "message": e.details}), 502


def handle_goal_not_found(e):
    return jsonify({"code": "GOAL_NOT_FOUND"}), 404


def handle_goal_already_exists(e):
    return jsonify({"code": "GOAL_ALREADY_EXISTS"}), 409


def handle_invalid_goal(e: InvalidGoal):
    return jsonify({"code": "INVALID_GOAL", "message": e.details}), 400


def handle_instrument_not_found(e):
    return jsonify({"code": "INSTRUMENT_NOT_FOUND"}), 404


def handle_invalid_instrument_exposure(e: InvalidInstrumentExposure):
    return jsonify({"code": "INVALID_INSTRUMENT_EXPOSURE", "message": e.details}), 400


def handle_saved_calculation_not_found(e):
    return jsonify({"code": "SAVED_CALCULATION_NOT_FOUND"}), 404


def handle_invalid_saved_calculation(e: InvalidSavedCalculation):
    return jsonify({"code": "INVALID_SAVED_CALCULATION", "message": e.details}), 400


def handle_benchmark_history_unavailable(e: BenchmarkHistoryUnavailable):
    return jsonify({"code": "BENCHMARK_UNAVAILABLE", "message": str(e)}), 503


def handle_crypto_assets_unavailable(e: CryptoAssetsUnavailable):
    return jsonify({"code": "CRYPTO_ASSETS_UNAVAILABLE", "message": str(e)}), 503


def handle_ai_provider_error(e: AIProviderError):
    return jsonify(
        {"code": "AI_PROVIDER_ERROR", "reason": e.code.value, "message": e.details}
    ), 502


def handle_ai_task_failed(e: AITaskFailed):
    status = 502 if e.code == AITaskFailure.MODEL_FAILED else 422
    return jsonify({"code": f"AI_{e.code.value}", "reason": e.reason}), status


def handle_invalid_login_credentials(e):
    return jsonify({"code": "INVALID_CREDENTIALS", "message": str(e)}), 401


def handle_invalid_credentials(e):
    return jsonify({"code": "INVALID_CREDENTIALS", "message": str(e)}), 400


def handle_user_not_logged(e):
    return jsonify({"code": "NOT_LOGGED"}), 401


def handle_value_error(e):
    return jsonify({"code": "INVALID_VALUE", "message": str(e)}), 400


def handle_execution_conflict(e):
    return jsonify({"code": "ALREADY_EXECUTING"}), 409


def handle_too_many_requests(e):
    return jsonify({"code": "TOO_MANY_REQUESTS"}), 429


def handle_address_not_found(e):
    return jsonify({"code": "ADDRESS_NOT_FOUND", "message": str(e)}), 404


def handle_integration_not_found(e):
    return jsonify({"code": "INTEGRATION_NOT_FOUND", "message": str(e)}), 404


def handle_integration_setup_error(e):
    if e.code in INTEGRATION_SETUP_UNAUTHORIZED_CODES:
        return jsonify({"code": e.code.value}), 401
    if e.code in INTEGRATION_SETUP_BAD_REQUEST_CODES:
        return jsonify({"code": e.code.value}), 400
    if e.code == IntegrationSetupErrorCode.UNREACHABLE:
        return jsonify({"code": e.code.value}), 502

    return jsonify({"code": e.code.value}), 500


def handle_required_integration(e: ExternalIntegrationRequired):
    return jsonify(
        {
            "code": "REQUIRED_INTEGRATION",
            "details": {"required": e.required_integrations},
        }
    ), 409


def handle_template_not_found(e):
    return jsonify({"code": "TEMPLATE_NOT_FOUND", "message": "Template not found"}), 404


def handle_invalid_template_default_value(e):
    return jsonify({"code": "INVALID_TEMPLATE_DEFAULT_VALUE", "message": str(e)}), 400


def handle_unauthorized_token(e):
    return jsonify(
        {"code": "UNAUTHORIZED_TOKEN", "message": "Token is invalid or expired"}
    ), 401


def handle_invalid_token(e):
    return jsonify({"code": "INVALID_TOKEN", "message": str(e)}), 400


def handle_backup_conflict(e):
    return jsonify({"code": "BACKUP_CONFLICT", "message": str(e)}), 409


def handle_backup_transfer_failed(e):
    return jsonify({"code": "BACKUP_TRANSFER_FAILED", "message": str(e)}), 502


def handle_unsupported_backup_version(e: UnsupportedBackupVersion):
    details = {}
    if e.remote_schema_revision is not None:
        details["remote_schema_revision"] = e.remote_schema_revision
    if e.remote_schema_hash is not None:
        details["remote_schema_hash"] = e.remote_schema_hash
    payload = {"code": "UNSUPPORTED_BACKUP_VERSION", "message": str(e)}
    if details:
        payload["details"] = details
    return jsonify(payload), 409


def handle_unsupported_backup_protocol(e: UnsupportedBackupProtocol):
    return jsonify({"code": "UNSUPPORTED_BACKUP_PROTOCOL", "message": str(e)}), 409


def handle_migration_ahead_of_time(e: MigrationAheadOfTime):
    return jsonify({"code": "UNSUPPORTED_BACKUP_VERSION", "message": str(e)}), 503


def handle_permission_denied(e):
    return jsonify({"code": "PERMISSION_DENIED", "message": str(e)}), 403


def handle_cloud_access_blocked(e):
    return jsonify({"code": "CLOUD_ACCESS_BLOCKED", "message": str(e)}), 403


def handle_external_provider_app_not_linked(e):
    return jsonify({"code": "EXTERNAL_PROVIDER_APP_NOT_LINKED"}), 409


def handle_external_provider_redirect_not_allowed(e):
    return jsonify({"code": "EXTERNAL_PROVIDER_REDIRECT_NOT_ALLOWED"}), 409


def handle_local_model_error(e: LocalModelError):
    return jsonify(
        {"code": e.code.value, "message": e.details}
    ), LOCAL_MODEL_ERROR_STATUSES.get(e.code, 502)


def register_exception_handlers(
    app, error_reporter: Optional[ErrorReporterPort] = None
):
    app.register_error_handler(EntityNotFound, handle_entity_not_found)
    app.register_error_handler(TransactionNotFound, handle_tx_not_found)
    app.register_error_handler(LabelNotFound, handle_label_not_found)
    app.register_error_handler(ProtectedLabel, handle_protected_label)
    app.register_error_handler(InvalidBudgetLabel, handle_invalid_budget_label)
    app.register_error_handler(LabelingRuleNotFound, handle_labeling_rule_not_found)
    app.register_error_handler(InvalidLabelingRule, handle_invalid_labeling_rule)
    app.register_error_handler(
        ExternalLabelingUnavailable, handle_external_labeling_unavailable
    )
    app.register_error_handler(AIProviderError, handle_ai_provider_error)
    app.register_error_handler(AITaskFailed, handle_ai_task_failed)
    app.register_error_handler(GoalNotFound, handle_goal_not_found)
    app.register_error_handler(GoalAlreadyExists, handle_goal_already_exists)
    app.register_error_handler(InvalidGoal, handle_invalid_goal)
    app.register_error_handler(InstrumentNotFound, handle_instrument_not_found)
    app.register_error_handler(
        InvalidInstrumentExposure, handle_invalid_instrument_exposure
    )
    app.register_error_handler(
        SavedCalculationNotFound, handle_saved_calculation_not_found
    )
    app.register_error_handler(
        InvalidSavedCalculation, handle_invalid_saved_calculation
    )
    app.register_error_handler(
        BenchmarkHistoryUnavailable, handle_benchmark_history_unavailable
    )
    app.register_error_handler(
        CryptoAssetsUnavailable, handle_crypto_assets_unavailable
    )
    app.register_error_handler(InvalidProvidedCredentials, handle_invalid_credentials)
    app.register_error_handler(InvalidUserCredentials, handle_invalid_login_credentials)
    app.register_error_handler(DataEncryptedError, handle_user_not_logged)
    app.register_error_handler(NoUserLogged, handle_user_not_logged)
    app.register_error_handler(ExecutionConflict, handle_execution_conflict)
    app.register_error_handler(TooManyRequests, handle_too_many_requests)
    app.register_error_handler(AddressNotFound, handle_address_not_found)
    app.register_error_handler(IntegrationSetupError, handle_integration_setup_error)
    app.register_error_handler(IntegrationNotFound, handle_integration_not_found)
    app.register_error_handler(ExternalIntegrationRequired, handle_required_integration)
    app.register_error_handler(TemplateNotFound, handle_template_not_found)
    app.register_error_handler(
        InvalidTemplateDefaultValue, handle_invalid_template_default_value
    )
    app.register_error_handler(UnauthorizedToken, handle_unauthorized_token)
    app.register_error_handler(InvalidToken, handle_invalid_token)
    app.register_error_handler(BackupConflict, handle_backup_conflict)
    app.register_error_handler(BackupTransferFailed, handle_backup_transfer_failed)
    app.register_error_handler(
        UnsupportedBackupVersion, handle_unsupported_backup_version
    )
    app.register_error_handler(
        UnsupportedBackupProtocol, handle_unsupported_backup_protocol
    )
    app.register_error_handler(MigrationAheadOfTime, handle_migration_ahead_of_time)
    app.register_error_handler(PermissionDenied, handle_permission_denied)
    app.register_error_handler(CloudAccessBlocked, handle_cloud_access_blocked)
    app.register_error_handler(LocalModelError, handle_local_model_error)
    app.register_error_handler(
        ExternalProviderAppNotLinked, handle_external_provider_app_not_linked
    )
    app.register_error_handler(
        ExternalProviderRedirectNotAllowed,
        handle_external_provider_redirect_not_allowed,
    )

    app.register_error_handler(500, build_unexpected_error_handler(error_reporter))
    app.register_error_handler(401, handle_invalid_authentication)
