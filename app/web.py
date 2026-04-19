from __future__ import annotations

import csv
import io
import json
import os
import secrets
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from app.database import (
    CATEGORIES,
    DATABASE_PATH,
    DISTRICTS,
    STATUSES,
    add_object_feedback,
    count_audit_log,
    count_objects,
    create_category,
    create_object,
    delete_category,
    delete_object,
    diff_object_payload,
    fetch_objects_for_map,
    get_admin,
    get_monitoring_snapshot,
    get_object,
    get_object_stats,
    get_public_object_feedback,
    initialize_database,
    list_admins,
    list_audit_log,
    list_categories,
    list_categories_with_usage,
    list_objects,
    list_public_objects,
    log_audit_event,
    rename_category,
    sync_object_map_positions,
    update_object,
    verify_admin_credentials,
)
from app.osm_bundle import get_map_bundle, resolve_object_coordinates, resolve_single_object_coordinates
from generate_eao_svg import generate_snapshot


ROOT_DIR = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT_DIR / "eao_snapshot.svg"
SVG_CACHE_PATH = ROOT_DIR / "cache" / "eao_osm.json"
SVG_SOURCE_DIRS = (
    ROOT_DIR / "app" / "templates" / "svg",
    ROOT_DIR / "app" / "static" / "svg",
)
SVG_SOURCE_FILES = (
    ROOT_DIR / "generate_eao_svg.py",
    ROOT_DIR / "app" / "svg_assets.py",
)

PHOTO_SLOT_COUNT = 4
AUDIT_LOG_PAGE_SIZE = 50
OBJECTS_PAGE_SIZE = 30
FEEDBACK_CLIENT_COOKIE_NAME = "eao_feedback_client"
FEEDBACK_CLIENT_COOKIE_MAX_AGE = 60 * 60 * 24 * 365 * 2
CSV_EXPORT_FIELDS = [
    "db_id",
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
    "tags",
    "latitude",
    "longitude",
    "likes",
    "dislikes",
]
for _photo_slot in range(1, PHOTO_SLOT_COUNT + 1):
    CSV_EXPORT_FIELDS.extend([
        f"photo_{_photo_slot}_src",
        f"photo_{_photo_slot}_alt",
        f"photo_{_photo_slot}_caption",
        f"photo_{_photo_slot}_updated_at",
        f"photo_{_photo_slot}_stage",
    ])

DELETE_CONFIRM_WORD = "УДАЛИТЬ"

AUDIT_ACTION_LABELS = {
    "login_success": "Успешный вход",
    "login_failed": "Неудачный вход",
    "logout": "Выход из админки",
    "object_create": "Создание объекта",
    "object_update": "Изменение объекта",
    "object_delete": "Удаление объекта",
    "category_create": "Создание категории",
    "category_rename": "Переименование категории",
    "category_delete": "Удаление категории",
    "map_regenerate": "Пересборка карты",
    "public_feedback_vote": "Публичное голосование",
    "demo_reseed": "Перезагрузка демо-данных",
    "objects_csv_import": "Импорт объектов из CSV",
    "objects_csv_export": "Экспорт объектов в CSV",
}

AUDIT_ENTITY_TYPE_LABELS = {
    "session": "Сессия",
    "object": "Объект",
    "category": "Категория",
    "map": "Карта",
    "seed": "Демо-данные",
    "system": "Система",
}

AUDIT_ACTOR_LABELS = {
    "public": "Публичный доступ",
    "system": "Система",
}

AUDIT_DETAIL_KEY_LABELS = {
    "vote": "голос",
    "state": "состояние",
    "source": "источник",
    "deleted": "удалено",
    "old_name": "старое_название",
    "new_name": "новое_название",
    "merged": "объединено",
    "affected_objects": "затронуто_объектов",
    "affected_audit_rows": "затронуто_событий_аудита",
    "target_objects": "количество_объектов",
    "reason": "причина",
    "note": "примечание",
    "created_fields": "созданные_поля",
    "changed_fields": "изменённые_поля",
}

