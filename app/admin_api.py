from __future__ import annotations

import csv
import io
import json
import urllib.error

from flask import Blueprint, Response, current_app, g, jsonify, request
from app.access_control import authenticate, csrf_token, end_session

from app.access_control import ADMIN_ONLY, ALL_ROLES, EDITOR_ROLES, MONITOR_ROLES, STAFF_ROLES, current_admin, role_allows

from app.data_access import (
    DISTRICTS,
    OBJECT_READINESS_FILTERS,
    STATUSES,
    count_audit_log,
    count_objects,
    create_admin_account,
    create_category,
    create_object,
    delete_admin_account,
    delete_category,
    delete_object,
    diff_object_payload,
    get_admin_engagement_summary,
    get_object,
    get_object_stats,
    get_monitoring_snapshot,
    get_public_data_readiness,
    list_categories,
    list_categories_with_usage,
    list_admins,
    revoke_account_sessions,
    list_admin_notifications,
    list_audit_log,
    list_objects,
    log_audit_event,
    mark_admin_notifications_read,
    rename_category,
    update_admin_account,
    update_object,
)
from app.geosearch import (
    build_osm_address_search_requests,
    describe_osm_address_search_request,
    fetch_osm_address_results,
    format_osm_address_result,
    rank_osm_address_results,
    resolve_osm_address_search_terms,
)
from app.map_snapshot import regenerate_map_snapshot
from app.admin_rules import DELETE_CONFIRM_WORD, delete_confirmation_matches
from app.object_forms import CSV_IMPORT_TEMPLATE_FIELDS, admin_json_form, import_objects_csv, object_form_state, parse_object_form
from app.osm_bundle import resolve_approximate_object_position
from app.pagination import build_pagination_items, parse_positive_int


admin_api = Blueprint("admin_api", __name__)


def _current_admin() -> dict[str, object] | None:
    if not hasattr(g, "admin_api_user"):
        g.admin_api_user = current_admin()
    return g.admin_api_user


def _admin_api_roles(endpoint: str, method: str) -> frozenset[str]:
    if endpoint in {
        "admin_api.admin_session",
        "admin_api.admin_touch",
        "admin_api.admin_logout",
        "admin_api.admin_meta",
        "admin_api.admin_notifications",
        "admin_api.admin_notifications_read",
    }:
        return ALL_ROLES
    if endpoint in {
        "admin_api.admin_monitoring",
    }:
        return STAFF_ROLES
    if endpoint in {"admin_api.admin_objects", "admin_api.admin_object_detail"}:
        return EDITOR_ROLES
    if endpoint == "admin_api.admin_audit":
        return MONITOR_ROLES
    if endpoint == "admin_api.admin_categories":
        return STAFF_ROLES if method == "GET" else ADMIN_ONLY
    if endpoint in {
        "admin_api.admin_object_create",
        "admin_api.admin_object_update",
        "admin_api.admin_objects_import_template",
        "admin_api.admin_objects_export",
        "admin_api.admin_objects_import",
        "admin_api.admin_object_location_approximate",
        "admin_api.admin_object_location_search",
    }:
        return EDITOR_ROLES
    if endpoint == "admin_api.admin_object_delete" or endpoint == "admin_api.admin_regenerate":
        return ADMIN_ONLY
    return ADMIN_ONLY


@admin_api.before_request
def authorize_admin_api() -> Response | tuple[Response, int] | None:
    if request.endpoint in {"admin_api.admin_login", "admin_api.admin_session"}:
        return None
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    allowed_roles = _admin_api_roles(request.endpoint or "", request.method)
    if not role_allows(admin, allowed_roles):
        return jsonify({"error": "forbidden", "message": "Недостаточно прав для этого действия."}), 403
    return None


def _request_ip_address() -> str:
    return str(request.remote_addr or "").strip()


def _request_user_agent() -> str:
    return str(request.headers.get("User-Agent", "")).strip()


def _monitoring_filters(values) -> dict[str, object]:
    return {
        "username": str(values.get("username", "")).strip(),
        "action": str(values.get("action", "")).strip(),
        "entity_type": str(values.get("entity_type", "")).strip(),
        "district": str(values.get("district", "")).strip(),
        "category": str(values.get("category", "")).strip(),
        "status": str(values.get("status", "")).strip(),
        "q": str(values.get("q", "")).strip(),
        "since": str(values.get("since", "")).strip(),
        "until": str(values.get("until", "")).strip(),
    }


