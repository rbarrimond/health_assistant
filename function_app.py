"""Azure Functions app - HTTP adapter for FIT parsing and health analytics.

This module serves as the HTTP layer, delegating all business logic to handlers
in TrainingAnalyticsPlatform.handlers. All endpoints are thin wrappers that:
1. Parse HTTP request
2. Call appropriate handler
3. Return JSON response
"""

import logging
import os
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, cast

import azure.functions as func
from TrainingAnalyticsPlatform.platform import health_auth, provider_security

from TrainingAnalyticsPlatform.platform.http_constants import (
    API_DOCS_DIR,
    ENV_PLUGIN_CONTACT_EMAIL,
    ENV_PLUGIN_LEGAL_URL,
    ENV_PLUGIN_LOGO_URL,
    ERR_INVALID_JSON,
    HTML_CONTENT_TYPE,
    INTERNAL_SERVER_ERROR,
    TEXT_PLAIN_CONTENT_TYPE,
)
from TrainingAnalyticsPlatform.storage.backup_exporter import BackupExporter
from TrainingAnalyticsPlatform.platform.dependencies import dependencies
from TrainingAnalyticsPlatform.platform.config import Config
from TrainingAnalyticsPlatform.platform.logging_setup import setup_logging
from TrainingAnalyticsPlatform.platform.http_utils import (
    gzip_encode_response_body,
    extract_correlation_context,
    json_response as base_json_response,
    public_base_url,
)
from TrainingAnalyticsPlatform.handlers import (
    FitPayloadIngestionHandler,
    OneDriveSyncRequest,
    OneDriveResetRequest,
    build_onedrive_sync_request,
    QueryHandler,
    PhysiometricsHandler,
    ConfigHandler,
    HealthHandler,
    AgentMemoryHandler,
)
from TrainingAnalyticsPlatform.handlers.garmin_sync_handler import GarminSyncRequest
from TrainingAnalyticsPlatform.handlers.wellness_sync import (
    WithingsWellnessService as WithingsHandler,
)
from TrainingAnalyticsPlatform.handlers.request_models import (
    PhysiometricsUpdateRequest,
    WithingsWebhookRequest,
    GarminPhysiometricsSyncRequest,
    IntervalsSyncRequest,
    WeeklyRollupComputeRequest,
    default_athlete_id,
)
from TrainingAnalyticsPlatform.platform.function_utils import (
    endpoint,
    parse_ingest_payload,
)

logger = logging.getLogger(__name__)
setup_logging()

app = func.FunctionApp()


def _json_response(req: func.HttpRequest, *args: Any, **kwargs: Any) -> func.HttpResponse:
    """Return JSON response with request-aware gzip negotiation."""
    kwargs.setdefault("req", req)
    return base_json_response(*args, **kwargs)


def _http_response(req: func.HttpRequest, body: Any, **kwargs: Any) -> func.HttpResponse:
    """Return generic HTTP response with request-aware gzip negotiation for byte payloads."""
    payload = body
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    elif isinstance(payload, bytearray):
        payload = bytes(payload)

    response_headers = dict(kwargs.pop("headers", {}) or {})
    if isinstance(payload, bytes):
        payload, gzip_headers = gzip_encode_response_body(payload, req=req)
        for key, value in gzip_headers.items():
            response_headers.setdefault(key, value)

    return func.HttpResponse(payload, headers=response_headers, **kwargs)

ONEDRIVE_SYNC_TIMER_SCHEDULE = os.getenv("ONEDRIVE_SYNC_TIMER_SCHEDULE", "0 0 0 * * 1")
GARMIN_SYNC_TIMER_SCHEDULE = os.getenv("GARMIN_SYNC_TIMER_SCHEDULE", "0 0 3 * * 1")
GARMIN_PHYSIOMETRICS_SYNC_TIMER_SCHEDULE = os.getenv(
    "GARMIN_PHYSIOMETRICS_SYNC_TIMER_SCHEDULE",
    "0 30 3 * * 1",
)
INTERVALS_SYNC_TIMER_SCHEDULE = os.getenv("INTERVALS_SYNC_TIMER_SCHEDULE", "0 0 2 * * 1")
DEFERRED_RETRY_QUEUE_NAME = os.getenv("DEFERRED_RETRY_QUEUE_NAME", "rate-limit-deferrals")
ONEDRIVE_ASYNC_QUEUE_NAME = os.getenv("ONEDRIVE_ASYNC_QUEUE_NAME", "async-ingestion")

def _should_run_startup_warmup() -> bool:
    return (
        os.getenv("SKIP_FUNCTION_APP_WARMUP") != "1"
        and bool(os.getenv("FUNCTIONS_WORKER_RUNTIME"))
    )


if _should_run_startup_warmup():
    dependencies.warmup()

# ============================================================================
# OAuth state is shared across workers and consumed once.
# ============================================================================

def _extract_request_id(req: func.HttpRequest) -> str | None:
    """Extract request identifier from inbound headers when present."""
    request_id = (
        req.headers.get("x-request-id")
        or req.headers.get("x-ms-client-request-id")
        or req.headers.get("x-ms-request-id")
    )
    if request_id is None:
        return None
    normalized = request_id.strip()
    return normalized or None


def _get_request_json_body(req: func.HttpRequest) -> dict[str, Any]:
    """Return JSON body for POST requests, falling back to an empty dict."""
    try:
        if req.method != "POST":
            return {}
        payload = req.get_json()
        return payload if isinstance(payload, dict) else {}
    except ValueError:
        return {}


def _run_weekly_presync_for_athletes(
    athlete_ids: list[str], *, enabled: bool
) -> Dict[str, Any]:
    """Run weekly pre-sync across target athletes with fail-fast semantics."""
    if not enabled:
        return {
            "enabled": False,
            "status": "skipped",
            "message": "Pre-sync disabled by request",
            "athletes": [],
        }

    unique_athletes = sorted(set(athlete_ids))
    athlete_results = []
    lookback_days = None
    for athlete_id in unique_athletes:
        outcome = dependencies.weekly_rollup_pre_sync_service.run(
            athlete_id=athlete_id,
            enabled=True,
        )
        if lookback_days is None:
            lookback_days = outcome.get("lookback_days")
        athlete_results.append(
            {
                "athlete_id": athlete_id,
                **outcome,
            }
        )
        if outcome.get("status") != "success":
            return {
                "enabled": True,
                "lookback_days": lookback_days,
                "status": "failed",
                "message": "Weekly rollup pre-sync failed; computation aborted",
                "athletes": athlete_results,
            }

    return {
        "enabled": True,
        "lookback_days": lookback_days,
        "status": "success",
        "message": "Weekly rollup pre-sync completed",
        "athletes": athlete_results,
    }