AUDIT_DETAIL_VALUE_LABELS = {
    "like": "за",
    "dislike": "против",
    "created": "создано",
    "already_voted": "голос уже учтён",
    "rate_limited": "ограничено по частоте",
    "invalid_credentials": "неверный логин или пароль",
    "public_map": "публичная карта",
    "admin": "админка",
    "public": "публичный доступ",
    "true": "да",
    "false": "нет",
}


def env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def is_dev_mode() -> bool:
    if "EAO_DEV" in os.environ:
        return env_flag("EAO_DEV", True)
    if "FLASK_DEBUG" in os.environ:
        return env_flag("FLASK_DEBUG", True)
    return True


def translate_audit_action(action: str | object) -> str:
    raw = str(action or "").strip()
    return AUDIT_ACTION_LABELS.get(raw, raw or "—")


def translate_audit_entity_type(entity_type: str | object) -> str:
    raw = str(entity_type or "").strip()
    return AUDIT_ENTITY_TYPE_LABELS.get(raw, raw or "—")


def translate_audit_actor(username: str | object) -> str:
    raw = str(username or "").strip()
    if not raw:
        return "Система"
    return AUDIT_ACTOR_LABELS.get(raw, raw)


def translate_audit_detail_value(value: object) -> object:
    if isinstance(value, dict):
        return {
            AUDIT_DETAIL_KEY_LABELS.get(str(key), str(key)): translate_audit_detail_value(inner_value)
            for key, inner_value in value.items()
        }
    if isinstance(value, list):
        return [translate_audit_detail_value(item) for item in value]
    if isinstance(value, bool):
        return AUDIT_DETAIL_VALUE_LABELS["true" if value else "false"]
    if isinstance(value, str):
        return AUDIT_DETAIL_VALUE_LABELS.get(value, value)
    return value


def format_audit_details(details: object) -> str:
    translated = translate_audit_detail_value(details)
    return json.dumps(translated, ensure_ascii=False, indent=2)


def build_pagination_items(page: int, total_pages: int) -> list[int | None]:
    if total_pages <= 1:
        return [1]
    if total_pages <= 7:
        return list(range(1, total_pages + 1))

    items: list[int | None] = [1]
    start = max(2, page - 1)
    end = min(total_pages - 1, page + 1)

    if start > 2:
        items.append(None)
    for current in range(start, end + 1):
        items.append(current)
    if end < total_pages - 1:
        items.append(None)
    items.append(total_pages)
    return items


def parse_positive_int(value: object, default: int) -> int:
    try:
        parsed = int(str(value))
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def ensure_feedback_client_token() -> tuple[str, bool]:
    raw_token = str(request.cookies.get(FEEDBACK_CLIENT_COOKIE_NAME, "")).strip()
    if raw_token and 16 <= len(raw_token) <= 128:
        return raw_token, False
    return secrets.token_urlsafe(24), True


def attach_feedback_cookie(response: Response, token: str, *, refresh: bool = False) -> Response:
    if not token:
        return response
    if refresh or not request.cookies.get(FEEDBACK_CLIENT_COOKIE_NAME):
        response.set_cookie(
            FEEDBACK_CLIENT_COOKIE_NAME,
            token,
            max_age=FEEDBACK_CLIENT_COOKIE_MAX_AGE,
            httponly=True,
            samesite="Lax",
            secure=request.is_secure,
        )
    return response


def delete_confirmation_matches(value: object) -> bool:
    normalized = " ".join(str(value or "").strip().upper().split())
    return normalized == DELETE_CONFIRM_WORD


