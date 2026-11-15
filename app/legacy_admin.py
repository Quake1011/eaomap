from __future__ import annotations

import csv
import io
from functools import wraps

from flask import Flask, Response, flash, redirect, render_template, request, session, url_for

from app.access_control import ADMIN_ROLE, current_admin as authenticated_admin
from app.admin_rules import DELETE_CONFIRM_WORD, delete_confirmation_matches
from app.data_access import (
    count_audit_log, count_objects, create_category, create_object, delete_category, delete_object,
    diff_object_payload, get_monitoring_snapshot, get_object, get_object_stats,
    list_admins, list_audit_log, list_categories, list_categories_with_usage, list_objects,
    log_audit_event, rename_category, update_object, verify_admin_credentials,
    CATEGORIES, DISTRICTS, OBJECT_READINESS_FILTERS, STATUSES,
)
from app.map_snapshot import regenerate_map_snapshot
from app.object_forms import (
    blank_object_form_state, blank_photo_slot, import_objects_csv, object_form_state,
    object_form_state_from_request, parse_object_form,
)
from app.pagination import build_pagination_items, parse_positive_int

PHOTO_SLOT_COUNT = 4
AUDIT_LOG_PAGE_SIZE = 50
OBJECTS_PAGE_SIZE = 30
CSV_EXPORT_FIELDS = [
    "db_id",
    "registry_id",
    "name",
    "category",
    "district",
    "locality",
    "status",
    "year",
    "stage",
    "description",
    "responsible",
    "customer",
    "supervisor",
    "contractor",
    "progress",
    "start_date",
    "deadline",
    "updated_at",
    "budget",
    "risk",
    "approximate_address",
    "source_name",
    "source_url",
    "source_date",
    "verification_status",
    "coordinate_method",
    "tags",
    "latitude",
    "longitude",
    "likes",
    "dislikes",
]
for _photo_slot in range(1, PHOTO_SLOT_COUNT + 1):
    CSV_EXPORT_FIELDS.extend([
        f"photo_{_photo_slot}_src",
        f"photo_{_photo_slot}_type",
        f"photo_{_photo_slot}_poster",
        f"photo_{_photo_slot}_alt",
        f"photo_{_photo_slot}_caption",
        f"photo_{_photo_slot}_updated_at",
        f"photo_{_photo_slot}_stage",
    ])

def current_admin() -> dict[str, object] | None:
    return authenticated_admin()


def _legacy_access_denied() -> Response:
    return Response(render_template("admin/forbidden.html"), status=403, mimetype="text/html")


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        admin = current_admin()
        if not admin:
            flash("Сначала войдите в админ-панель.", "warning")
            return redirect(url_for("admin_index"))
        if str(admin.get("role", ADMIN_ROLE)) != ADMIN_ROLE:
            return _legacy_access_denied()
        return view_func(*args, **kwargs)

    return wrapped


def session_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not current_admin():
            flash("Сначала войдите в админ-панель.", "warning")
            return redirect(url_for("admin_index"))
        return view_func(*args, **kwargs)

    return wrapped


def request_ip_address() -> str:
    forwarded = str(request.headers.get("X-Forwarded-For", "")).strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = str(request.headers.get("X-Real-IP", "")).strip()
    if real_ip:
        return real_ip
    return str(request.remote_addr or "").strip()


def request_user_agent() -> str:
    return str(request.headers.get("User-Agent", "")).strip()


def monitoring_filters_from_request(values) -> dict[str, object]:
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


def object_filters_from_request(values) -> dict[str, object]:
    readiness = str(values.get("readiness", "")).strip()
    return {
        "q": str(values.get("q", "")).strip(),
        "category": str(values.get("category", "")).strip(),
        "district": str(values.get("district", "")).strip(),
        "status": str(values.get("status", "")).strip(),
        "readiness": readiness if readiness in OBJECT_READINESS_FILTERS else "",
    }