def _process_deferred_retry_message(message_body: str) -> None:
    """Delegate deferred retry processing to domain executor."""
    dependencies.deferred_retry_executor.process_message(message_body)


def _process_async_ingestion_message(message_body: str) -> None:
    """Delegate async ingestion processing to domain executor."""
    dependencies.async_ingestion_executor.process_message(message_body)


@app.queue_trigger(
    arg_name="msg",
    queue_name=DEFERRED_RETRY_QUEUE_NAME,
    connection="AzureWebJobsStorage",
)
def process_deferred_retry(msg: func.QueueMessage) -> None:
    """Process deferred retry work items once they become visible in queue."""
    _process_deferred_retry_message(msg.get_body().decode("utf-8"))


@app.queue_trigger(
    arg_name="msg",
    queue_name=ONEDRIVE_ASYNC_QUEUE_NAME,
    connection="AzureWebJobsStorage",
)
def process_async_ingestion(msg: func.QueueMessage) -> None:
    """Process async ingestion queue work items."""
    _process_async_ingestion_message(msg.get_body().decode("utf-8"))


@app.route(
    route="api/async/operations/status",
    methods=["GET"],
    auth_level=func.AuthLevel.FUNCTION,
)
@endpoint
def get_async_operation_status(req: func.HttpRequest) -> func.HttpResponse:
    """Return async ingestion operation state by athlete and operation id."""
    athlete_id = req.params.get("athlete_id") or "rob"
    operation_id = req.params.get("operation_id")

    if not operation_id:
        return _json_response(req, {"error": "operation_id is required"}, 400)

    state = dependencies.storage.async_operations.get_state(
        athlete_id=athlete_id,
        operation_id=operation_id,
    )
    if state is None:
        return _json_response(req, 
            {
                "error": "Operation not found",
                "athlete_id": athlete_id,
                "operation_id": operation_id,
            },
            404,
        )

    response_body: Dict[str, Any] = {
        "athlete_id": state.athlete_id,
        "operation_id": state.row_key,
        "source": state.source,
        "lookback_days": state.lookback_days,
        "status": state.status,
        "mode": state.mode,
        "queued_at_utc": state.queued_at_utc,
        "created_at_utc": state.created_at_utc,
        "updated_at_utc": state.updated_at_utc,
        "request_id": state.request_id,
        "correlation_id": state.correlation_id,
        "context": state.context,
        "result": state.result,
    }
    if state.error is not None:
        response_body["error"] = state.error
    if state.status == "failed":
        response_body["error_code"] = "OPERATIONAL_ERROR"

    return _json_response(req, response_body, 200)

# ============================================================================
# FIT File Upload Endpoints
# ============================================================================

