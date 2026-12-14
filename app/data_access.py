from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from app import database as local_database
from app import civic_data as local_civic_data
from app.settings import feature_enabled, internal_token, service_enabled, service_public_url


CATEGORIES = local_database.CATEGORIES
COORDINATE_METHODS = local_database.COORDINATE_METHODS
COUNTED_COORDINATE_METHODS = local_database.COUNTED_COORDINATE_METHODS
OBJECT_READINESS_FILTERS = local_database.OBJECT_READINESS_FILTERS
DATABASE_PATH = local_database.DATABASE_PATH
DISTRICTS = local_database.DISTRICTS
STATUSES = local_database.STATUSES
diff_object_payload = local_database.diff_object_payload

DB_SERVICE_URL = service_public_url("db") if service_enabled("db") and feature_enabled("db_service", True) else ""
INTERNAL_TOKEN = internal_token()
RPC_TIMEOUT_SECONDS = 45
RPC_RETRY_ATTEMPTS = 12
RPC_RETRY_DELAY_SECONDS = 0.35
LOCAL_HTTP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def uses_remote_service() -> bool:
    return bool(DB_SERVICE_URL)


def runtime_database_label() -> str:
    if not uses_remote_service():
        return str(DATABASE_PATH)
    return f"{DB_SERVICE_URL} -> {DATABASE_PATH.name}"


def _decode_rpc_payload(raw: bytes) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _rpc_call(name: str, *args: Any, **kwargs: Any) -> Any:
    payload = json.dumps({"args": args, "kwargs": kwargs}, ensure_ascii=False).encode("utf-8")
    last_connection_error: Exception | None = None
    body: dict[str, Any] = {}

    for attempt in range(1, RPC_RETRY_ATTEMPTS + 1):
        request = urllib.request.Request(
            f"{DB_SERVICE_URL}/rpc/{name}",
            data=payload,
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json; charset=utf-8",
            },
        )
        if INTERNAL_TOKEN:
            request.add_header("X-EAO-Internal-Token", INTERNAL_TOKEN)

        try:
            with LOCAL_HTTP_OPENER.open(request, timeout=RPC_TIMEOUT_SECONDS) as response:
                body = _decode_rpc_payload(response.read())
                last_connection_error = None
                break
        except urllib.error.HTTPError as exc:
            body = _decode_rpc_payload(exc.read())
            message = str(body.get("message", "")).strip() or f"db_service_http_error:{exc.code}"
            if exc.code == 400 and body.get("error") == "value_error":
                raise ValueError(message) from exc
            raise RuntimeError(message) from exc
        except (urllib.error.URLError, ConnectionResetError, TimeoutError) as exc:
            last_connection_error = exc
            if attempt >= RPC_RETRY_ATTEMPTS:
                break
            time.sleep(RPC_RETRY_DELAY_SECONDS * attempt)

    if last_connection_error is not None:
        reason = getattr(last_connection_error, "reason", last_connection_error)
        raise RuntimeError(f"db_service_unavailable:{reason}") from last_connection_error

    if "result" not in body:
        raise RuntimeError(f"db_service_invalid_response:{name}")
    return body["result"]


def _remote_function(name: str) -> Callable[..., Any]:
    def caller(*args: Any, **kwargs: Any) -> Any:
        return _rpc_call(name, *args, **kwargs)

    return caller


