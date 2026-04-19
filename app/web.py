from __future__ import annotations

import os
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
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
    create_object,
    delete_object,
    diff_object_payload,
    fetch_objects_for_map,
    get_admin,
    get_monitoring_snapshot,
    get_object,
    get_object_stats,
    get_public_object_detail,
    get_public_object_feedback,
    initialize_database,
    list_admins,
    list_audit_log,
    list_objects,
    list_public_objects,
    log_audit_event,
    reseed_demo_dataset,
    sync_object_map_positions,
    update_object,
    verify_admin_credentials,
)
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


def create_app() -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = os.environ.get("EAO_ADMIN_SECRET", "eao-admin-dev-secret")
    initialize_database()
    ensure_map_snapshot()

    @app.context_processor
    def inject_globals() -> dict[str, object]:
        return {
            "current_admin": current_admin(),
            "categories": CATEGORIES,
            "statuses": STATUSES,
            "districts": DISTRICTS,
            "database_path": str(DATABASE_PATH),
        }

    @app.get("/")
    def index() -> object:
        ensure_map_snapshot()
        return render_template("public/index.html")

    @app.get("/eao_snapshot.svg")
    def map_snapshot() -> object:
        ensure_map_snapshot()
        return send_file(SVG_PATH, mimetype="image/svg+xml", max_age=0)

    @app.get("/api/public/objects")
    def public_objects() -> object:
        ensure_map_snapshot()
        response = jsonify({"objects": list_public_objects()})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/public/objects/<int:object_id>")
    def public_object_detail(object_id: int) -> object:
        detail = get_public_object_detail(object_id)
        if not detail:
            return jsonify({"error": "object_not_found"}), 404
        feedback = get_public_object_feedback(object_id, request_ip_address()) or {}
        response = jsonify({**detail, "feedback": feedback})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/objects/<int:object_id>/feedback")
    def object_feedback(object_id: int) -> object:
        feedback = get_public_object_feedback(object_id, request_ip_address())
        if not feedback:
            return jsonify({"error": "object_not_found"}), 404
        return jsonify(feedback)

    @app.post("/api/objects/<int:object_id>/feedback")
    def object_feedback_vote(object_id: int) -> object:
        payload = request.get_json(silent=True) or {}
        vote = str(payload.get("vote", "")).strip().lower()
        if vote not in {"like", "dislike"}:
            return jsonify({"error": "invalid_vote"}), 400
        detail = get_object(object_id)
        feedback_result = add_object_feedback(object_id, vote, request_ip_address())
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
        if feedback_state == "already_voted":
            return jsonify({"error": "already_voted", **feedback}), 409
        return jsonify(feedback)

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
        audit_rows = list_audit_log(filters, limit=240)
        return render_template(
            "admin/monitoring.html",
            monitoring=monitoring,
            audit_rows=audit_rows,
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
        query = str(request.args.get("q", "")).strip()
        objects = list_objects(query)
        stats = get_object_stats()
        return render_template(
            "admin/objects.html",
            objects=objects,
            stats=stats,
            query=query,
        )

    @app.route("/admin/objects/new", methods=["GET", "POST"])
    @login_required
    def admin_object_create() -> object:
        admin = current_admin()
        if request.method == "POST":
            payload = parse_object_form(request.form)
            try:
                object_id = create_object(payload)
                regenerate_map_snapshot()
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
                flash("Объект добавлен, карта пересобрана.", "success")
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
            payload = parse_object_form(request.form)
            try:
                update_object(object_id, payload)
                regenerate_map_snapshot()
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
                flash("Объект обновлён, карта пересобрана.", "success")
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
        existing = get_object(object_id)
        if not existing:
            flash("Объект уже удалён.", "warning")
            return redirect(url_for("admin_objects"))
        delete_object(object_id)
        regenerate_map_snapshot()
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
        return redirect(url_for("admin_objects"))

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

    @app.post("/admin/reseed-demo")
    @login_required
    def admin_reseed_demo() -> object:
        admin = current_admin()
        reseed_demo_dataset(force=True)
        regenerate_map_snapshot()
        if admin:
            log_audit_event(
                action="demo_reseed",
                admin_id=int(admin["id"]),
                username=str(admin["username"]),
                entity_type="seed",
                entity_label="demo_dataset",
                ip_address=request_ip_address(),
                user_agent=request_user_agent(),
                details={"target_objects": 540},
            )
        flash("Тестовые данные заново загружены, карта пересобрана.", "success")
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


def blank_object_form_state() -> dict[str, object]:
    return {
        "db_id": None,
        "name": "",
        "category": CATEGORIES[0],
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
        "map_x": "",
        "map_y": "",
        "photos": [blank_photo_slot() for _ in range(PHOTO_SLOT_COUNT)],
    }


def blank_photo_slot() -> dict[str, str]:
    return {"src": "", "alt": "", "caption": "", "updated_at": "", "stage": ""}


def object_form_state(item: dict[str, object]) -> dict[str, object]:
    state = blank_object_form_state()
    state.update(
        {
            "db_id": item.get("db_id"),
            "name": item.get("name", ""),
            "category": item.get("category", CATEGORIES[0]),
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
            "map_x": "" if item.get("map_x") is None else item.get("map_x"),
            "map_y": "" if item.get("map_y") is None else item.get("map_y"),
        }
    )
    photos = list(item.get("photos", []) or [])
    while len(photos) < PHOTO_SLOT_COUNT:
        photos.append(blank_photo_slot())
    state["photos"] = photos[:PHOTO_SLOT_COUNT]
    return state


def object_form_state_from_request(form, object_id: int | None = None) -> dict[str, object]:
    state = blank_object_form_state()
    state.update(
        {
            "db_id": object_id,
            "name": str(form.get("name", "")).strip(),
            "category": str(form.get("category", CATEGORIES[0])).strip() or CATEGORIES[0],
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
            "map_x": str(form.get("map_x", "")).strip(),
            "map_y": str(form.get("map_y", "")).strip(),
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


def parse_object_form(form) -> dict[str, object]:
    name = str(form.get("name", "")).strip()
    category = str(form.get("category", "")).strip()
    district = str(form.get("district", "")).strip()
    locality = str(form.get("locality", "")).strip()
    status = str(form.get("status", "")).strip()
    year = str(form.get("year", "")).strip()
    stage = str(form.get("stage", "")).strip()

    if not name:
        raise ValueError("Название объекта обязательно.")
    if category not in CATEGORIES:
        raise ValueError("Категория выбрана некорректно.")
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

    progress_raw = str(form.get("progress", "0")).strip() or "0"
    try:
        progress = max(0, min(100, int(progress_raw)))
    except ValueError as error:
        raise ValueError("Прогресс должен быть числом от 0 до 100.") from error

    tags = [
        token.strip()
        for token in str(form.get("tags_text", "")).replace(";", ",").split(",")
        if token.strip()
    ]

    photos: list[dict[str, str]] = []
    for index in range(PHOTO_SLOT_COUNT):
        slot_number = index + 1
        photo = {
            "src": str(form.get(f"photo_{slot_number}_src", "")).strip(),
            "alt": str(form.get(f"photo_{slot_number}_alt", "")).strip(),
            "caption": str(form.get(f"photo_{slot_number}_caption", "")).strip(),
            "updated_at": str(form.get(f"photo_{slot_number}_updated_at", "")).strip(),
            "stage": str(form.get(f"photo_{slot_number}_stage", "")).strip() or stage,
        }
        if any(photo.values()):
            if not photo["alt"]:
                photo["alt"] = name
            if not photo["caption"]:
                photo["caption"] = f"{name} · {locality}"
            photos.append(photo)

    map_x_raw = str(form.get("map_x", "")).strip()
    map_y_raw = str(form.get("map_y", "")).strip()
    try:
        map_x = float(map_x_raw.replace(",", ".")) if map_x_raw else None
        map_y = float(map_y_raw.replace(",", ".")) if map_y_raw else None
    except ValueError as error:
        raise ValueError("Координаты map_x и map_y должны быть числами.") from error

    return {
        "name": name,
        "category": category,
        "district": district,
        "locality": locality,
        "status": status,
        "year": year,
        "stage": stage,
        "description": str(form.get("description", "")).strip(),
        "responsible": str(form.get("responsible", "")).strip(),
        "customer": str(form.get("customer", "")).strip(),
        "supervisor": str(form.get("supervisor", "")).strip(),
        "contractor": str(form.get("contractor", "")).strip(),
        "progress": progress,
        "start_date": str(form.get("start_date", "")).strip(),
        "deadline": str(form.get("deadline", "")).strip(),
        "updated_at": str(form.get("updated_at", "")).strip(),
        "budget": str(form.get("budget", "")).strip(),
        "risk": str(form.get("risk", "")).strip(),
        "tags": tags,
        "photos": photos,
        "map_x": map_x,
        "map_y": map_y,
    }


app = create_app()


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