def safe_admin_next_url(value: object) -> str:
    target = str(value or "").strip()
    if target.startswith("/admin") and not target.startswith("//"):
        return target
    return url_for("admin_objects")


def object_to_csv_row(item: dict[str, object]) -> dict[str, object]:
    row = {field: "" for field in CSV_EXPORT_FIELDS}
    row.update(
        {
            "db_id": item.get("db_id", ""),
            "registry_id": item.get("registry_id", ""),
            "name": item.get("name", ""),
            "category": item.get("category", ""),
            "district": item.get("district", ""),
            "locality": item.get("locality", ""),
            "status": item.get("status", ""),
            "year": item.get("year", ""),
            "stage": item.get("stage", ""),
            "description": item.get("description", ""),
            "responsible": item.get("responsible", ""),
            "customer": item.get("customer", ""),
            "supervisor": item.get("supervisor", ""),
            "contractor": item.get("contractor", ""),
            "progress": item.get("progress", 0),
            "start_date": item.get("start_date", ""),
            "deadline": item.get("deadline", ""),
            "updated_at": item.get("updated_at", ""),
            "budget": item.get("budget", ""),
            "risk": item.get("risk", ""),
            "approximate_address": item.get("approximate_address", ""),
            "source_name": item.get("source_name", ""),
            "source_url": item.get("source_url", ""),
            "source_date": item.get("source_date", ""),
            "verification_status": item.get("verification_status", "unverified"),
            "coordinate_method": item.get("coordinate_method", "unknown"),
            "tags": "; ".join(str(tag).strip() for tag in list(item.get("tags", []) or []) if str(tag).strip()),
            "latitude": "" if item.get("latitude") is None else item.get("latitude"),
            "longitude": "" if item.get("longitude") is None else item.get("longitude"),
            "likes": item.get("likes", 0),
            "dislikes": item.get("dislikes", 0),
        }
    )
    photos = list(item.get("photos", []) or [])
    while len(photos) < PHOTO_SLOT_COUNT:
        photos.append(blank_photo_slot())
    for index in range(PHOTO_SLOT_COUNT):
        photo = photos[index] or {}
        slot = index + 1
        row[f"photo_{slot}_src"] = str(photo.get("src", "")).strip()
        row[f"photo_{slot}_type"] = str(photo.get("type", "image")).strip()
        row[f"photo_{slot}_poster"] = str(photo.get("poster", "")).strip()
        row[f"photo_{slot}_alt"] = str(photo.get("alt", "")).strip()
        row[f"photo_{slot}_caption"] = str(photo.get("caption", "")).strip()
        row[f"photo_{slot}_updated_at"] = str(photo.get("updated_at", "")).strip()
        row[f"photo_{slot}_stage"] = str(photo.get("stage", "")).strip()
    return row

def admin_index() -> object:
    admin = current_admin()
    if admin and str(admin.get("role", ADMIN_ROLE)) != ADMIN_ROLE:
        return _legacy_access_denied()
    if admin:
        return redirect(url_for("admin_monitoring"))
    return render_template("admin/login.html")

def admin_login() -> object:
    username = str(request.form.get("username", "")).strip()
    password = str(request.form.get("password", ""))
    admin = verify_admin_credentials(username, password)
    if not admin:
        log_audit_event(
            action="login_failed",
            username=username,
            entity_type="session",
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details={"reason": "invalid_credentials"},
        )
        flash("Неверный логин или пароль.", "error")
        return redirect(url_for("admin_index"))
    session.clear()
    session["admin_id"] = int(admin["id"])
    log_audit_event(
        action="login_success",
        admin_id=int(admin["id"]),
        username=str(admin["username"]),
        entity_type="session",
        ip_address=request_ip_address(),
        user_agent=request_user_agent(),
    )
    flash("Вход выполнен.", "success")
    return redirect(url_for("admin_monitoring"))