def create_app() -> Flask:
    dev_mode = is_dev_mode()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = os.environ.get("EAO_ADMIN_SECRET", "eao-admin-dev-secret")
    app.config.update(
        TEMPLATES_AUTO_RELOAD=dev_mode,
        SEND_FILE_MAX_AGE_DEFAULT=0 if dev_mode else None,
    )
    app.jinja_env.auto_reload = dev_mode
    initialize_database()

    @app.context_processor
    def inject_globals() -> dict[str, object]:
        def update_query(**updates: object) -> str:
            query = request.args.to_dict(flat=True)
            for key, value in updates.items():
                if value in {None, ""}:
                    query.pop(key, None)
                else:
                    query[key] = str(value)
            return url_for(request.endpoint or "index", **query)

        return {
            "current_admin": current_admin(),
            "categories": list_categories(),
            "statuses": STATUSES,
            "districts": DISTRICTS,
            "delete_confirm_word": DELETE_CONFIRM_WORD,
            "database_path": str(DATABASE_PATH),
            "update_query": update_query,
            "translate_audit_action": translate_audit_action,
            "translate_audit_entity_type": translate_audit_entity_type,
            "translate_audit_actor": translate_audit_actor,
            "translate_audit_details": translate_audit_detail_value,
            "format_audit_details": format_audit_details,
        }

    @app.after_request
    def disable_cache_in_dev(response):
        if not dev_mode or request.method != "GET":
            return response
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.get("/")
    def index() -> object:
        return render_template("public/index.html")

    @app.get("/favicon.ico")
    def favicon() -> object:
        return Response(status=204)

    @app.get("/eao_snapshot.svg")
    def map_snapshot() -> object:
        ensure_map_snapshot()
        return send_file(SVG_PATH, mimetype="image/svg+xml", max_age=0)

    @app.get("/api/public/objects")
    def public_objects() -> object:
        response = jsonify({
            "objects": resolve_object_coordinates(list_public_objects()),
            "categories": list_categories(),
        })
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/public/map")
    def public_map_bundle() -> object:
        response = jsonify(get_map_bundle())
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/public/objects/<int:object_id>")
    def public_object_detail(object_id: int) -> object:
        feedback_client_token, created_client_token = ensure_feedback_client_token()
        detail = resolve_single_object_coordinates(get_object(object_id, with_frontend_id=True))
        if not detail:
            return jsonify({"error": "object_not_found"}), 404
        feedback = get_public_object_feedback(
            object_id,
            request_ip_address(),
            client_token=feedback_client_token,
        ) or {}
        response = jsonify({**detail, "feedback": feedback})
        response.headers["Cache-Control"] = "no-store"
        return attach_feedback_cookie(response, feedback_client_token, refresh=created_client_token)

    @app.get("/api/objects/<int:object_id>/feedback")
    def object_feedback(object_id: int) -> object:
        feedback_client_token, created_client_token = ensure_feedback_client_token()
        feedback = get_public_object_feedback(
            object_id,
            request_ip_address(),
            client_token=feedback_client_token,
        )
        if not feedback:
            return jsonify({"error": "object_not_found"}), 404
        return attach_feedback_cookie(jsonify(feedback), feedback_client_token, refresh=created_client_token)

    @app.post("/api/objects/<int:object_id>/feedback")
    def object_feedback_vote(object_id: int) -> object:
        feedback_client_token, created_client_token = ensure_feedback_client_token()
        payload = request.get_json(silent=True) or {}
        vote = str(payload.get("vote", "")).strip().lower()
        if vote not in {"like", "dislike"}:
            return jsonify({"error": "invalid_vote"}), 400
        detail = get_object(object_id)
        feedback_result = add_object_feedback(
            object_id,
            vote,
            request_ip_address(),
            client_token=feedback_client_token,
            user_agent=request_user_agent(),
        )
        if feedback_result is None:
            return jsonify({"error": "object_not_found"}), 404
        feedback_state, feedback = feedback_result
        if detail:
            log_audit_event(
                action="public_feedback_vote",
                username="public",
                entity_type="object",
                entity_id=detail["db_id"],
                entity_label=str(detail["name"]),
                district=str(detail["district"]),
                category=str(detail["category"]),
                status=str(detail["status"]),
                ip_address=request_ip_address(),
                user_agent=request_user_agent(),
                details={"vote": vote, "state": feedback_state},
            )
        response = jsonify(feedback)
        response = attach_feedback_cookie(response, feedback_client_token, refresh=created_client_token)
        if feedback_state == "rate_limited":
            response.status_code = 429
            return response
        if feedback_state == "already_voted":
            response = attach_feedback_cookie(
                jsonify({"error": "already_voted", **feedback}),
                feedback_client_token,
                refresh=created_client_token,
            )
            response.status_code = 409
            return response
        return response

    @app.get("/admin")
    def admin_index() -> object:
        if current_admin():
            return redirect(url_for("admin_monitoring"))
        return render_template("admin/login.html")

    @app.post("/admin/login")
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

    @app.post("/admin/logout")
    @login_required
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

    @app.get("/admin/monitoring")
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
            ],
        )

    @app.get("/admin/objects")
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

    @app.get("/admin/objects/export.csv")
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

    @app.post("/admin/objects/import")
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

    @app.post("/admin/categories")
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

    @app.post("/admin/categories/rename")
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

    @app.post("/admin/categories/delete")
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

    @app.route("/admin/objects/new", methods=["GET", "POST"])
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

    @app.route("/admin/objects/<int:object_id>/edit", methods=["GET", "POST"])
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

    @app.post("/admin/objects/<int:object_id>/delete")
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

    @app.post("/admin/regenerate")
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

    return app