if uses_remote_service():
    initialize_database = _remote_function("initialize_database")
    add_object_feedback = _remote_function("add_object_feedback")
    count_audit_log = _remote_function("count_audit_log")
    count_objects = _remote_function("count_objects")
    create_category = _remote_function("create_category")
    create_object = _remote_function("create_object")
    delete_category = _remote_function("delete_category")
    delete_object = _remote_function("delete_object")
    fetch_objects_for_map = _remote_function("fetch_objects_for_map")
    get_admin = _remote_function("get_admin")
    revoke_admin_session = _remote_function("revoke_admin_session")
    revoke_account_sessions = _remote_function("revoke_account_sessions")
    get_monitoring_snapshot = _remote_function("get_monitoring_snapshot")
    get_object = _remote_function("get_object")
    get_object_stats = _remote_function("get_object_stats")
    get_public_object_feedback = _remote_function("get_public_object_feedback")
    get_public_data_readiness = _remote_function("get_public_data_readiness")
    list_poll_project_candidates = _remote_function("list_poll_project_candidates")
    get_object_reviews = _remote_function("get_object_reviews")
    submit_object_review = _remote_function("submit_object_review")
    list_admin_reviews = _remote_function("list_admin_reviews")
    moderate_object_review = _remote_function("moderate_object_review")
    list_admin_inspections = _remote_function("list_admin_inspections")
    list_inspection_volunteers = _remote_function("list_inspection_volunteers")
    create_public_inspection = _remote_function("create_public_inspection")
    add_public_inspection_attachments = _remote_function("add_public_inspection_attachments")
    get_public_inspection_attachment = _remote_function("get_public_inspection_attachment")
    submit_public_inspection = _remote_function("submit_public_inspection")
    review_public_inspection = _remote_function("review_public_inspection")
    submit_control_report = _remote_function("submit_control_report")
    get_control_report_status = _remote_function("get_control_report_status")
    list_admin_reports = _remote_function("list_admin_reports")
    update_control_report = _remote_function("update_control_report")
    list_department_representatives = _remote_function("list_department_representatives")
    assign_control_report = _remote_function("assign_control_report")
    list_department_reports = _remote_function("list_department_reports")
    add_control_report_response = _remote_function("add_control_report_response")
    get_control_report_attachment = _remote_function("get_control_report_attachment")
    list_admin_notifications = _remote_function("list_admin_notifications")
    mark_admin_notifications_read = _remote_function("mark_admin_notifications_read")
    list_public_polls = _remote_function("list_public_polls")
    submit_poll_vote = _remote_function("submit_poll_vote")
    list_public_ideas = _remote_function("list_public_ideas")
    create_public_idea = _remote_function("create_public_idea")
    submit_idea_vote = _remote_function("submit_idea_vote")
    list_admin_ideas = _remote_function("list_admin_ideas")
    moderate_public_idea = _remote_function("moderate_public_idea")
    list_admin_polls = _remote_function("list_admin_polls")
    create_admin_poll = _remote_function("create_admin_poll")
    set_admin_poll_status = _remote_function("set_admin_poll_status")
    get_admin_engagement_summary = _remote_function("get_admin_engagement_summary")
    get_public_annual_results = _remote_function("get_public_annual_results")
    list_admin_project_activities = _remote_function("list_admin_project_activities")
    create_project_activity = _remote_function("create_project_activity")
    review_project_activity = _remote_function("review_project_activity")
    record_public_visit = _remote_function("record_public_visit")
    list_admins = _remote_function("list_admins")
    create_admin_account = _remote_function("create_admin_account")
    update_admin_account = _remote_function("update_admin_account")
    delete_admin_account = _remote_function("delete_admin_account")
    list_audit_log = _remote_function("list_audit_log")
    list_categories = _remote_function("list_categories")
    list_category_styles = _remote_function("list_category_styles")
    list_categories_with_usage = _remote_function("list_categories_with_usage")
    list_objects = _remote_function("list_objects")
    list_public_object_summaries = _remote_function("list_public_object_summaries")
    log_audit_event = _remote_function("log_audit_event")
    rename_category = _remote_function("rename_category")
    sync_object_map_positions = _remote_function("sync_object_map_positions")
    update_object = _remote_function("update_object")
    verify_admin_credentials = _remote_function("verify_admin_credentials")