@session_required
def admin_logout() -> object:
    admin = current_admin()
    if admin:
        log_audit_event(
            action="logout",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="session",
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
        )
    session.clear()
    flash("Сеанс завершён.", "success")
    return redirect(url_for("admin_index"))

@login_required
def admin_monitoring() -> object:
    filters = monitoring_filters_from_request(request.args)
    monitoring = get_monitoring_snapshot(filters)
    page = parse_positive_int(request.args.get("page", 1), 1)
    total_audit_rows = count_audit_log(filters)
    total_pages = max(1, (total_audit_rows + AUDIT_LOG_PAGE_SIZE - 1) // AUDIT_LOG_PAGE_SIZE)
    page = min(page, total_pages)
    audit_rows = list_audit_log(
        filters,
        limit=AUDIT_LOG_PAGE_SIZE,
        offset=(page - 1) * AUDIT_LOG_PAGE_SIZE,
    )
    return render_template(
        "admin/monitoring.html",
        monitoring=monitoring,
        audit_rows=audit_rows,
        audit_pagination={
            "page": page,
            "page_size": AUDIT_LOG_PAGE_SIZE,
            "total_items": total_audit_rows,
            "total_pages": total_pages,
            "has_prev": page > 1,
            "has_next": page < total_pages,
            "pages": build_pagination_items(page, total_pages),
        },
        filters=filters,
        admin_accounts=list_admins(),
        audit_actions=[
            "login_success",
            "login_failed",
            "logout",
            "object_create",
            "object_update",
            "object_delete",
            "map_regenerate",
            "public_feedback_vote",
            "public_review_moderated",
            "public_report_updated",
            "poll_create",
            "poll_status_change",
            "project_activity_create",
            "project_activity_review",
            "media_upload",
            "demo_reseed",
            "objects_csv_import",
            "objects_csv_export",
        ],
        audit_entity_types=[
            "session",
            "object",
            "map",
            "seed",
            "system",
            "category",
            "review",
            "report",
            "poll",
            "media",
            "project_activity",
        ],
    )

@login_required
def admin_objects() -> object:
    filters = object_filters_from_request(request.args)
    page = parse_positive_int(request.args.get("page", 1), 1)
    total_objects = count_objects(filters)
    total_pages = max(1, (total_objects + OBJECTS_PAGE_SIZE - 1) // OBJECTS_PAGE_SIZE)
    page = min(page, total_pages)
    objects = list_objects(
        filters,
        limit=OBJECTS_PAGE_SIZE,
        offset=(page - 1) * OBJECTS_PAGE_SIZE,
    )
    stats = get_object_stats()
    return render_template(
        "admin/objects.html",
        objects=objects,
        stats=stats,
        category_rows=list_categories_with_usage(),
        filters=filters,
        csv_export_url=url_for("admin_objects_export", **request.args.to_dict(flat=True)),
        csv_fields=CSV_EXPORT_FIELDS,
        objects_pagination={
            "page": page,
            "page_size": OBJECTS_PAGE_SIZE,
            "total_items": total_objects,
            "total_pages": total_pages,
            "has_prev": page > 1,
            "has_next": page < total_pages,
            "pages": build_pagination_items(page, total_pages),
        },
    )

@login_required
def admin_objects_export() -> object:
    admin = current_admin()
    filters = object_filters_from_request(request.args)
    objects = list_objects(filters)
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=CSV_EXPORT_FIELDS, delimiter=";")
    writer.writeheader()
    for item in objects:
        writer.writerow(object_to_csv_row(item))
    response = Response(
        "\ufeff" + csv_buffer.getvalue(),
        content_type="text/csv; charset=utf-8",
    )
    response.headers["Content-Disposition"] = 'attachment; filename="eao-objects-export.csv"'
    if admin:
        log_audit_event(
            action="objects_csv_export",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="object",
            entity_label="eao-objects-export.csv",
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details={"target_objects": len(objects)},
        )
    return response

@login_required
def admin_objects_import() -> object:
    admin = current_admin()
    next_url = safe_admin_next_url(request.form.get("next"))
    upload = request.files.get("file")
    if not upload or not upload.filename:
        flash("Выберите CSV-файл для импорта.", "error")
        return redirect(next_url)
    try:
        import_result = import_objects_csv(upload)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(next_url)
    if admin:
        log_audit_event(
            action="objects_csv_import",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="object",
            entity_label=str(upload.filename),
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details=import_result,
        )
    flash(
        f"Импорт завершён: создано {import_result['created']}, обновлено {import_result['updated']}, пропущено {import_result['skipped']}.",
        "success",
    )
    return redirect(next_url)

@login_required
def admin_category_create() -> object:
    admin = current_admin()
    category_name = str(request.form.get("name", "")).strip()
    next_url = safe_admin_next_url(request.form.get("next"))
    existing_categories = {category.casefold() for category in list_categories()}
    try:
        created_name = create_category(category_name)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(next_url)
    created_now = created_name.casefold() not in existing_categories
    if admin and created_now:
        log_audit_event(
            action="category_create",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="category",
            entity_label=created_name,
            category=created_name,
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details={"new_name": created_name},
        )
    if created_now:
        flash(f"Категория «{created_name}» добавлена.", "success")
    else:
        flash(f"Категория «{created_name}» уже существует.", "warning")
    return redirect(next_url)

@login_required
def admin_category_rename() -> object:
    admin = current_admin()
    current_name = str(request.form.get("current_name", "")).strip()
    new_name = str(request.form.get("name", "")).strip()
    next_url = safe_admin_next_url(request.form.get("next"))
    try:
        result = rename_category(current_name, new_name)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(next_url)
    if admin:
        log_audit_event(
            action="category_rename",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="category",
            entity_label=str(result["old_name"]),
            category=str(result["new_name"]),
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details=result,
        )
    if result["merged"]:
        flash(
            f"Категория «{result['old_name']}» объединена с категорией «{result['new_name']}».",
            "success",
        )
    else:
        flash(
            f"Категория «{result['old_name']}» переименована в «{result['new_name']}».",
            "success",
        )
    return redirect(next_url)

@login_required
def admin_category_delete() -> object:
    admin = current_admin()
    category_name = str(request.form.get("name", "")).strip()
    next_url = safe_admin_next_url(request.form.get("next"))
    if not delete_confirmation_matches(request.form.get("delete_confirm_word")):
        flash(
            f"Удаление отменено. Для удаления нужно ввести проверочное слово «{DELETE_CONFIRM_WORD}».",
            "error",
        )
        return redirect(next_url)
    try:
        result = delete_category(category_name)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(next_url)
    if admin:
        log_audit_event(
            action="category_delete",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="category",
            entity_label=str(result["name"]),
            category=str(result["name"]),
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details={"deleted": True, **result},
        )
    flash(f"Категория «{result['name']}» удалена.", "success")
    return redirect(next_url)

@login_required
def admin_object_create() -> object:
    admin = current_admin()
    if request.method == "POST":
        payload = parse_object_form(request.form)
        try:
            object_id = create_object(payload)
            created = get_object(object_id)
            if created and admin:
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
                    ip_address=request_ip_address(),
                    user_agent=request_user_agent(),
                    details={"created_fields": payload},
                )
            flash("Объект добавлен.", "success")
            return redirect(url_for("admin_object_edit", object_id=object_id))
        except ValueError as error:
            flash(str(error), "error")
            return render_template(
                "admin/object_form.html",
                page_title="Новый объект",
                submit_label="Сохранить объект",
                object_data=object_form_state_from_request(request.form),
                form_action=url_for("admin_object_create"),
                is_new=True,
            )

    return render_template(
        "admin/object_form.html",
        page_title="Новый объект",
        submit_label="Сохранить объект",
        object_data=blank_object_form_state(),
        form_action=url_for("admin_object_create"),
        is_new=True,
    )

