from __future__ import annotations

from typing import Any, Callable

from flask import Flask, Response, jsonify, request

from app import database
from app import civic_data
from app.settings import internal_token
from app.service_runner import run_service

INTERNAL_TOKEN = internal_token()

ALLOWED_CALLS: dict[str, Callable[..., Any]] = {
    "initialize_database": database.initialize_database,
    "add_object_feedback": database.add_object_feedback,
    "count_audit_log": database.count_audit_log,
    "count_objects": database.count_objects,
    "create_category": database.create_category,
    "create_object": database.create_object,
    "delete_category": database.delete_category,
    "delete_object": database.delete_object,
    "fetch_objects_for_map": database.fetch_objects_for_map,
    "get_admin": database.get_admin,
    "revoke_admin_session": database.revoke_admin_session,
    "revoke_account_sessions": database.revoke_account_sessions,
    "get_monitoring_snapshot": database.get_monitoring_snapshot,
    "get_object": database.get_object,
    "get_object_stats": database.get_object_stats,
    "get_public_object_feedback": database.get_public_object_feedback,
    "get_public_data_readiness": database.get_public_data_readiness,
    "list_poll_project_candidates": database.list_poll_project_candidates,
    "get_object_reviews": civic_data.get_object_reviews,
    "submit_object_review": civic_data.submit_object_review,
    "list_admin_reviews": civic_data.list_admin_reviews,
    "moderate_object_review": civic_data.moderate_object_review,
    "list_admin_inspections": civic_data.list_admin_inspections,
    "list_inspection_volunteers": civic_data.list_inspection_volunteers,
    "create_public_inspection": civic_data.create_public_inspection,
    "add_public_inspection_attachments": civic_data.add_public_inspection_attachments,
    "get_public_inspection_attachment": civic_data.get_public_inspection_attachment,
    "submit_public_inspection": civic_data.submit_public_inspection,
    "review_public_inspection": civic_data.review_public_inspection,
    "submit_control_report": civic_data.submit_control_report,
    "get_control_report_status": civic_data.get_control_report_status,
    "list_admin_reports": civic_data.list_admin_reports,
    "update_control_report": civic_data.update_control_report,
    "list_department_representatives": civic_data.list_department_representatives,
    "assign_control_report": civic_data.assign_control_report,
    "list_department_reports": civic_data.list_department_reports,
    "add_control_report_response": civic_data.add_control_report_response,
    "get_control_report_attachment": civic_data.get_control_report_attachment,
    "list_admin_notifications": civic_data.list_admin_notifications,
    "mark_admin_notifications_read": civic_data.mark_admin_notifications_read,
    "list_public_polls": civic_data.list_public_polls,
    "submit_poll_vote": civic_data.submit_poll_vote,
    "list_public_ideas": civic_data.list_public_ideas,
    "create_public_idea": civic_data.create_public_idea,
    "submit_idea_vote": civic_data.submit_idea_vote,
    "list_admin_ideas": civic_data.list_admin_ideas,
    "moderate_public_idea": civic_data.moderate_public_idea,
    "list_admin_polls": civic_data.list_admin_polls,
    "create_admin_poll": civic_data.create_admin_poll,
    "set_admin_poll_status": civic_data.set_admin_poll_status,
    "get_admin_engagement_summary": civic_data.get_admin_engagement_summary,
    "get_public_annual_results": civic_data.get_public_annual_results,
    "list_admin_project_activities": civic_data.list_admin_project_activities,
    "create_project_activity": civic_data.create_project_activity,
    "review_project_activity": civic_data.review_project_activity,
    "record_public_visit": civic_data.record_public_visit,
    "list_admins": database.list_admins,
    "create_admin_account": database.create_admin_account,
    "update_admin_account": database.update_admin_account,
    "delete_admin_account": database.delete_admin_account,
    "list_audit_log": database.list_audit_log,
    "list_categories": database.list_categories,
    "list_category_styles": database.list_category_styles,
    "list_categories_with_usage": database.list_categories_with_usage,
    "list_objects": database.list_objects,
    "list_public_object_summaries": database.list_public_object_summaries,
    "log_audit_event": database.log_audit_event,
    "rename_category": database.rename_category,
    "sync_object_map_positions": database.sync_object_map_positions,
    "update_object": database.update_object,
    "verify_admin_credentials": database.verify_admin_credentials,
}


def create_app() -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.compact = True
    app.json.sort_keys = False
    database.initialize_database()

    def is_authorized() -> bool:
        if not INTERNAL_TOKEN:
            return True
        return request.headers.get("X-EAO-Internal-Token", "") == INTERNAL_TOKEN

    @app.before_request
    def authorize() -> object | None:
        if request.endpoint == "healthcheck":
            return None
        if is_authorized():
            return None
        return jsonify({"error": "forbidden", "message": "invalid_internal_token"}), 403

    @app.get("/health")
    def healthcheck() -> object:
        return jsonify({
            "status": "ok",
            "database_path": str(database.DATABASE_PATH),
        })

    @app.post("/rpc/<string:name>")
    def rpc(name: str) -> object:
        operation = ALLOWED_CALLS.get(name)
        if operation is None:
            return jsonify({"error": "unknown_operation", "message": name}), 404

        payload = request.get_json(silent=True)
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            return jsonify({"error": "invalid_payload", "message": "JSON object expected"}), 400

        args = payload.get("args", [])
        kwargs = payload.get("kwargs", {})
        if not isinstance(args, list) or not isinstance(kwargs, dict):
            return jsonify({"error": "invalid_payload", "message": "args/kwargs shape is invalid"}), 400

        try:
            result = operation(*args, **kwargs)
        except ValueError as exc:
            return jsonify({"error": "value_error", "message": str(exc)}), 400

        return jsonify({"result": result})

    return app


app = create_app()


def main() -> None:
    run_service(app, "db")


if __name__ == "__main__":
    main()