def _object_filters(values) -> dict[str, object]:
    readiness = str(values.get("readiness", "")).strip()
    return {
        "q": str(values.get("q", "")).strip(),
        "category": str(values.get("category", "")).strip(),
        "district": str(values.get("district", "")).strip(),
        "status": str(values.get("status", "")).strip(),
        "readiness": readiness if readiness in OBJECT_READINESS_FILTERS else "",
    }


@admin_api.get("/api/admin/session")
def admin_session() -> Response:
    return jsonify({"admin": _current_admin(), "csrf": csrf_token()})


@admin_api.post("/api/admin/session/touch")
def admin_touch() -> Response:
    return jsonify(ok=True)


@admin_api.post("/api/admin/login")
def admin_login() -> Response | tuple[Response, int]:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    admin = authenticate(username, password)
    if not admin:
        log_audit_event(
            action="login_failed",
            username=username,
            entity_type="session",
            ip_address=_request_ip_address(),
            user_agent=_request_user_agent(),
            details={"reason": "invalid_credentials"},
        )
        return jsonify({"error": "invalid_credentials"}), 401
    log_audit_event(
        action="login_success",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="session",
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
    )
    return jsonify({
        "csrf": csrf_token(),
        "admin": {
            "id": int(admin["id"]),
            "username": str(admin["username"]),
            "role": str(admin.get("role", "admin")),
            "agency_name": str(admin.get("agency_name", "")),
        }
    })


@admin_api.post("/api/admin/logout")
def admin_logout() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    log_audit_event(
        action="logout",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="session",
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
    )
    end_session()
    return jsonify({"ok": True})


@admin_api.get("/api/admin/notifications")
def admin_notifications() -> Response:
    admin = _current_admin()
    return jsonify(list_admin_notifications(int(admin["id"])))


@admin_api.post("/api/admin/notifications/read")
def admin_notifications_read() -> Response | tuple[Response, int]:
    admin = _current_admin()
    payload = request.get_json(silent=True) or {}
    raw_ids = payload.get("ids")
    notification_ids: list[int] | None = None
    if raw_ids is not None:
        if not isinstance(raw_ids, list) or len(raw_ids) > 100:
            return jsonify({"error": "invalid_notification_ids"}), 400
        if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in raw_ids):
            return jsonify({"error": "invalid_notification_ids"}), 400
        notification_ids = raw_ids
    updated = mark_admin_notifications_read(int(admin["id"]), notification_ids)
    return jsonify({"updated": updated})


@admin_api.get("/api/admin/accounts")
def admin_accounts() -> Response:
    return jsonify({"accounts": list_admins(include_sessions=True)})


@admin_api.post("/api/admin/accounts/<int:account_id>/revoke")
def admin_account_revoke(account_id: int) -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify(error="unauthorized"), 401
    account = revoke_account_sessions(account_id)
    if not account:
        return jsonify(error="not_found"), 404
    log_audit_event(
        action="admin_sessions_revoked", admin_id=int(admin["id"]), username=str(admin["username"]),
        entity_type="admin_account", entity_id=account_id, entity_label=str(account["username"]),
        ip_address=_request_ip_address(), user_agent=_request_user_agent(),
    )
    if account_id == admin["id"]:
        end_session()
    return jsonify(ok=True)


@admin_api.post("/api/admin/accounts")
def admin_account_create() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "invalid_payload"}), 400
    try:
        account = create_admin_account(
            payload.get("username", ""), payload.get("password", ""), payload.get("role", ""),
            payload.get("agency_name"),
        )
    except ValueError as error:
        code = str(error)
        return jsonify({"error": code}), 409 if code == "duplicate_username" else 400
    log_audit_event(
        action="admin_account_create",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="admin_account",
        entity_id=int(account["id"]),
        entity_label=str(account["username"]),
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details={"role": account["role"]},
    )
    return jsonify({"account": account}), 201