@app.route(route="api/process_fit", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def process_fit_files(req: func.HttpRequest) -> func.HttpResponse:
    """Process FIT file upload from base64 content.

    Request body:
    {
        "file_content_b64": "base64encodedcontent",
        "source_file_name": "filename.fit",
        "athlete_id": "rob" (defaults to "rob"),
        "source_item_id": "optional-id",
        "source_file_path": "optional-path",
        "source_drive_id": "optional-drive-id",
        "source_etag": "optional-etag",
        "source_ctag": "optional-ctag",
        "source_quickxor_hash": "optional-quickxor-hash",
        "source_modified_at_utc": "optional-utc-timestamp",
        "file_sha256": "optional-sha256",
        "file_size_bytes": 12345
    }
    """
    body = parse_ingest_payload(req)

    handler = FitPayloadIngestionHandler(dependencies.storage)
    response, status = handler.handle(body)
    return _json_response(req, cast(Dict[str, Any], response), status)


# ============================================================================
# OneDrive Sync Endpoints
# ============================================================================

@app.route(route="api/onedrive/authorize", methods=["GET"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def onedrive_authorize(req: func.HttpRequest) -> func.HttpResponse:
    """Generate OneDrive OAuth authorization URL."""
    athlete_id = req.params.get("athlete_id", provider_security.athlete())
    if athlete_id != provider_security.athlete():
        return func.HttpResponse(status_code=403)
    state = secrets.token_urlsafe(32)
    provider_security.remember("onedrive", state)
    service = dependencies.onedrive_service

    return _json_response(req, 
        {
            "authorization_url": service.build_authorize_url(state=state),
            "athlete_id": athlete_id,
            "state": state,
        },
        200,
    )


@app.route(route="api/onedrive/callback", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
@endpoint
def onedrive_callback(req: func.HttpRequest) -> func.HttpResponse:
    """Handle OneDrive OAuth callback and persist tokens."""
    code = req.params.get("code")
    state = req.params.get("state")

    if not code:
        return _http_response(
            req,
            "Missing authorization code",
            status_code=400,
            mimetype=TEXT_PLAIN_CONTENT_TYPE,
        )

    if req.params.get("athlete_id") or not provider_security.consume("onedrive", state):
        return func.HttpResponse("Invalid or expired authorization state", status_code=400)
    athlete_id = provider_security.athlete()

    service = dependencies.onedrive_service
    service.complete_authorization(athlete_id=athlete_id, code=code)

    success_html = (
        "<html><body><h1>Success!</h1>"
        f"<p>OneDrive connected for athlete {athlete_id}.</p>"
        "<p>You can close this window and return to the app.</p>"
        "</body></html>"
    )
    return _http_response(
        req,
        success_html,
        status_code=200,
        mimetype=HTML_CONTENT_TYPE,
    )


@app.route(route="api/onedrive/sync", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def onedrive_sync_http(req: func.HttpRequest) -> func.HttpResponse:
    """HTTP-triggered OneDrive sync."""
    try:
        body = req.get_json() if req.method == "POST" else {}
    except ValueError:
        body = {}

    body_dict = body if isinstance(body, dict) else {}
    correlation = extract_correlation_context(req)
    request_id = _extract_request_id(req)
    body_dict.setdefault("correlation_id", correlation["correlation_id"])
    if request_id is not None:
        body_dict.setdefault("request_id", request_id)

    sync_req = OneDriveSyncRequest(body_dict, dict(req.params))
    handler = dependencies.onedrive_service
    response, status = handler.handle(sync_req)

    return _json_response(req, response, status)


@app.route(route="api/onedrive/sync/reset", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def onedrive_sync_reset_http(req: func.HttpRequest) -> func.HttpResponse:
    """HTTP-triggered OneDrive delta reset."""
    try:
        body = req.get_json() if req.method == "POST" else {}
    except ValueError:
        body = {}

    reset_req = OneDriveResetRequest(body, dict(req.params))
    handler = dependencies.onedrive_service
    response, status = handler.handle_reset(reset_req)

    return _json_response(req, response, status)


@app.timer_trigger(arg_name="timer", schedule=ONEDRIVE_SYNC_TIMER_SCHEDULE)
def onedrive_sync_timer(timer: func.TimerRequest) -> None:
    """Timer-triggered OneDrive sync."""
    if timer.past_due:
        logger.warning(
            "timer_event",
            extra={
                "event_name": "timer.past_due",
                "timer_name": "onedrive_sync_timer",
            },
        )

    try:
        athlete_id = os.getenv("DEFAULT_ATHLETE_ID", "rob")
        handler = dependencies.onedrive_service

        # Use handler with sync mode (async=False) to prevent thread leaks
        # Timer triggers must complete synchronously and return cleanly
        sync_req = build_onedrive_sync_request(
            athlete_id=athlete_id,
            async_mode=False,
        )
        response, status = handler.handle(sync_req)

        if status == 200:
            logger.info(
                "timer_event",
                extra={
                    "event_name": "timer.success",
                    "timer_name": "onedrive_sync_timer",
                    "status_code": status,
                },
            )
        else:
            logger.warning(
                "timer_event",
                extra={
                    "event_name": "timer.warning",
                    "timer_name": "onedrive_sync_timer",
                    "status_code": status,
                    "response": response,
                },
            )

    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.exception(
            "timer_event",
            extra={
                "event_name": "timer.error",
                "timer_name": "onedrive_sync_timer",
                "error": str(exc),
            },
        )
    finally:
        logger.debug(
            "timer_event",
            extra={
                "event_name": "timer.completed",
                "timer_name": "onedrive_sync_timer",
            },
        )


# ============================================================================
# Planning & Semantic Analysis Endpoints
# ============================================================================

@app.route(route="api/planning/context", methods=["GET"])
@endpoint
def planning_context(req: func.HttpRequest) -> func.HttpResponse:
    """Get planning context for training decisions."""
    athlete_id = req.params.get("athlete_id", "rob")
    days = int(req.params.get("days", "45"))
    days = max(1, min(days, 365))
    force = req.params.get("force", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

    pre_sync = dependencies.planning_context_pre_sync_service.run(
        athlete_id=athlete_id,
        days=days,
        force=force,
    )
    logger.info(
        "Planning context JIT pre-sync completed",
        extra={
            "athlete_id": athlete_id,
            "days": days,
            "force": force,
            "pre_sync_status": pre_sync.get("status"),
        },
    )

    handler = QueryHandler(dependencies.workout_service, dependencies.planning_service, dependencies.rollup_service, dependencies.analysis_service)
    context, status = handler.query_planning_context(athlete_id, days)

    return _json_response(req, context, status)


@app.route(route="api/workouts", methods=["GET"])
@endpoint
def list_workouts(req: func.HttpRequest) -> func.HttpResponse:
    """Query workouts with filters."""
    athlete_id = req.params.get("athlete_id", "rob")
    since = req.params.get("since")
    until = req.params.get("until")
    sport = req.params.get("sport")
    limit = int(req.params.get("limit", "50"))
    limit = max(1, min(limit, 200))

    handler = QueryHandler(dependencies.workout_service, dependencies.planning_service, dependencies.rollup_service, dependencies.analysis_service)
    workouts, status = handler.query_athlete_workouts(
        athlete_id,
        limit=limit,
        since=since,
        until=until,
        sport=sport,
    )

    return _json_response(req, {
        "athlete_id": athlete_id,
        "count": len(workouts),
        "workouts": workouts,
    }, status)


@app.route(route="api/workouts/{workout_id}", methods=["GET"])
@endpoint
def get_workout_detail(req: func.HttpRequest) -> func.HttpResponse:
    """Get detailed workout data with optional lap summaries."""
    athlete_id = req.params.get("athlete_id", "rob")
    workout_id = req.route_params.get("workout_id")
    include_laps = req.params.get("laps", "false").lower() in {"1", "true", "yes", "y"}
    include_developer_fields = req.params.get("developer_fields", "false").lower() in {
        "1", "true", "yes", "y"
    }

    if not workout_id:
        return _json_response(req, {"error": "workout_id required in route"}, 400)

    handler = QueryHandler(dependencies.workout_service, dependencies.planning_service, dependencies.rollup_service, dependencies.analysis_service)
    workout, status = handler.query_workout_detail(
        athlete_id,
        workout_id,
        include_laps=include_laps,
        include_developer_fields=include_developer_fields,
    )

    return _json_response(req, workout, status)


@app.route(route="api/workouts/{workout_id}/laps/{lap_index}", methods=["GET"])
@endpoint
def get_workout_lap_detail(req: func.HttpRequest) -> func.HttpResponse:
    """Get lap summary and records for a specific workout lap."""
    athlete_id = req.params.get("athlete_id", "rob")
    workout_id = req.route_params.get("workout_id")
    lap_index = req.route_params.get("lap_index")

    if not workout_id:
        return _json_response(req, {"error": "workout_id required in route"}, 400)

    if lap_index is None:
        return _json_response(req, {"error": "lap_index required in route"}, 400)

    try:
        lap_index_int = int(lap_index)
    except ValueError:
        return _json_response(req, {"error": "lap_index must be an integer"}, 400)

    handler = QueryHandler(dependencies.workout_service, dependencies.planning_service, dependencies.rollup_service, dependencies.analysis_service)
    lap, status = handler.query_workout_lap_detail(
        athlete_id,
        workout_id,
        lap_index_int,
    )

    return _json_response(req, lap, status)


@app.route(
    route="api/workouts/{workout_id}/recalculated",
    methods=["GET"],
    auth_level=func.AuthLevel.FUNCTION
)
@endpoint
def get_workout_recalculated(req: func.HttpRequest) -> func.HttpResponse:
    """Recalculate workout zones with override FTP/LTHR (placeholder endpoint)."""
    workout_id = req.route_params.get("workout_id")
    ftp_watts = req.params.get("ftp_watts")
    lthr_bpm = req.params.get("lthr_bpm")

    # Placeholder response - endpoint not yet implemented
    response = {
        "message": "Not implemented",
        "workout_id": workout_id,
        "physiometrics_override": {
            "ftp_watts": float(ftp_watts) if ftp_watts else None,
            "lthr_bpm": float(lthr_bpm) if lthr_bpm else None
        }
    }

    return _json_response(req, response, 501)


@app.route(route="api/analysis/zones", methods=["GET"])
@endpoint
def zone_distribution(req: func.HttpRequest) -> func.HttpResponse:
    """Get time-in-zone distribution for planning."""
    athlete_id = req.params.get("athlete_id", "rob")
    days = int(req.params.get("days", "30"))
    days = max(1, min(days, 365))

    handler = QueryHandler(dependencies.workout_service, dependencies.planning_service, dependencies.rollup_service, dependencies.analysis_service)
    zones, status = handler.query_training_zones(athlete_id, days)

    return _json_response(req, zones, status)


@app.route(route="api/analysis/efficiency", methods=["GET"])
@endpoint
def efficiency_trends(req: func.HttpRequest) -> func.HttpResponse:
    """Get aerobic efficiency and decoupling trends."""
    athlete_id = req.params.get("athlete_id", "rob")
    days = int(req.params.get("days", "90"))
    days = max(1, min(days, 365))

    handler = QueryHandler(dependencies.workout_service, dependencies.planning_service, dependencies.rollup_service, dependencies.analysis_service)
    trends, status = handler.query_efficiency_trends(athlete_id, days)

    return _json_response(req, trends, status)


@app.route(route="api/rollups/weekly", methods=["GET"])
@endpoint
def weekly_rollups(req: func.HttpRequest) -> func.HttpResponse:
    """Get weekly rollup data."""
    athlete_id = req.params.get("athlete_id", "rob")
    weeks = int(req.params.get("weeks", "16"))
    weeks = max(1, min(weeks, 52))

    handler = QueryHandler(dependencies.workout_service, dependencies.planning_service, dependencies.rollup_service, dependencies.analysis_service)
    rollups, status = handler.query_weekly_rollups(athlete_id, weeks)

    return _json_response(req, rollups, status)


# ============================================================================
# Health Check & Plugin Manifest Endpoints
# ============================================================================

@app.route(route="api/health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
@endpoint(
    response_kind="json",
    error_status=503,
    error_body=lambda exc: {"status": "degraded", "error": "Health check failed"},
)
def health_check(req: func.HttpRequest) -> func.HttpResponse:  # pylint: disable=unused-argument
    """Health check endpoint with dependency verification."""
    handler = HealthHandler(dependencies.storage, API_DOCS_DIR)
    result, status = handler.check_health()

    # Add timestamp
    result["timestamp"] = datetime.now(timezone.utc).isoformat()

    return _json_response(req, result, status)


@app.route(route="api/.well-known/ai-plugin.json", methods=["GET"])
@endpoint(
    response_kind="json",
    error_body=lambda exc: {"error": "Failed to load plugin manifest"},
)
def serve_ai_plugin_manifest(req: func.HttpRequest) -> func.HttpResponse:
    """Serve ChatGPT Actions plugin manifest with dynamic OpenAPI URL."""
    base_url = public_base_url(req)

    env_overrides = {
        k: v for k, v in {
            "logo_url": os.getenv(ENV_PLUGIN_LOGO_URL),
            "contact_email": os.getenv(ENV_PLUGIN_CONTACT_EMAIL),
            "legal_info_url": os.getenv(ENV_PLUGIN_LEGAL_URL)
        }.items() if v is not None
    }

    handler = HealthHandler(dependencies.storage, API_DOCS_DIR)
    result, status = handler.get_plugin_manifest(base_url, env_overrides)

    return _json_response(req, result, status)


@app.route(route="api/openapi.yaml", methods=["GET"])
@endpoint(
    response_kind="text",
    error_body=lambda exc: INTERNAL_SERVER_ERROR,
)
def serve_openapi_spec(req: func.HttpRequest) -> func.HttpResponse:
    """Serve OpenAPI specification with dynamic server URL."""
    base_url = public_base_url(req)

    handler = HealthHandler(dependencies.storage, API_DOCS_DIR)
    spec_body, status = handler.get_openapi_spec(base_url)

    return _http_response(req, spec_body, status_code=status, mimetype="application/x-yaml")


@app.route(route="api/logo.svg", methods=["GET"])
@endpoint(
    response_kind="text",
    error_body=lambda exc: "Error loading logo",
)
def serve_logo(req: func.HttpRequest) -> func.HttpResponse:  # pylint: disable=unused-argument
    """Serve the Health Assistant logo."""
    handler = HealthHandler(dependencies.storage, API_DOCS_DIR)
    logo_body, status = handler.get_logo()

    return _http_response(req, logo_body, status_code=status, mimetype="image/svg+xml")


# ============================================================================
# Physiometrics Endpoints
# ============================================================================

@app.route(route="api/physiometrics/current", methods=["GET"])
@endpoint
def get_current_physiometrics(req: func.HttpRequest) -> func.HttpResponse:
    """Get current physiometric values for an athlete."""
    athlete_id = req.params.get("athlete_id", "rob")

    handler = PhysiometricsHandler(dependencies.physiometrics_service)
    result, status = handler.get_current(athlete_id)

    return _json_response(req, result, status)


@app.route(route="api/physiometrics/history", methods=["GET"])
@endpoint
def get_physiometrics_history(req: func.HttpRequest) -> func.HttpResponse:
    """Get time-series physiometrics data."""
    athlete_id = req.params.get("athlete_id", "rob")
    days = int(req.params.get("days", "90"))

    metrics_param = req.params.get("metrics")
    metrics = [metric.strip() for metric in metrics_param.split(",") if metric.strip()] if metrics_param else None

    handler = PhysiometricsHandler(dependencies.physiometrics_service)
    result, status = handler.get_history(athlete_id, days, metrics)

    return _json_response(req, result, status)


@app.route(route="api/physiometrics/update", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def update_physiometrics(req: func.HttpRequest) -> func.HttpResponse:
    """Update physiometric values (single metric or bulk)."""
    try:
        req_body = req.get_json()
    except ValueError:
        return _json_response(req, {"error": ERR_INVALID_JSON}, 400)

    update_request = PhysiometricsUpdateRequest.from_payload(req_body)

    if not (update_request.has_single_metric or update_request.has_bulk_metrics):
        return _json_response(req, 
            {"error": "Either 'metric'+'value' or 'metrics' dict required"}, 400
        )

    handler = PhysiometricsHandler(dependencies.physiometrics_service)
    if update_request.has_single_metric:
        assert update_request.athlete_id is not None
        assert update_request.metric is not None
        result, status = handler.update_metric(
            athlete_id=update_request.athlete_id,
            metric=update_request.metric,
            value=update_request.value,
            effective_date=update_request.effective_date,
            source=update_request.source,
        )
    else:
        assert update_request.athlete_id is not None
        assert update_request.metrics is not None
        result, status = handler.update_metrics(
            athlete_id=update_request.athlete_id,
            metrics=cast(Dict[str, float], update_request.metrics),
            effective_date=update_request.effective_date,
            source=update_request.source,
        )

    return _json_response(req, result, status)


# ============================================================================
# Training State Endpoints (On-Demand Projections)
# ============================================================================

@app.route(route="api/training-state/current", methods=["GET"])
@endpoint
def get_current_training_state(req: func.HttpRequest) -> func.HttpResponse:
    """Get current training state (computed on-demand from Workouts + Physiometrics).
    
    IMPORTANT: TrainingState is NOT stored - computed fresh for each request.
    
    Returns:
        - cts_rolling_7d, cts_rolling_28d (chronic training stress)
        - ats_rolling (acute training stress)
        - fatigue_index (ATS/CTS ratio)
        - readiness_score, garmin_readiness_score
    """
    athlete_id = req.params.get("athlete_id", "rob")

    handler = PhysiometricsHandler(dependencies.physiometrics_service)
    result, status = handler.get_training_state_current(athlete_id)

    return _json_response(req, result, status)


@app.route(route="api/training-state/history", methods=["GET"])
@endpoint
def get_training_state_history(req: func.HttpRequest) -> func.HttpResponse:
    """Get training state history (computed on-demand for date range).
    
    IMPORTANT: TrainingState is NOT stored - computed fresh for each request.
    
    Args:
        athlete_id: Athlete identifier (default: "rob")
        days: Number of days to look back (default: 45, max: 90)
        since: Optional inclusive start date (YYYY-MM-DD)
        until: Optional inclusive end date (YYYY-MM-DD)
    
    Returns:
        List of daily training state snapshots with rolling TSS and fatigue metrics.
    """
    athlete_id = req.params.get("athlete_id", "rob")
    try:
        days = int(req.params.get("days", "45"))
    except ValueError:
        return _json_response(req, {"error": "days must be an integer >= 0"}, 400)
    since = req.params.get("since")
    until = req.params.get("until")

    handler = PhysiometricsHandler(dependencies.physiometrics_service)
    result, status = handler.get_training_state_history(
        athlete_id,
        days=days,
        since=since,
        until=until,
    )

    return _json_response(req, result, status)


# ============================================================================
# Agent Memory Endpoints
# ============================================================================

@app.route(route="api/agent/context", methods=["GET"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def get_agent_context(req: func.HttpRequest) -> func.HttpResponse:
    """Get complete agent context (preferences + non-archived observations).
    
    Use this at conversation start to provide context to the GPT agent.
    """
    athlete_id = req.params.get("athlete_id", "rob")
    status_filter = req.params.get("status")

    handler = AgentMemoryHandler(dependencies.storage)
    result, status = handler.get_context(athlete_id, status_filter)

    return _json_response(req, result, status)


@app.route(route="api/agent/preferences", methods=["GET"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def get_agent_preferences(req: func.HttpRequest) -> func.HttpResponse:
    """Get user preferences for the agent."""
    athlete_id = req.params.get("athlete_id", "rob")
    status_filter = req.params.get("status")
    limit = int(req.params.get("limit", "20"))

    handler = AgentMemoryHandler(dependencies.storage)
    result, status = handler.get_preferences(athlete_id, status_filter, limit)

    return _json_response(req, result, status)


@app.route(route="api/agent/preferences", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def update_agent_preferences(req: func.HttpRequest) -> func.HttpResponse:
    """Update user preferences for the agent."""
    try:
        req_body = req.get_json()
    except ValueError:
        return _json_response(req, {"error": ERR_INVALID_JSON}, 400)

    athlete_id = req_body.get("athlete_id", "rob")
    category = req_body.get("category")
    summary = req_body.get("summary")
    details = req_body.get("details")
    priority = req_body.get("priority", "normal")
    status = req_body.get("status", "active")

    handler = AgentMemoryHandler(dependencies.storage)
    result, status = handler.add_preference(
        athlete_id=athlete_id,
        category=category,
        summary=summary,
        details=details,
        priority=priority,
        status=status
    )

    return _json_response(req, result, status)


@app.route(route="api/agent/preferences/{preference_id}", methods=["PATCH"],
           auth_level=func.AuthLevel.FUNCTION)
@endpoint
def update_agent_preference(req: func.HttpRequest) -> func.HttpResponse:
    """Update a preference (status, summary, details, etc.)."""
    preference_id = req.route_params.get("preference_id")
    if not preference_id:
        return _json_response(req, {"error": "preference_id required in route"}, 400)

    try:
        req_body = req.get_json()
    except ValueError:
        return _json_response(req, {"error": ERR_INVALID_JSON}, 400)

    athlete_id = req_body.get("athlete_id", "rob")

    handler = AgentMemoryHandler(dependencies.storage)
    result, status_code = handler.update_preference(
        athlete_id=athlete_id,
        preference_id=preference_id,
        updates=req_body
    )

    return _json_response(req, result, status_code)


@app.route(route="api/agent/observations", methods=["GET"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def list_agent_observations(req: func.HttpRequest) -> func.HttpResponse:
    """List observations for an athlete."""
    athlete_id = req.params.get("athlete_id", "rob")
    status_filter = req.params.get("status")
    limit = int(req.params.get("limit", "20"))

    handler = AgentMemoryHandler(dependencies.storage)
    result, status = handler.list_observations(athlete_id, status_filter, limit)

    return _json_response(req, result, status)


@app.route(route="api/agent/observations", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def add_agent_observation(req: func.HttpRequest) -> func.HttpResponse:
    """Add a new observation for the agent."""
    try:
        req_body = req.get_json()
    except ValueError:
        return _json_response(req, {"error": ERR_INVALID_JSON}, 400)

    athlete_id = req_body.get("athlete_id", "rob")
    category = req_body.get("category")
    summary = req_body.get("summary")
    details = req_body.get("details")
    workout_ids = req_body.get("workout_ids", [])
    priority = req_body.get("priority", "normal")
    expires_days = req_body.get("expires_days")

    handler = AgentMemoryHandler(dependencies.storage)
    result, status = handler.add_observation(
        athlete_id=athlete_id,
        category=category,
        summary=summary,
        details=details,
        workout_ids=workout_ids,
        priority=priority,
        expires_days=expires_days
    )

    return _json_response(req, result, status)


@app.route(route="api/agent/observations/{observation_id}", methods=["PATCH"],
           auth_level=func.AuthLevel.FUNCTION)
@endpoint
def update_agent_observation(req: func.HttpRequest) -> func.HttpResponse:
    """Update an observation's status."""
    observation_id = req.route_params.get("observation_id")
    if not observation_id:
        return _json_response(req, {"error": "observation_id required in route"}, 400)

    try:
        req_body = req.get_json()
    except ValueError:
        return _json_response(req, {"error": ERR_INVALID_JSON}, 400)

    athlete_id = req_body.get("athlete_id", "rob")
    status = req_body.get("status")

    handler = AgentMemoryHandler(dependencies.storage)
    result, status_code = handler.update_observation_status(
        athlete_id=athlete_id,
        observation_id=observation_id,
        status=status
    )

    return _json_response(req, result, status_code)


# ============================================================================
# Withings OAuth & Webhook Endpoints
# ============================================================================

@app.route(route="api/withings/authorize", methods=["GET"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def withings_authorize(req: func.HttpRequest) -> func.HttpResponse:
    """Get Withings OAuth authorization URL."""
    athlete_id = req.params.get("athlete_id", provider_security.athlete())

    handler = WithingsHandler(dependencies.withings_client, dependencies.storage)
    if athlete_id != provider_security.athlete():
        return func.HttpResponse(status_code=403)
    result, status = handler.get_authorization_url(athlete_id)
    if status == 200:
        provider_security.remember("withings", result.pop("state"))

    return _json_response(req, result, status)


@app.route(route="api/withings/callback", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
@endpoint(
    response_kind="html",
    error_body=lambda exc: (
        "<html><body><h1>Error</h1>"
        "<p>Failed to connect Withings account</p>"
        "</body></html>"
    ),
)
def withings_callback(req: func.HttpRequest) -> func.HttpResponse:
    """Handle Withings OAuth callback."""
    code = req.params.get("code", "")
    state = req.params.get("state", "")
    if not code or not provider_security.consume("withings", state):
        return func.HttpResponse("Invalid or expired authorization state", status_code=400)
    webhook_callback_url = os.getenv("WITHINGS_WEBHOOK_URL",
                                     f"{req.url.split('/api/')[0]}/api/withings/webhook")

    handler = WithingsHandler(dependencies.withings_client, dependencies.storage)
    html, status, content_type = handler.handle_oauth_callback(
        code, state, webhook_callback_url)

    return _http_response(req, html, status_code=status, mimetype=content_type)


@app.route(
    route="api/withings/webhook",
    methods=["POST", "GET", "HEAD"],
    auth_level=func.AuthLevel.ANONYMOUS,
)
@endpoint(
    response_kind="text",
    swallow_exceptions=True,
)
def withings_webhook(req: func.HttpRequest) -> func.HttpResponse:
    """Receive Withings webhook notifications."""
    if req.method == "HEAD":
        return func.HttpResponse(status_code=200)
    form_values = getattr(req, "form", {}) or {}
    params_values = getattr(req, "params", {}) or {}

    handler = WithingsHandler(dependencies.withings_client, dependencies.storage)
    webhook_request = WithingsWebhookRequest.from_sources(form_values, params_values)
    result, status = handler.process_webhook(
        webhook_request.userid,
        webhook_request.appli,
        webhook_request.startdate,
        webhook_request.enddate,
    )

    return _http_response(req, result, status_code=status)


@app.queue_trigger(arg_name="msg", queue_name="%WITHINGS_QUEUE%", connection="AzureWebJobsStorage")
def sync_withings_notification(msg: func.QueueMessage) -> None:
    """Check the link again after queue delay and let the host retry failed fetches."""
    user = msg.get_body().decode("ascii")
    if not provider_security.linked(dependencies.storage, user):
        return
    handler = WithingsHandler(dependencies.withings_client, dependencies.storage)
    _, status = handler.sync_metrics(provider_security.athlete(), 30)
    if status != 200:
        raise RuntimeError("Withings measurement sync failed")


@app.route(route="api/withings/sync", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def withings_sync(req: func.HttpRequest) -> func.HttpResponse:
    """Trigger manual Withings body composition sync using checkpoint-based incremental fetch."""
    body = _get_request_json_body(req)
    athlete_id = (
        body.get("athlete_id")
        or req.params.get("athlete_id")
        or os.getenv("DEFAULT_ATHLETE_ID", "rob")
    )

    lookback_value = body.get("lookback_days", req.params.get("lookback_days", 30))
    try:
        lookback_days = int(lookback_value)
    except (TypeError, ValueError):
        return _json_response(req, {"error": "lookback_days must be an integer"}, 400)

    handler = WithingsHandler(dependencies.withings_client, dependencies.storage)
    result, status = handler.sync_metrics(athlete_id, lookback_days)
    return _json_response(req, result, status)


# ============================================================================
# Garmin Connect Sync Endpoints
# ============================================================================

@app.route(route="api/garmin/sync", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def garmin_sync_http(req: func.HttpRequest) -> func.HttpResponse:
    """HTTP-triggered Garmin Connect sync."""
    try:
        body = req.get_json() if req.method == "POST" else {}
    except ValueError:
        body = {}

    body_dict = body if isinstance(body, dict) else {}
    correlation = extract_correlation_context(req)
    request_id = _extract_request_id(req)
    body_dict.setdefault("correlation_id", correlation["correlation_id"])
    if request_id is not None:
        body_dict.setdefault("request_id", request_id)

    sync_req = GarminSyncRequest(body_dict, dict(req.params))
    handler = dependencies.garmin_service
    response, status = handler.handle(sync_req)

    return _json_response(req, response, status)


@app.timer_trigger(arg_name="timer", schedule=GARMIN_SYNC_TIMER_SCHEDULE)
def garmin_sync_timer(timer: func.TimerRequest) -> None:
    """Timer-triggered Garmin Connect sync."""
    if timer.past_due:
        logger.warning("Garmin sync timer is past due")

    try:
        athlete_id = os.getenv("DEFAULT_ATHLETE_ID", "rob")
        handler = dependencies.garmin_service

        # Use handler with sync mode (async=False) to prevent thread leaks
        sync_req = GarminSyncRequest({"athlete_id": athlete_id}, {})
        response, status = handler.handle(sync_req)

        if status == 200:
            logger.info("Garmin sync completed: %s", response)
        else:
            logger.warning("Garmin sync failed: %s", response)

    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Garmin timer failed: %s", exc, exc_info=True)
    finally:
        logger.debug("Garmin timer trigger completed")


@app.route(
    route="api/garmin/physiometrics/sync",
    methods=["POST"],
    auth_level=func.AuthLevel.FUNCTION,
)
@endpoint
def garmin_physiometrics_sync_http(req: func.HttpRequest) -> func.HttpResponse:
    """HTTP-triggered Garmin physiometrics sync (summary + training status)."""
    try:
        body = req.get_json() if req.method == "POST" else {}
    except ValueError:
        body = {}

    sync_request = GarminPhysiometricsSyncRequest.from_sources(
        body=body,
        params=req.params,
        default_athlete_id=default_athlete_id(),
    )

    handler = dependencies.garmin_physiometrics_service
    response, status = handler.handle(
        sync_request.athlete_id,
        sync_request.lookback_days,
        force=sync_request.force,
    )
    return _json_response(req, response, status)


@app.timer_trigger(arg_name="timer", schedule=GARMIN_PHYSIOMETRICS_SYNC_TIMER_SCHEDULE)
def garmin_physiometrics_sync_timer(timer: func.TimerRequest) -> None:
    """Timer-triggered Garmin physiometrics sync."""
    if timer.past_due:
        logger.warning("Garmin physiometrics sync timer is past due")

    try:
        athlete_id = os.getenv("DEFAULT_ATHLETE_ID", "rob")
        handler = dependencies.garmin_physiometrics_service

        response, status = handler.handle(athlete_id)

        if status == 200:
            logger.info("Garmin physiometrics sync completed: %s", response)
        else:
            logger.warning("Garmin physiometrics sync failed: %s", response)

    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Garmin physiometrics timer failed: %s", exc, exc_info=True)
    finally:
        logger.debug("Garmin physiometrics timer trigger completed")


# ============================================================================
# Intervals.icu Sync Endpoints
# ============================================================================

@app.route(route="api/intervals/sync", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def intervals_sync_http(req: func.HttpRequest) -> func.HttpResponse:
    """HTTP-triggered Intervals.icu physiometrics sync.
    
    Resolves two independent athlete identities:
    
    1. intervals_athlete_id (for Intervals API URL calls) - priority order:
       - Request body: {"intervals_athlete_id": "..."}
       - Query parameter: ?intervals_athlete_id=...
       - Environment: INTERVALS_ATHLETE_ID
       - Error (required for API fetch)
    
    2. athlete_id (for storage partition) - priority order:
       - Request body: {"athlete_id": "..."}
       - Query parameter: ?athlete_id=...
       - Environment: DEFAULT_ATHLETE_ID (default: "rob")
    
    Returns 400 if intervals_athlete_id cannot be resolved (API identity is required).
    Storage athlete_id has a safe default fallback.
    """
    body = _get_request_json_body(req)
    sync_request = IntervalsSyncRequest.from_sources(
        body=body,
        params=req.params,
        default_athlete_id=default_athlete_id(),
        env_intervals_athlete_id=os.getenv("INTERVALS_ATHLETE_ID"),
    )

    # Validate intervals_athlete_id (required for API)
    if not sync_request.intervals_athlete_id:
        logger.warning("Missing intervals_athlete_id for Intervals sync")
        return _json_response(req, {"error": "intervals_athlete_id parameter required"}, 400)

    logger.info(
        "Intervals sync: intervals_athlete_id from %s",
        sync_request.intervals_athlete_id_source,
    )
    logger.info("Intervals sync: athlete_id from %s", sync_request.athlete_id_source)

    handler = dependencies.intervals_service
    response, status = handler.handle(
        intervals_athlete_id=sync_request.intervals_athlete_id,
        athlete_id=sync_request.athlete_id,
        lookback_days=sync_request.lookback_days,
        force=sync_request.force,
    )

    return _json_response(req, response, status)


@app.timer_trigger(arg_name="timer", schedule=INTERVALS_SYNC_TIMER_SCHEDULE)
def intervals_sync_timer(timer: func.TimerRequest) -> None:
    """Timer-triggered Intervals.icu physiometrics sync.
    
    Uses INTERVALS_ATHLETE_ID for API fetch and DEFAULT_ATHLETE_ID for storage.
    """
    if timer.past_due:
        logger.warning("Intervals sync timer is past due")

    try:
        intervals_athlete_id = os.getenv("INTERVALS_ATHLETE_ID")
        athlete_id = os.getenv("DEFAULT_ATHLETE_ID", "rob")

        if not intervals_athlete_id:
            logger.warning(
                "Intervals sync timer missing INTERVALS_ATHLETE_ID; skipping sync"
            )
            return

        handler = dependencies.intervals_service

        response, status = handler.handle(
            intervals_athlete_id=intervals_athlete_id,
            athlete_id=athlete_id,
        )

        if status == 200:
            logger.info("Intervals sync completed: %s", response)
        else:
            logger.warning("Intervals sync failed: %s", response)

    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Intervals timer failed: %s", exc, exc_info=True)
    finally:
        logger.debug("Intervals timer trigger completed")


# ============================================================================
# Configuration Endpoints
# ============================================================================

@app.route(route="api/config/update", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def update_config(req: func.HttpRequest) -> func.HttpResponse:
    """Update physiometrics configuration via HTTP POST."""
    try:
        req_body = req.get_json()
    except ValueError:
        return _json_response(req, {"error": ERR_INVALID_JSON}, 400)

    handler = ConfigHandler()
    result, status = handler.update_config(req_body)

    return _json_response(req, result, status)


@app.route(route="api/config/history", methods=["GET"])
@endpoint
def config_history(req: func.HttpRequest) -> func.HttpResponse:
    """Get physiometrics configuration change history."""
    try:
        limit = int(req.params.get("limit", "10"))
    except ValueError:
        return _json_response(req, {"error": "Invalid limit parameter"}, 400)

    handler = ConfigHandler()
    result, status = handler.get_history(limit)

    return _json_response(req, result, status)


# ============================================================================
# Daily Backup Export (Timer Trigger)
# ============================================================================

@app.timer_trigger(arg_name="timer", schedule="0 2 * * *")  # 2 AM UTC daily
def backup_export_timer(timer: func.TimerRequest) -> None:
    """Daily timer-triggered backup export to read-only blob storage."""
    if timer.past_due:
        logger.warning("Backup export timer is past due")

    try:
        logger.info("Starting daily backup export at %s",
                    datetime.now(timezone.utc).isoformat())

        storage = dependencies.storage
        if storage is None:
            logger.error("Storage not initialized")
            return

        exporter = BackupExporter(storage)
        result = exporter.export_all_tables()

        if result.get("status") == "success":
            logger.info("Backup export completed successfully: %s", result)
        else:
            logger.error("Backup export failed: %s", result.get("error"))

    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Backup export timer failed: %s", exc, exc_info=True)


@app.timer_trigger(arg_name="timer", schedule="0 0 5 * * 1")  # 5 AM UTC every Monday
def weekly_rollup_timer(timer: func.TimerRequest) -> None:
    """Timer-triggered weekly rollup persistence for the previous completed local week."""
    if timer.past_due:
        logger.warning("Weekly rollup timer is past due")

    athlete_id = os.getenv("DEFAULT_ATHLETE_ID", "rob")

    try:
        athletes = dependencies.rollup_service.list_athletes_with_workouts()
        if not athletes:
            athletes = [athlete_id]

        pre_sync = _run_weekly_presync_for_athletes(athletes, enabled=True)
        if pre_sync.get("status") != "success":
            logger.error(
                "Weekly rollup timer pre-sync failed; rollup aborted",
                extra={
                    "athlete_id": athlete_id,
                    "pre_sync": pre_sync,
                },
            )
            return

        result = dependencies.rollup_service.compute_and_persist_previous_week_rollups(
            athlete_ids=athletes,
        )
        athlete_results = result.get("results", [])
        succeeded_count = sum(1 for item in athlete_results if item.get("status") == "success")
        skipped_count = sum(1 for item in athlete_results if item.get("status") == "skipped")
        failed_count = sum(1 for item in athlete_results if item.get("status") in {"failed", "partial"})

        logger.info(
            "Weekly rollup timer succeeded",
            extra={
                "requested_athletes": len(athlete_results),
                "succeeded_count": succeeded_count,
                "skipped_count": skipped_count,
                "failed_count": failed_count,
                "pre_sync": pre_sync,
            },
        )
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Weekly rollup timer failed: %s", exc, exc_info=True)


@app.route(route="api/operations/rollups/weekly/compute", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
@endpoint
def force_weekly_rollups(req: func.HttpRequest) -> func.HttpResponse:
    """Operational endpoint to force previous-week rollup computation and persistence."""
    try:
        body = req.get_json() if req.method == "POST" else {}
    except ValueError:
        body = {}

    try:
        rollup_request = WeeklyRollupComputeRequest.from_sources(
            body=body,
            params=req.params,
            default_athlete_id=default_athlete_id(),
            list_athletes_with_workouts=dependencies.rollup_service.list_athletes_with_workouts,
        )
    except (TypeError, ValueError):
        return _json_response(req, {"error": "weeks must be an integer >= 1"}, 400)

    result = dependencies.rollup_service.compute_and_persist_previous_week_rollups(
        athlete_ids=rollup_request.athletes,
        weeks=rollup_request.weeks,
    )

    status = 207 if result.get("status") in {"partial", "failed"} else 200
    return _json_response(req, result, status)


@app.route(route=".well-known/oauth-protected-resource", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health_metadata(req: func.HttpRequest) -> func.HttpResponse:
    return health_auth.metadata()


@app.route(route=".well-known/oauth-protected-resource/api/mcp",
           methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health_resource_metadata(req: func.HttpRequest) -> func.HttpResponse:
    return health_auth.metadata()


# The worker enforces the delegated bearer token before the SDK processes any message.
@app.route(route="api/mcp", methods=["POST", "GET", "DELETE"], auth_level=func.AuthLevel.ANONYMOUS)
async def health_mcp(req: func.HttpRequest) -> func.HttpResponse:
    return await health_auth.serve(req)