def current_admin() -> dict[str, object] | None:
    admin_id = session.get("admin_id")
    if not admin_id:
        return None
    return get_admin(int(admin_id))


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not current_admin():
            flash("Сначала войдите в админ-панель.", "warning")
            return redirect(url_for("admin_index"))
        return view_func(*args, **kwargs)

    return wrapped


def ensure_map_snapshot() -> None:
    if not snapshot_needs_regeneration():
        return
    regenerate_map_snapshot()


def regenerate_map_snapshot() -> None:
    snapshot = generate_snapshot(
        output_path=SVG_PATH,
        cache_path=SVG_CACHE_PATH,
        repair_objects=fetch_objects_for_map(),
    )
    sync_object_map_positions(snapshot.get("positioned_objects", []))


def snapshot_needs_regeneration() -> bool:
    if not SVG_PATH.exists():
        return True
    snapshot_mtime = SVG_PATH.stat().st_mtime
    dependency_paths = [DATABASE_PATH, *SVG_SOURCE_FILES]
    dependency_paths.extend(iter_snapshot_dependency_files())
    for dependency_path in dependency_paths:
        if not dependency_path.exists():
            continue
        if dependency_path.stat().st_mtime > snapshot_mtime:
            return True
    return False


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


def iter_snapshot_dependency_files() -> list[Path]:
    dependency_files: list[Path] = []
    for source_dir in SVG_SOURCE_DIRS:
        if not source_dir.exists():
            continue
        dependency_files.extend(path for path in source_dir.rglob("*") if path.is_file())
    return dependency_files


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
    return {
        "q": str(values.get("q", "")).strip(),
        "category": str(values.get("category", "")).strip(),
        "district": str(values.get("district", "")).strip(),
        "status": str(values.get("status", "")).strip(),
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
        row[f"photo_{slot}_alt"] = str(photo.get("alt", "")).strip()
        row[f"photo_{slot}_caption"] = str(photo.get("caption", "")).strip()
        row[f"photo_{slot}_updated_at"] = str(photo.get("updated_at", "")).strip()
        row[f"photo_{slot}_stage"] = str(photo.get("stage", "")).strip()
    return row


def parse_csv_upload(file_storage) -> csv.DictReader:
    payload = file_storage.read()
    if not payload:
        raise ValueError("CSV-файл пустой.")
    for encoding in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            text = payload.decode(encoding)
            break
        except UnicodeDecodeError:
            text = ""
    if not text:
        raise ValueError("Не удалось прочитать CSV. Используйте UTF-8 или Windows-1251.")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,")
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    except csv.Error:
        reader = csv.DictReader(io.StringIO(text), delimiter=";")
    if not reader.fieldnames:
        raise ValueError("В CSV отсутствует строка заголовков.")
    return reader


def parse_non_negative_int(value: object, error_message: str, default: int = 0) -> int:
    raw = str(value if value is not None else default).strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError as error:
        raise ValueError(error_message) from error


def parse_object_values(
    values,
    *,
    available_categories: list[str] | None = None,
    existing: dict[str, object] | None = None,
) -> dict[str, object]:
    available_category_values = list(available_categories or list_categories())
    default_category = (
        str(existing.get("category", "")).strip()
        if existing and str(existing.get("category", "")).strip()
        else (available_category_values[0] if available_category_values else CATEGORIES[0])
    )
    default_district = (
        str(existing.get("district", "")).strip()
        if existing and str(existing.get("district", "")).strip()
        else DISTRICTS[0]
    )
    default_status = (
        str(existing.get("status", "")).strip()
        if existing and str(existing.get("status", "")).strip()
        else STATUSES[0]
    )

    def field_value(name: str, default: object = "") -> str:
        fallback = existing.get(name, default) if existing else default
        return str(values.get(name, fallback) or "").strip()

    name = field_value("name")
    category = field_value("category", default_category) or default_category
    district = field_value("district", default_district) or default_district
    locality = field_value("locality")
    status = field_value("status", default_status) or default_status
    year = field_value("year")
    stage = field_value("stage")

    if not name:
        raise ValueError("Название объекта обязательно.")
    if not category:
        raise ValueError("Укажите категорию.")
    if available_category_values and category not in available_category_values and len(category) < 2:
        raise ValueError("Название категории слишком короткое.")
    if district not in DISTRICTS:
        raise ValueError("Муниципалитет выбран некорректно.")
    if status not in STATUSES:
        raise ValueError("Статус выбран некорректно.")
    if not locality:
        raise ValueError("Укажите населённый пункт.")
    if not year:
        raise ValueError("Укажите год.")
    if not stage:
        raise ValueError("Укажите текущий этап.")

    progress_default = existing.get("progress", 0) if existing else 0
    progress = min(100, parse_non_negative_int(values.get("progress", progress_default), "Прогресс должен быть числом от 0 до 100."))

    tags_source = field_value("tags", ", ".join(str(tag).strip() for tag in list(existing.get("tags", []) or []) if str(tag).strip()) if existing else "")
    tags = [
        token.strip()
        for token in tags_source.replace(";", ",").split(",")
        if token.strip()
    ]

    existing_photos = list(existing.get("photos", []) or []) if existing else []
    while len(existing_photos) < PHOTO_SLOT_COUNT:
        existing_photos.append(blank_photo_slot())
    photos: list[dict[str, str]] = []
    for index in range(PHOTO_SLOT_COUNT):
        slot = index + 1
        base_photo = existing_photos[index] or {}
        photo = {
            "src": field_value(f"photo_{slot}_src", base_photo.get("src", "")),
            "alt": field_value(f"photo_{slot}_alt", base_photo.get("alt", "")),
            "caption": field_value(f"photo_{slot}_caption", base_photo.get("caption", "")),
            "updated_at": field_value(f"photo_{slot}_updated_at", base_photo.get("updated_at", "")),
            "stage": field_value(f"photo_{slot}_stage", base_photo.get("stage", "")) or stage,
        }
        if any(photo.values()):
            if not photo["alt"]:
                photo["alt"] = name
            if not photo["caption"]:
                photo["caption"] = f"{name} · {locality}"
            photos.append(photo)

    latitude_raw = field_value("latitude", "" if not existing or existing.get("latitude") is None else existing.get("latitude"))
    longitude_raw = field_value("longitude", "" if not existing or existing.get("longitude") is None else existing.get("longitude"))
    try:
        latitude = float(latitude_raw.replace(",", ".")) if latitude_raw else None
        longitude = float(longitude_raw.replace(",", ".")) if longitude_raw else None
    except ValueError as error:
        raise ValueError("Широта и долгота должны быть числами.") from error

    if latitude is not None and not (45.0 <= latitude <= 55.0):
        raise ValueError("Широта выходит за допустимые границы ЕАО.")
    if longitude is not None and not (128.0 <= longitude <= 136.0):
        raise ValueError("Долгота выходит за допустимые границы ЕАО.")

    likes_default = existing.get("likes", 0) if existing else 0
    dislikes_default = existing.get("dislikes", 0) if existing else 0

    return {
        "name": name,
        "category": category,
        "district": district,
        "locality": locality,
        "status": status,
        "year": year,
        "stage": stage,
        "description": field_value("description"),
        "responsible": field_value("responsible"),
        "customer": field_value("customer"),
        "supervisor": field_value("supervisor"),
        "contractor": field_value("contractor"),
        "progress": progress,
        "start_date": field_value("start_date"),
        "deadline": field_value("deadline"),
        "updated_at": field_value("updated_at"),
        "budget": field_value("budget"),
        "risk": field_value("risk"),
        "tags": tags,
        "photos": photos,
        "likes": parse_non_negative_int(values.get("likes", likes_default), "Количество лайков должно быть числом.", likes_default),
        "dislikes": parse_non_negative_int(values.get("dislikes", dislikes_default), "Количество дизлайков должно быть числом.", dislikes_default),
        "map_x": None,
        "map_y": None,
        "latitude": latitude,
        "longitude": longitude,
    }


def import_objects_csv(file_storage) -> dict[str, int]:
    reader = parse_csv_upload(file_storage)
    existing_objects = {int(item["db_id"]): item for item in fetch_objects_for_map()}
    seen_object_ids: set[int] = set()
    available_categories = list_categories()
    queued_updates: list[tuple[int | None, dict[str, object]]] = []
    created = 0
    updated = 0
    skipped = 0

    for line_number, raw_row in enumerate(reader, start=2):
        row = {
            str(key).strip(): str(value or "").strip()
            for key, value in (raw_row or {}).items()
            if key is not None
        }
        if not any(row.values()):
            skipped += 1
            continue
        object_id: int | None = None
        existing = None
        object_id_raw = row.get("db_id", "")
        if object_id_raw:
            try:
                object_id = int(object_id_raw)
            except ValueError as error:
                raise ValueError(f"Строка {line_number}: некорректный db_id.") from error
            if object_id in seen_object_ids:
                raise ValueError(f"Строка {line_number}: db_id={object_id} повторяется в CSV.")
            seen_object_ids.add(object_id)
            existing = existing_objects.get(object_id)
            if not existing:
                raise ValueError(f"Строка {line_number}: объект с db_id={object_id} не найден.")
        try:
            payload = parse_object_values(row, available_categories=available_categories, existing=existing)
        except ValueError as error:
            raise ValueError(f"Строка {line_number}: {error}") from error
        if payload["category"] not in available_categories:
            available_categories.append(str(payload["category"]))
        queued_updates.append((object_id, payload))

    if not queued_updates:
        raise ValueError("В CSV нет строк для импорта.")

    for object_id, payload in queued_updates:
        if object_id:
            update_object(object_id, payload)
            updated += 1
        else:
            create_object(payload)
            created += 1

    return {"created": created, "updated": updated, "skipped": skipped}


def blank_object_form_state() -> dict[str, object]:
    available_categories = list_categories()
    return {
        "db_id": None,
        "name": "",
        "category": available_categories[0] if available_categories else CATEGORIES[0],
        "district": DISTRICTS[0],
        "locality": "",
        "status": STATUSES[0],
        "year": "2026",
        "stage": "",
        "description": "",
        "responsible": "",
        "customer": "",
        "supervisor": "",
        "contractor": "",
        "progress": 0,
        "start_date": "",
        "deadline": "",
        "updated_at": "",
        "budget": "",
        "risk": "",
        "tags_text": "",
        "latitude": "",
        "longitude": "",
        "photos": [blank_photo_slot() for _ in range(PHOTO_SLOT_COUNT)],
    }


def blank_photo_slot() -> dict[str, str]:
    return {"src": "", "alt": "", "caption": "", "updated_at": "", "stage": ""}


def object_form_state(item: dict[str, object]) -> dict[str, object]:
    item = resolve_single_object_coordinates(item) or item
    state = blank_object_form_state()
    state.update(
        {
            "db_id": item.get("db_id"),
            "name": item.get("name", ""),
            "category": item.get("category", state["category"]),
            "district": item.get("district", DISTRICTS[0]),
            "locality": item.get("locality", ""),
            "status": item.get("status", STATUSES[0]),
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
            "tags_text": ", ".join(item.get("tags", []) or []),
            "latitude": "" if item.get("latitude") is None else item.get("latitude"),
            "longitude": "" if item.get("longitude") is None else item.get("longitude"),
        }
    )
    photos = list(item.get("photos", []) or [])
    while len(photos) < PHOTO_SLOT_COUNT:
        photos.append(blank_photo_slot())
    state["photos"] = photos[:PHOTO_SLOT_COUNT]
    return state


def object_form_state_from_request(form, object_id: int | None = None) -> dict[str, object]:
    state = blank_object_form_state()
    available_categories = list_categories()
    default_category = available_categories[0] if available_categories else CATEGORIES[0]
    state.update(
        {
            "db_id": object_id,
            "name": str(form.get("name", "")).strip(),
            "category": str(form.get("category", default_category)).strip() or default_category,
            "district": str(form.get("district", DISTRICTS[0])).strip() or DISTRICTS[0],
            "locality": str(form.get("locality", "")).strip(),
            "status": str(form.get("status", STATUSES[0])).strip() or STATUSES[0],
            "year": str(form.get("year", "")).strip(),
            "stage": str(form.get("stage", "")).strip(),
            "description": str(form.get("description", "")).strip(),
            "responsible": str(form.get("responsible", "")).strip(),
            "customer": str(form.get("customer", "")).strip(),
            "supervisor": str(form.get("supervisor", "")).strip(),
            "contractor": str(form.get("contractor", "")).strip(),
            "progress": str(form.get("progress", "0")).strip() or "0",
            "start_date": str(form.get("start_date", "")).strip(),
            "deadline": str(form.get("deadline", "")).strip(),
            "updated_at": str(form.get("updated_at", "")).strip(),
            "budget": str(form.get("budget", "")).strip(),
            "risk": str(form.get("risk", "")).strip(),
            "tags_text": str(form.get("tags_text", "")).strip(),
            "latitude": str(form.get("latitude", "")).strip(),
            "longitude": str(form.get("longitude", "")).strip(),
        }
    )
    state["photos"] = []
    for index in range(PHOTO_SLOT_COUNT):
        slot_number = index + 1
        state["photos"].append(
            {
                "src": str(form.get(f"photo_{slot_number}_src", "")).strip(),
                "alt": str(form.get(f"photo_{slot_number}_alt", "")).strip(),
                "caption": str(form.get(f"photo_{slot_number}_caption", "")).strip(),
                "updated_at": str(form.get(f"photo_{slot_number}_updated_at", "")).strip(),
                "stage": str(form.get(f"photo_{slot_number}_stage", "")).strip(),
            }
        )
    return state


def parse_object_form(form, existing: dict[str, object] | None = None) -> dict[str, object]:
    form_values = dict(form.items())
    form_values["tags"] = str(form.get("tags_text", "")).strip()
    return parse_object_values(form_values, available_categories=list_categories(), existing=existing)


app = create_app()


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    dev_mode = is_dev_mode()
    app.run(
        host="127.0.0.1",
        port=port,
        debug=dev_mode,
        use_reloader=dev_mode,
    )


if __name__ == "__main__":
    main()