@admin_api.patch("/api/admin/accounts/<int:account_id>")
def admin_account_update(account_id: int) -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "invalid_payload"}), 400
    role = payload.get("role") if "role" in payload else None
    password = payload.get("password") if "password" in payload else None
    agency_name = payload.get("agency_name") if "agency_name" in payload else None
    if password == "":
        password = None
    if role is not None and not isinstance(role, str):
        return jsonify({"error": "invalid_role"}), 400
    if password is not None and not isinstance(password, str):
        return jsonify({"error": "invalid_password"}), 400
    if account_id == int(admin["id"]) and role is not None and role.strip().lower() != "admin":
        return jsonify({"error": "cannot_change_own_role"}), 409
    try:
        account = update_admin_account(account_id, role=role, password=password, agency_name=agency_name)
    except ValueError as error:
        code = str(error)
        status = 404 if code == "not_found" else 409 if code == "last_admin_required" else 400
        return jsonify({"error": code}), status
    details: dict[str, object] = {}
    if role is not None:
        details["role"] = account["role"]
    if password is not None:
        details["password_reset"] = True
    log_audit_event(
        action="admin_account_update",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="admin_account",
        entity_id=account_id,
        entity_label=str(account["username"]),
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details=details,
    )
    if password is not None and account_id == admin["id"]:
        end_session()
    return jsonify({"account": account})


@admin_api.delete("/api/admin/accounts/<int:account_id>")
def admin_account_delete(account_id: int) -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    if account_id == int(admin["id"]):
        return jsonify({"error": "cannot_delete_self"}), 409
    try:
        account = delete_admin_account(account_id)
    except ValueError as error:
        code = str(error)
        status = 404 if code == "not_found" else 409 if code == "last_admin_required" else 400
        return jsonify({"error": code}), status
    log_audit_event(
        action="admin_account_delete",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="admin_account",
        entity_id=account_id,
        entity_label=str(account["username"]),
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details={"role": account["role"], "deleted": True},
    )
    return jsonify({"account": account})


@admin_api.get("/api/admin/meta")
def admin_meta() -> Response | tuple[Response, int]:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"categories": list_categories(), "districts": DISTRICTS, "statuses": STATUSES})


@admin_api.get("/api/admin/monitoring")
def admin_monitoring() -> Response | tuple[Response, int]:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    filters = _monitoring_filters(request.args)
    snapshot = get_monitoring_snapshot(filters)
    snapshot["data_readiness"] = get_public_data_readiness()
    if role_allows(_current_admin(), MONITOR_ROLES):
        snapshot["engagement"] = get_admin_engagement_summary()
    snapshot.pop("audit_rows", None)
    # The dashboard never needs request metadata or the audit detail payload.
    snapshot["recent_events"] = [
        {key: event.get(key) for key in ("id", "action", "username", "entity_label", "created_at")}
        for event in snapshot.get("recent_events", [])
    ]
    if not role_allows(_current_admin(), MONITOR_ROLES):
        snapshot.pop("recent_events", None)
        snapshot.pop("top_admins", None)
    return jsonify({"monitoring": snapshot, "filters": filters})


@admin_api.get("/api/admin/audit")
def admin_audit() -> Response | tuple[Response, int]:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    filters = _monitoring_filters(request.args)
    page = parse_positive_int(request.args.get("page", 1), 1)
    page_size = min(100, max(20, parse_positive_int(request.args.get("page_size", 50), 50)))
    total_items = count_audit_log(filters)
    total_pages = max(1, (total_items + page_size - 1) // page_size)
    page = min(page, total_pages)
    rows = list_audit_log(filters, limit=page_size, offset=(page - 1) * page_size)
    for row in rows:
        row.pop("ip_hash", None)
        row.pop("user_agent", None)
    return jsonify({
        "rows": rows,
        "filters": filters,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_items": total_items,
            "total_pages": total_pages,
            "pages": build_pagination_items(page, total_pages),
        },
        "options": {
            "admins": [{"id": a["id"], "username": a["username"]} for a in list_admins()],
            "actions": [
                "login_success", "login_failed", "logout", "object_create", "object_update",
                "object_delete", "map_regenerate", "public_feedback_vote", "public_review_moderated",
                "public_report_updated", "poll_create", "poll_status_change", "project_activity_create",
                "project_activity_review", "media_upload", "demo_reseed", "objects_csv_import",
                "objects_csv_export", "admin_account_create", "admin_account_update", "admin_account_delete", "admin_sessions_revoked",
            ],
            "entity_types": [
                "session", "object", "map", "seed", "system", "category", "review",
                "report", "poll", "media", "project_activity", "admin_account",
            ],
            "districts": DISTRICTS,
            "categories": list_categories(),
            "statuses": STATUSES,
        },
    })