@login_required
def admin_object_edit(object_id: int) -> object:
    admin = current_admin()
    existing = get_object(object_id)
    if not existing:
        flash("Объект не найден.", "error")
        return redirect(url_for("admin_objects"))

    if request.method == "POST":
        payload = parse_object_form(request.form, existing=existing)
        try:
            update_object(object_id, payload)
            updated = get_object(object_id)
            if updated and admin:
                changes = diff_object_payload(existing, updated)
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
                    ip_address=request_ip_address(),
                    user_agent=request_user_agent(),
                    details={"changed_fields": changes},
                )
            flash("Объект обновлён.", "success")
            return redirect(url_for("admin_object_edit", object_id=object_id))
        except ValueError as error:
            flash(str(error), "error")
            return render_template(
                "admin/object_form.html",
                page_title=f"Редактирование: {existing['name']}",
                submit_label="Сохранить изменения",
                object_data=object_form_state_from_request(request.form, object_id=object_id),
                form_action=url_for("admin_object_edit", object_id=object_id),
                is_new=False,
            )

    return render_template(
        "admin/object_form.html",
        page_title=f"Редактирование: {existing['name']}",
        submit_label="Сохранить изменения",
        object_data=object_form_state(existing),
        form_action=url_for("admin_object_edit", object_id=object_id),
        is_new=False,
    )