else:
    initialize_database = local_database.initialize_database
    add_object_feedback = local_database.add_object_feedback
    count_audit_log = local_database.count_audit_log
    count_objects = local_database.count_objects
    create_category = local_database.create_category
    create_object = local_database.create_object
    delete_category = local_database.delete_category
    delete_object = local_database.delete_object
    fetch_objects_for_map = local_database.fetch_objects_for_map
    get_admin = local_database.get_admin
    revoke_admin_session = local_database.revoke_admin_session
    revoke_account_sessions = local_database.revoke_account_sessions
    get_monitoring_snapshot = local_database.get_monitoring_snapshot
    get_object = local_database.get_object
    get_object_stats = local_database.get_object_stats
    get_public_object_feedback = local_database.get_public_object_feedback
    get_public_data_readiness = local_database.get_public_data_readiness
    list_poll_project_candidates = local_database.list_poll_project_candidates
    get_object_reviews = local_civic_data.get_object_reviews
    submit_object_review = local_civic_data.submit_object_review
    list_admin_reviews = local_civic_data.list_admin_reviews
    moderate_object_review = local_civic_data.moderate_object_review
    list_admin_inspections = local_civic_data.list_admin_inspections
    list_inspection_volunteers = local_civic_data.list_inspection_volunteers
    create_public_inspection = local_civic_data.create_public_inspection
    add_public_inspection_attachments = local_civic_data.add_public_inspection_attachments
    get_public_inspection_attachment = local_civic_data.get_public_inspection_attachment
    submit_public_inspection = local_civic_data.submit_public_inspection
    review_public_inspection = local_civic_data.review_public_inspection
    submit_control_report = local_civic_data.submit_control_report
    get_control_report_status = local_civic_data.get_control_report_status
    list_admin_reports = local_civic_data.list_admin_reports
    update_control_report = local_civic_data.update_control_report
    list_department_representatives = local_civic_data.list_department_representatives
    assign_control_report = local_civic_data.assign_control_report
    list_department_reports = local_civic_data.list_department_reports
    add_control_report_response = local_civic_data.add_control_report_response
    get_control_report_attachment = local_civic_data.get_control_report_attachment
    list_admin_notifications = local_civic_data.list_admin_notifications
    mark_admin_notifications_read = local_civic_data.mark_admin_notifications_read
    list_public_polls = local_civic_data.list_public_polls
    submit_poll_vote = local_civic_data.submit_poll_vote
    list_public_ideas = local_civic_data.list_public_ideas
    create_public_idea = local_civic_data.create_public_idea
    submit_idea_vote = local_civic_data.submit_idea_vote
    list_admin_ideas = local_civic_data.list_admin_ideas
    moderate_public_idea = local_civic_data.moderate_public_idea
    list_admin_polls = local_civic_data.list_admin_polls
    create_admin_poll = local_civic_data.create_admin_poll
    set_admin_poll_status = local_civic_data.set_admin_poll_status
    get_admin_engagement_summary = local_civic_data.get_admin_engagement_summary
    get_public_annual_results = local_civic_data.get_public_annual_results
    list_admin_project_activities = local_civic_data.list_admin_project_activities
    create_project_activity = local_civic_data.create_project_activity
    review_project_activity = local_civic_data.review_project_activity
    record_public_visit = local_civic_data.record_public_visit
    list_admins = local_database.list_admins
    create_admin_account = local_database.create_admin_account
    update_admin_account = local_database.update_admin_account
    delete_admin_account = local_database.delete_admin_account
    list_audit_log = local_database.list_audit_log
    list_categories = local_database.list_categories
    list_category_styles = local_database.list_category_styles
    list_categories_with_usage = local_database.list_categories_with_usage
    list_objects = local_database.list_objects
    list_public_object_summaries = local_database.list_public_object_summaries
    log_audit_event = local_database.log_audit_event
    rename_category = local_database.rename_category
    sync_object_map_positions = local_database.sync_object_map_positions
    update_object = local_database.update_object
    verify_admin_credentials = local_database.verify_admin_credentials