@admin_api.get("/api/admin/categories")
def admin_categories() -> Response | tuple[Response, int]:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"categories": list_categories_with_usage()})


@admin_api.post("/api/admin/categories")
def admin_category_create() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = {}
    name = str(payload.get("name", "")).strip()
    existing = {item.casefold() for item in list_categories()}
    try:
        created_name = create_category(name, str(payload.get("icon", "")), str(payload.get("color", "")), payload.get("fields"))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    created_now = created_name.casefold() not in existing
    if created_now:
        log_audit_event(
            action="category_create",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="category",
            entity_label=created_name,
            category=created_name,
            ip_address=_request_ip_address(),
            user_agent=_request_user_agent(),
            details={"new_name": created_name},
        )
    return jsonify({"created": created_now, "categories": list_categories_with_usage()}), 201 if created_now else 200


@admin_api.put("/api/admin/categories")
def admin_category_rename() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = {}
    current_name = str(payload.get("current_name", "")).strip()
    new_name = str(payload.get("name", "")).strip()
    try:
        result = rename_category(current_name, new_name, str(payload.get("icon", "")), str(payload.get("color", "")), payload.get("fields"))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    log_audit_event(
        action="category_style" if result["old_name"] == result["new_name"] else "category_rename",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="category",
        entity_label=str(result["old_name"]),
        category=str(result["new_name"]),
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details=result,
    )
    return jsonify({"result": result, "categories": list_categories_with_usage()})


@admin_api.delete("/api/admin/categories")
def admin_category_delete() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = {}
    if not delete_confirmation_matches(payload.get("confirmation")):
        return jsonify({"error": "confirmation_required", "confirmation_word": DELETE_CONFIRM_WORD}), 400
    name = str(payload.get("name", "")).strip()
    try:
        result = delete_category(name)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    log_audit_event(
        action="category_delete",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="category",
        entity_label=str(result["name"]),
        category=str(result["name"]),
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details={"deleted": True, **result},
    )
    return jsonify({"result": result, "categories": list_categories_with_usage()})


@admin_api.get("/api/admin/objects")
def admin_objects() -> Response | tuple[Response, int]:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    filters = _object_filters(request.args)
    page = parse_positive_int(request.args.get("page", 1), 1)
    page_size = min(100, max(10, parse_positive_int(request.args.get("page_size", 30), 30)))
    total_items = count_objects(filters)
    total_pages = max(1, (total_items + page_size - 1) // page_size)
    page = min(page, total_pages)
    return jsonify({
        "objects": list_objects(filters, limit=page_size, offset=(page - 1) * page_size),
        "filters": filters,
        "pagination": {"page": page, "page_size": page_size, "total_items": total_items, "total_pages": total_pages},
        "stats": get_object_stats(),
        "options": {"categories": list_categories(), "districts": DISTRICTS, "statuses": STATUSES},
    })


@admin_api.get("/api/admin/objects/<int:object_id>")
def admin_object_detail(object_id: int) -> Response | tuple[Response, int]:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    version = request.args.get("version", 0, type=int)
    if not 0 <= version < 2**63:
        return jsonify({"error": "invalid_version"}), 400
    item = get_object(object_id, history=True, version=version)
    if not item:
        return jsonify({"error": "not_found"}), 404
    return jsonify({
        "object": {**object_form_state(item), "passport": item["passport"], "versions": item["versions"]},
        "options": {"categories": list_categories(), "districts": DISTRICTS, "statuses": STATUSES},
    })


@admin_api.post("/api/admin/objects")
def admin_object_create() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "invalid_payload"}), 400
    try:
        values = parse_object_form(admin_json_form(payload))
        object_id = create_object({**values, "passport": payload.get("passport", {})})
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    created = get_object(object_id)
    if created:
        log_audit_event(
            action="object_create",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="object",
            entity_id=created["db_id"],
            entity_label=str(created["name"]),
            district=str(created["district"]),
            category=str(created["category"]),
            status=str(created["status"]),
            ip_address=_request_ip_address(),
            user_agent=_request_user_agent(),
            details={"created_fields": values},
        )
    return jsonify({"object": {**object_form_state(created), "passport": created["passport"]} if created else None}), 201