@login_required
def admin_object_delete(object_id: int) -> object:
    admin = current_admin()
    next_url = safe_admin_next_url(request.form.get("next") or url_for("admin_objects"))
    existing = get_object(object_id)
    if not existing:
        flash("Объект уже удалён.", "warning")
        return redirect(next_url)
    if not delete_confirmation_matches(request.form.get("delete_confirm_word")):
        flash(f"Удаление отменено. Для удаления нужно ввести проверочное слово «{DELETE_CONFIRM_WORD}».", "error")
        return redirect(next_url)
    delete_object(object_id)
    if admin:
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
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details={"deleted": True},
        )
    flash(f"Объект «{existing['name']}» удалён.", "success")
    return redirect(next_url)

@login_required
def admin_regenerate() -> object:
    admin = current_admin()
    regenerate_map_snapshot()
    if admin:
        log_audit_event(
            action="map_regenerate",
            admin_id=int(admin["id"]),
            username=str(admin["username"]),
            entity_type="map",
            entity_label="eao_snapshot.svg",
            ip_address=request_ip_address(),
            user_agent=request_user_agent(),
            details={"source": "admin"},
        )
    flash("SVG-карта пересобрана из данных БД.", "success")
    return redirect(url_for("admin_monitoring"))

def register_legacy_admin_routes(app: Flask) -> None:
    routes = (
        ("/admin", "admin_index", ("GET",)),
        ("/admin/login", "admin_login", ("POST",)),
        ("/admin/logout", "admin_logout", ("POST",)),
        ("/admin/monitoring", "admin_monitoring", ("GET",)),
        ("/admin/objects", "admin_objects", ("GET",)),
        ("/admin/objects/export.csv", "admin_objects_export", ("GET",)),
        ("/admin/objects/import", "admin_objects_import", ("POST",)),
        ("/admin/categories", "admin_category_create", ("POST",)),
        ("/admin/categories/rename", "admin_category_rename", ("POST",)),
        ("/admin/categories/delete", "admin_category_delete", ("POST",)),
        ("/admin/objects/new", "admin_object_create", ("GET", "POST")),
        ("/admin/objects/<int:object_id>/edit", "admin_object_edit", ("GET", "POST")),
        ("/admin/objects/<int:object_id>/delete", "admin_object_delete", ("POST",)),
        ("/admin/regenerate", "admin_regenerate", ("POST",)),
    )
    for rule, endpoint, methods in routes:
        app.add_url_rule(rule, endpoint=endpoint, view_func=globals()[endpoint], methods=list(methods))
