from __future__ import annotations

from typing import Any, Callable

from flask import Flask, Response, jsonify, request

from app import database
from app.settings import internal_token, runtime_dev, service_host, service_port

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
    "get_monitoring_snapshot": database.get_monitoring_snapshot,
    "get_object": database.get_object,
    "get_object_stats": database.get_object_stats,
    "get_public_object_feedback": database.get_public_object_feedback,
    "list_admins": database.list_admins,
    "list_audit_log": database.list_audit_log,
    "list_categories": database.list_categories,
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
    port = service_port("db")
    debug = runtime_dev()
    app.run(
        host=service_host("db"),
        port=port,
        debug=debug,
        use_reloader=False,
    )


if __name__ == "__main__":
    main()