@admin_api.put("/api/admin/objects/<int:object_id>")
def admin_object_update(object_id: int) -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    existing = get_object(object_id)
    if not existing:
        return jsonify({"error": "not_found"}), 404
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "invalid_payload"}), 400
    try:
        values = parse_object_form(admin_json_form(payload), existing=existing)
        changes = {**values, "_author": admin["username"]}
        if "revision" in payload:
            changes["_revision"] = payload["revision"]
        if "passport" in payload:
            changes["passport"] = payload["passport"]
        update_object(object_id, changes)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    updated = get_object(object_id)
    if updated:
        log_audit_event(
            action="object_update",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="object",
            entity_id=updated["db_id"],
            entity_label=str(updated["name"]),
            district=str(updated["district"]),
            category=str(updated["category"]),
            status=str(updated["status"]),
            ip_address=_request_ip_address(),
            user_agent=_request_user_agent(),
            details={"changed_fields": diff_object_payload(
                {k: v for k, v in existing.items() if k != "passport"},
                {k: v for k, v in updated.items() if k != "passport"}),
                "passport_changed": existing.get("passport") != updated.get("passport")},
        )
    return jsonify({"object": {**object_form_state(updated), "passport": updated["passport"]} if updated else None})


@admin_api.delete("/api/admin/objects/<int:object_id>")
def admin_object_delete(object_id: int) -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    existing = get_object(object_id)
    if not existing:
        return jsonify({"error": "not_found"}), 404
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = {}
    if not delete_confirmation_matches(payload.get("confirmation")):
        return jsonify({"error": "confirmation_required", "confirmation_word": DELETE_CONFIRM_WORD}), 400
    delete_object(object_id)
    log_audit_event(
        action="object_delete",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="object",
        entity_id=existing["db_id"],
        entity_label=str(existing["name"]),
        district=str(existing["district"]),
        category=str(existing["category"]),
        status=str(existing["status"]),
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details={"deleted": True},
    )
    return jsonify({"ok": True})


@admin_api.get("/api/admin/objects/import-template.csv")
def admin_objects_import_template() -> Response | tuple[Response, int]:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    output = io.StringIO(newline="")
    csv.writer(output, delimiter=";").writerow(CSV_IMPORT_TEMPLATE_FIELDS)
    response = Response("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = 'attachment; filename="eao-object-import-template.csv"'
    return response


@admin_api.post("/api/admin/objects/import")
def admin_objects_import() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return jsonify({"error": "file_required"}), 400
    is_preview = request.form.get("preview") == "1"
    raw_mapping = request.form.get("field_mapping", "")
    try:
        field_mapping = json.loads(raw_mapping) if raw_mapping else {}
    except json.JSONDecodeError:
        return jsonify({"error": "Некорректная настройка соответствия колонок."}), 400
    if not isinstance(field_mapping, dict):
        return jsonify({"error": "Некорректная настройка соответствия колонок."}), 400
    try:
        result = import_objects_csv(upload, commit=not is_preview, field_mapping=field_mapping)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    if result.get("needs_mapping"):
        if not is_preview:
            return jsonify({"error": "Сначала сопоставьте обязательные колонки и проверьте файл.", **result}), 422
        return jsonify({"is_preview": True, **result})
    if is_preview:
        return jsonify({"is_preview": True, **result})
    log_audit_event(
        action="objects_csv_import",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="object",
        entity_label=str(upload.filename),
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details=result,
    )
    return jsonify(result)


@admin_api.post("/api/admin/object-location/approximate")
def admin_object_location_approximate() -> object:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True) or {}
    district = str(payload.get("district", "")).strip()
    locality = str(payload.get("locality", "")).strip()
    approximate_address = str(payload.get("approximate_address", "")).strip()
    item = {
        "db_id": payload.get("db_id"),
        "name": str(payload.get("name", "")).strip(),
        "category": str(payload.get("category", "")).strip(),
        "district": district,
        "locality": locality,
        "approximate_address": approximate_address,
    }
    if district not in DISTRICTS:
        return jsonify({"error": "invalid_district"}), 400
    if not locality and not approximate_address:
        return jsonify({"error": "missing_location_hint"}), 400

    resolved = resolve_approximate_object_position(item)
    if not resolved:
        return jsonify({"error": "location_not_resolved"}), 404

    source = str(resolved.get("coordinate_source", "")).strip()
    reference_name = str(resolved.get("reference_name", "")).strip()
    if source == "approximate_address":
        hint = f"Точка выставлена приблизительно рядом с «{reference_name or locality or district}» по указанному ориентиру."
    elif source == "locality_area":
        hint = f"Точка выставлена в пределах населённого пункта «{reference_name or locality}»."
    else:
        hint = f"Точка выставлена приблизительно в пределах муниципалитета «{reference_name or district}»."

    return jsonify(
        {
            "latitude": resolved["latitude"],
            "longitude": resolved["longitude"],
            "coordinate_source": source,
            "reference_name": reference_name,
            "hint": hint,
        }
    )


@admin_api.post("/api/admin/object-location/search")
def admin_object_location_search() -> object:
    if not _current_admin():
        return jsonify({"error": "unauthorized"}), 401

    payload = request.get_json(silent=True) or {}
    district = str(payload.get("district", "")).strip()
    locality = str(payload.get("locality", "")).strip()
    approximate_address = str(payload.get("approximate_address", "")).strip()
    if district and district not in DISTRICTS:
        return jsonify({"error": "invalid_district"}), 400
    if not locality and not approximate_address:
        return jsonify({"error": "missing_location_hint"}), 400
    resolved_terms = resolve_osm_address_search_terms(approximate_address, locality=locality)

    search_requests = build_osm_address_search_requests(
        approximate_address,
        locality=locality,
        district=district,
    )
    if not search_requests:
        return jsonify({"error": "missing_query"}), 400

    selected_query = describe_osm_address_search_request(search_requests[0])
    results: list[dict[str, object]] = []
    had_successful_response = False
    network_error: Exception | None = None

    for search_request in search_requests:
        selected_query = describe_osm_address_search_request(search_request)
        try:
            raw_results = fetch_osm_address_results(search_request)
        except urllib.error.HTTPError as exc:
            current_app.logger.warning("OSM address search HTTP error for %s: %s", selected_query, exc)
            network_error = exc
            break
        except RuntimeError as exc:
            current_app.logger.warning("OSM address search network error for %s", selected_query)
            network_error = exc
            break

        had_successful_response = True
        ranked_results = rank_osm_address_results(
            [
                item
                for item in raw_results
                if isinstance(item, dict)
            ],
            expected_address=resolved_terms["address"] or approximate_address,
            expected_locality=resolved_terms["locality"] or locality,
            expected_district=district,
        )
        results = [
            formatted
            for formatted in (
                format_osm_address_result(item, fallback_district=district)
                for item in ranked_results
            )
            if formatted
        ]
        if results:
            break

    if not results and network_error and not had_successful_response:
        return jsonify({"error": "osm_address_search_failed"}), 502

    return jsonify({"query": selected_query, "results": results})


@admin_api.post("/api/admin/regenerate")
def admin_regenerate() -> Response | tuple[Response, int]:
    admin = _current_admin()
    if not admin:
        return jsonify({"error": "unauthorized"}), 401
    try:
        regenerate_map_snapshot()
    except Exception:
        current_app.logger.exception("Admin map snapshot regeneration failed")
        return jsonify({"error": "snapshot_regeneration_failed"}), 502
    log_audit_event(
        action="map_regenerate",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="map",
        entity_label="eao_snapshot.svg",
        ip_address=_request_ip_address(),
        user_agent=_request_user_agent(),
        details={"source": "modern_admin"},
    )
    return jsonify({"ok": True, "snapshot": "eao_snapshot.svg"})
