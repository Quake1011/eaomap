from __future__ import annotations

from functools import wraps
from datetime import date
from io import BytesIO
from pathlib import Path
import re
import secrets
from uuid import uuid4
from typing import Any, Callable
from urllib.parse import urlsplit

from flask import Blueprint, Response, current_app, g, jsonify, request, send_from_directory
from PIL import Image, ImageOps
from werkzeug.exceptions import NotFound
from werkzeug.utils import secure_filename

from app.access_control import AGENCY_ROLES, EDITOR_ROLES, MONITOR_ROLES, current_admin, role_allows
from app.civic_data import (
    IDEA_STATES,
    PROJECT_ACTIVITY_KINDS,
    PROJECT_ACTIVITY_STATES,
    PROJECT_UNIQUE_VISITOR_DEADLINE,
    PROJECT_UNIQUE_VISITOR_SOURCE,
    PROJECT_UNIQUE_VISITOR_TARGET,
    REPORT_KINDS,
)
from app.data_access import (
    add_control_report_response,
    create_admin_poll,
    create_project_activity,
    create_public_inspection,
    add_public_inspection_attachments,
    DATABASE_PATH,
    DISTRICTS,
    assign_control_report,
    create_public_idea,
    get_admin_engagement_summary,
    get_control_report_status,
    get_control_report_attachment,
    get_object_reviews,
    get_public_annual_results,
    get_public_data_readiness,
    get_public_inspection_attachment,
    list_admin_inspections,
    list_admin_polls,
    list_admin_project_activities,
    list_admin_ideas,
    list_admin_reports,
    list_admin_reviews,
    list_department_representatives,
    list_department_reports,
    list_inspection_volunteers,
    list_poll_project_candidates,
    list_public_polls,
    list_public_ideas,
    log_audit_event,
    moderate_object_review,
    moderate_public_idea,
    record_public_visit,
    review_project_activity,
    review_public_inspection,
    set_admin_poll_status,
    submit_control_report,
    submit_idea_vote,
    submit_object_review,
    submit_poll_vote,
    submit_public_inspection,
    update_control_report,
)


civic_api = Blueprint("civic_api", __name__)
CLIENT_COOKIE = "eao_feedback_client"
CLIENT_COOKIE_AGE = 60 * 60 * 24 * 365 * 2
VISITOR_COOKIE = "eao_visitor_id"
VISITOR_COOKIE_AGE = 60 * 60 * 24 * 365
MEDIA_DIRECTORY = Path(DATABASE_PATH).parent / "uploads" / "objects"
MAX_MEDIA_BYTES = 15 * 1024 * 1024
INSPECTION_MEDIA_DIRECTORY = Path(DATABASE_PATH).parent / "uploads" / "inspections"
MAX_INSPECTION_FILE_BYTES = 15 * 1024 * 1024
MAX_INSPECTION_BATCH_BYTES = 30 * 1024 * 1024
MAX_INSPECTION_FILES = 6
REPORT_RESPONSE_MEDIA_DIRECTORY = Path(DATABASE_PATH).parent / "uploads" / "reports"
MAX_REPORT_ATTACHMENT_FILE_BYTES = 15 * 1024 * 1024
MAX_REPORT_ATTACHMENT_BATCH_BYTES = 30 * 1024 * 1024
MAX_REPORT_ATTACHMENTS = 6
INSPECTION_IMAGE_TYPES = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
REPORT_IMAGE_TYPES = {**INSPECTION_IMAGE_TYPES, ".pdf": "PDF"}
MEDIA_TYPES = {
    ".jpg": ("image/jpeg", "image"),
    ".jpeg": ("image/jpeg", "image"),
    ".png": ("image/png", "image"),
    ".webp": ("image/webp", "image"),
    ".mp4": ("video/mp4", "video"),
    ".webm": ("video/webm", "video"),
}
REVIEW_STATES = {"pending", "approved", "rejected"}
REPORT_STATES = {"received", "reviewing", "forwarded", "resolved", "closed"}
POLL_STATES = {"draft", "open", "closed"}


@civic_api.get("/api/public/results")
def public_project_results() -> Response:
    """Return aggregated, non-identifying project indicators for the public dashboard."""
    engagement = get_admin_engagement_summary()
    readiness = get_public_data_readiness()
    activity = engagement.get("project_activities", {})
    reviews = engagement.get("reviews", {})
    reports = engagement.get("reports", {})
    polls = engagement.get("polls", {})
    ideas = engagement.get("ideas", {})
    visitors = engagement.get("visitors", {})
    response = jsonify({
        "objects": {
            "verified_with_coordinates": int(readiness.get("verified_with_coordinates", 0)),
            "verified_with_photos": int(readiness.get("verified_with_photos", 0)),
            "verified_photo_missing": int(readiness.get("verified_photo_missing", 0)),
            "target": int(readiness.get("registry_target", 500)),
            "localities_covered": int(readiness.get("verified_localities", 0)),
            "localities_target": 30,
            "categories": int(readiness.get("category_count", 0)),
            "category_target": 7,
            "demo_records": int(readiness.get("demo", 0)),
        },
        "participation": {
            "reviews": {
                "published": int(reviews.get("approved", 0)),
                "average_rating": float(reviews.get("average", 0)),
                "target": int(engagement.get("targets", {}).get("reviews", 1000)),
            },
            "control_reports": {
                "received": int(reports.get("total", 0)),
                "pending": int(reports.get("pending", 0)),
                "forwarded": int(reports.get("forwarded", 0)),
                "resolved": int(reports.get("resolved", 0)),
                "target": int(engagement.get("targets", {}).get("control_reports", 50)),
            },
            "public_inspections": {
                "confirmed": int(engagement.get("inspections", {}).get("confirmed", 0)),
                "target": int(engagement.get("targets", {}).get("public_checks", 50)),
            },
            "polls": {
                "open": int(polls.get("open", 0)),
                "votes": int(polls.get("votes", 0)),
            },
            "ideas": {
                "published": int(ideas.get("published", 0)),
                "open": int(ideas.get("open", 0)),
                "votes": int(ideas.get("votes", 0)),
            },
            "unique_visitors_opt_in": int(visitors.get("total", 0)),
            "visitor_goal": {
                "target": PROJECT_UNIQUE_VISITOR_TARGET,
                "deadline": PROJECT_UNIQUE_VISITOR_DEADLINE,
                "source_url": PROJECT_UNIQUE_VISITOR_SOURCE,
            },
        },
        "confirmed_activities": {
            "counts": activity.get("confirmed", {}),
            "targets": activity.get("targets", {}),
        },
        "annual": get_public_annual_results(),
    })
    response.headers["Cache-Control"] = "public, max-age=60"
    return response


def _client_token() -> tuple[str, bool]:
    token = str(request.cookies.get(CLIENT_COOKIE, "")).strip()
    if 24 <= len(token) <= 120 and token.isascii():
        return token, False
    return secrets.token_urlsafe(32), True


def _with_client_cookie(response: Response, token: str, created: bool) -> Response:
    if created:
        response.set_cookie(
            CLIENT_COOKIE,
            token,
            max_age=CLIENT_COOKIE_AGE,
            httponly=True,
            secure=request.is_secure or current_app.config["SESSION_COOKIE_SECURE"],
            samesite="Lax",
            path="/",
        )
    response.headers["Cache-Control"] = "no-store"
    return response


def _request_ip_address() -> str | None:
    return request.remote_addr


@civic_api.post("/api/engagement/visit")
def record_map_visit() -> Response:
    token = str(request.cookies.get(VISITOR_COOKIE, "")).strip()
    created = not (24 <= len(token) <= 120 and token.isascii())
    if created:
        token = secrets.token_urlsafe(32)
    response = jsonify({"recorded": record_public_visit(token)})
    response.headers["Cache-Control"] = "no-store"
    if created:
        response.set_cookie(
            VISITOR_COOKIE, token, max_age=VISITOR_COOKIE_AGE,
            httponly=True, secure=request.is_secure or current_app.config["SESSION_COOKIE_SECURE"], samesite="Lax", path="/",
        )
    return response


def _admin_required(view: Callable[..., Any]) -> Callable[..., Any]:
    allowed_roles = {
        "upload_object_media": EDITOR_ROLES,
        "admin_engagement_summary": MONITOR_ROLES,
        "admin_project_activities": MONITOR_ROLES,
        "admin_create_project_activity": MONITOR_ROLES,
        "admin_review_project_activity": MONITOR_ROLES,
        "admin_engagement_reviews": MONITOR_ROLES,
        "admin_moderate_review": MONITOR_ROLES,
        "admin_engagement_reports": MONITOR_ROLES,
        "admin_update_report": MONITOR_ROLES,
        "admin_assign_control_report": MONITOR_ROLES,
        "department_control_reports": AGENCY_ROLES,
        "department_submit_control_report_response": AGENCY_ROLES,
        "department_get_control_report_attachment": frozenset({"admin", "monitor", "agency"}),
        "admin_engagement_polls": MONITOR_ROLES,
        "admin_engagement_ideas": MONITOR_ROLES,
        "admin_moderate_idea": MONITOR_ROLES,
        "admin_poll_project_candidates": MONITOR_ROLES,
        "admin_create_poll": MONITOR_ROLES,
        "admin_change_poll": MONITOR_ROLES,
        "admin_inspections": frozenset({"admin", "monitor", "volunteer"}),
        "admin_create_inspection": MONITOR_ROLES,
        "admin_submit_inspection": frozenset({"volunteer"}),
        "admin_review_inspection": MONITOR_ROLES,
        "admin_upload_inspection_attachments": frozenset({"volunteer"}),
        "admin_get_inspection_attachment": frozenset({"admin", "monitor", "volunteer"}),
    }.get(view.__name__, frozenset({"admin"}))

    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        admin = current_admin()
        if not admin:
            return jsonify({"error": "unauthorized"}), 401
        if not role_allows(admin, allowed_roles):
            return jsonify({"error": "forbidden", "message": "Недостаточно прав для этого действия."}), 403
        g.civic_admin = admin
        return view(*args, **kwargs)

    return wrapped


def _admin() -> dict[str, Any]:
    return g.civic_admin


def _json_body() -> dict[str, Any]:
    payload = request.get_json(silent=True)
    return payload if isinstance(payload, dict) else {}


def _page_arg(name: str, default: int) -> int:
    try:
        return max(1, int(request.args.get(name, default)))
    except (TypeError, ValueError):
        return default


def _write_audit(action: str, entity_type: str, entity_id: int, label: str, details: dict[str, Any]) -> None:
    admin = _admin()
    log_audit_event(
        action=action,
        username=str(admin.get("username", "admin")),
        admin_id=int(admin["id"]),
        entity_type=entity_type,
        entity_id=entity_id,
        entity_label=label[:240],
        ip_address=_request_ip_address(),
        user_agent=request.user_agent.string[:300],
        details=details,
    )


def _strip_photo_metadata(content: bytes, extension: str) -> bytes:
    expected = INSPECTION_IMAGE_TYPES.get(extension)
    if not expected:
        raise ValueError("invalid_photo_type")
    try:
        with Image.open(BytesIO(content)) as source:
            if source.format != expected or source.width * source.height > 40_000_000:
                raise ValueError("invalid_photo_file")
            oriented = ImageOps.exif_transpose(source)
            clean = oriented.copy()
            clean.info.clear()
            output = BytesIO()
            if expected == "JPEG":
                if clean.mode not in {"RGB", "L"}:
                    clean = clean.convert("RGB")
                clean.save(output, format="JPEG", quality=90, optimize=True, exif=b"", icc_profile=None)
            elif expected == "PNG":
                clean.save(output, format="PNG", pnginfo=None, exif=b"")
            else:
                clean.save(output, format="WEBP", quality=88, exif=b"", xmp=b"", icc_profile=None)
            return output.getvalue()
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("invalid_photo_file") from error


@civic_api.post("/api/admin/media")
@_admin_required
def upload_object_media() -> tuple[Response, int] | Response:
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "file_required"}), 400
    extension = Path(upload.filename).suffix.lower()
    media_type = MEDIA_TYPES.get(extension)
    if media_type is None:
        return jsonify({"error": "invalid_media_type", "message": "Поддерживаются JPEG, PNG, WebP, MP4 и WebM."}), 400
    if request.content_length and request.content_length > MAX_MEDIA_BYTES + 512 * 1024:
        return jsonify({"error": "media_too_large", "message": "Файл должен быть не больше 15 МБ."}), 413
    header = upload.stream.read(32)
    upload.stream.seek(0)
    content_type, kind = media_type
    valid_header = (
        (extension in {".jpg", ".jpeg"} and header.startswith(b"\xff\xd8\xff"))
        or (extension == ".png" and header.startswith(b"\x89PNG\r\n\x1a\n"))
        or (extension == ".webp" and len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP")
        or (extension == ".mp4" and len(header) >= 8 and header[4:8] == b"ftyp")
        or (extension == ".webm" and header.startswith(b"\x1a\x45\xdf\xa3"))
    )
    if not valid_header:
        return jsonify({"error": "invalid_media_file", "message": "Файл не соответствует выбранному формату."}), 400
    content = upload.stream.read(MAX_MEDIA_BYTES + 1)
    if len(content) > MAX_MEDIA_BYTES:
        return jsonify({"error": "media_too_large", "message": "Файл должен быть не больше 15 МБ."}), 413
    if kind == "image":
        try:
            content = _strip_photo_metadata(content, extension)
        except ValueError:
            return jsonify({"error": "invalid_media_file", "message": "Не удалось безопасно обработать изображение."}), 400
    MEDIA_DIRECTORY.mkdir(parents=True, exist_ok=True)
    filename = secrets.token_hex(16) + extension
    (MEDIA_DIRECTORY / filename).write_bytes(content)
    media = {
        "src": f"/api/media/objects/{filename}",
        "type": kind,
        "poster": "",
        "size": len(content),
    }
    _write_audit("media_upload", "media", 0, filename, {"type": kind, "bytes": len(content)})
    return jsonify({"media": media}), 201


@civic_api.post("/api/admin/inspections/<int:inspection_id>/attachments")
@_admin_required
def admin_upload_inspection_attachments(inspection_id: int) -> tuple[Response, int] | Response:
    uploads = [item for item in request.files.getlist("files") if item and item.filename]
    if not uploads or len(uploads) > MAX_INSPECTION_FILES:
        return jsonify({"error": "invalid_inspection_attachments"}), 400
    if request.content_length and request.content_length > MAX_INSPECTION_BATCH_BYTES + 512 * 1024:
        return jsonify({"error": "inspection_attachments_too_large"}), 413

    ready: list[tuple[str, str, str, bytes]] = []
    total_bytes = 0
    for upload in uploads:
        incoming_name = str(upload.filename or "")
        extension = Path(incoming_name.replace("\\", "/")).suffix.lower()
        if extension == ".pdf":
            content_type = "application/pdf"
        elif extension in INSPECTION_IMAGE_TYPES:
            content_type = {
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
            }[extension]
        else:
            return jsonify({"error": "invalid_inspection_attachment_type", "message": "Поддерживаются PDF, JPEG, PNG и WebP."}), 400
        content = upload.stream.read(MAX_INSPECTION_FILE_BYTES + 1)
        if len(content) > MAX_INSPECTION_FILE_BYTES:
            return jsonify({"error": "inspection_attachments_too_large"}), 413
        total_bytes += len(content)
        if total_bytes > MAX_INSPECTION_BATCH_BYTES:
            return jsonify({"error": "inspection_attachments_too_large"}), 413
        if content_type == "application/pdf":
            if not content.startswith(b"%PDF-"):
                return jsonify({"error": "invalid_inspection_attachment", "message": "Файл не похож на PDF-документ."}), 400
        else:
            try:
                content = _strip_photo_metadata(content, extension)
            except ValueError:
                return jsonify({"error": "invalid_inspection_attachment", "message": "Не удалось безопасно обработать фотографию."}), 400
        original_name = re.sub(r"[\x00-\x1f\\/]+", "_", incoming_name).strip()[:160] or "Материал"
        storage_key = f"{uuid4().hex}{extension}"
        ready.append((storage_key, original_name, content_type, content))

    INSPECTION_MEDIA_DIRECTORY.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    metadata = []
    try:
        for storage_key, original_name, content_type, content in ready:
            (INSPECTION_MEDIA_DIRECTORY / storage_key).write_bytes(content)
            saved.append(storage_key)
            metadata.append({
                "storage_key": storage_key,
                "original_name": original_name,
                "content_type": content_type,
                "size_bytes": len(content),
            })
        created = add_public_inspection_attachments(
            inspection_id=inspection_id,
            volunteer_id=int(_admin()["id"]),
            attachments=metadata,
        )
    except ValueError as error:
        for storage_key in saved:
            (INSPECTION_MEDIA_DIRECTORY / storage_key).unlink(missing_ok=True)
        code = str(error)
        status = 404 if code == "inspection_not_found" else 409 if code in {"inspection_wrong_state", "inspection_attachments_limit", "inspection_pdf_limit"} else 413 if code == "inspection_attachments_too_large" else 400
        return jsonify({"error": code}), status
    except OSError:
        for storage_key in saved:
            (INSPECTION_MEDIA_DIRECTORY / storage_key).unlink(missing_ok=True)
        return jsonify({"error": "inspection_attachment_storage_error"}), 500

    _write_audit(
        "public_inspection_attachments_uploaded", "inspection", inspection_id,
        f"Проверка #{inspection_id}", {"attachments": len(created)},
    )
    return jsonify({"attachments": created}), 201


@civic_api.get("/api/admin/inspections/attachments/<int:attachment_id>")
@_admin_required
def admin_get_inspection_attachment(attachment_id: int) -> Response | tuple[Response, int]:
    admin = _admin()
    attachment = get_public_inspection_attachment(
        attachment_id=attachment_id,
        actor_id=int(admin["id"]),
        actor_role=str(admin.get("role", "")),
    )
    if not attachment or not re.fullmatch(r"[0-9a-f]{32}\.(pdf|jpg|jpeg|png|webp)", str(attachment["storage_key"])):
        return jsonify({"error": "attachment_not_found"}), 404
    path = INSPECTION_MEDIA_DIRECTORY / str(attachment["storage_key"])
    if not path.is_file():
        return jsonify({"error": "attachment_not_found"}), 404
    response = send_from_directory(
        INSPECTION_MEDIA_DIRECTORY,
        str(attachment["storage_key"]),
        as_attachment=True,
        download_name=str(attachment["original_name"]),
        mimetype=str(attachment["content_type"]),
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    _write_audit("public_inspection_attachment_download", "inspection", int(attachment["inspection_id"]), f"Проверка #{attachment['inspection_id']}", {"attachment_id": attachment_id})
    return response


@civic_api.get("/api/media/objects/<path:filename>")
def public_object_media(filename: str) -> Response | tuple[Response, int]:
    safe_name = Path(filename).name
    match = re.fullmatch(r"[0-9a-f]{32}\.(jpg|jpeg|png|webp|mp4|webm)", safe_name)
    if not match:
        return jsonify({"error": "media_not_found"}), 404
    extension = "." + match.group(1)
    content_type = MEDIA_TYPES[extension][0]
    try:
        response = send_from_directory(MEDIA_DIRECTORY, safe_name, mimetype=content_type, conditional=True)
    except NotFound:
        return jsonify({"error": "media_not_found"}), 404
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; media-src 'self'"
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@civic_api.get("/api/objects/<int:object_id>/reviews")
def public_object_reviews(object_id: int) -> Response:
    token, created = _client_token()
    result = get_object_reviews(object_id, client_token=token)
    if result is None:
        response = jsonify({"error": "object_not_found"})
        response.status_code = 404
    else:
        response = jsonify(result)
    return _with_client_cookie(response, token, created)


@civic_api.post("/api/objects/<int:object_id>/reviews")
def create_public_object_review(object_id: int) -> tuple[Response, int] | Response:
    token, created = _client_token()
    payload = _json_body()
    rating = payload.get("rating")
    if type(rating) is not int:
        rating = 0
    body = payload["body"].strip() if isinstance(payload.get("body"), str) else ""
    if rating < 1 or rating > 5 or len(body) < 10 or len(body) > 2000:
        response = jsonify({"error": "invalid_review", "message": "Укажите оценку и текст от 10 до 2000 символов."})
        response.status_code = 400
        return _with_client_cookie(response, token, created)
    outcome = submit_object_review(object_id, rating, body, _request_ip_address(), token)
    if outcome is None:
        response = jsonify({"error": "object_not_found"})
        response.status_code = 404
    elif outcome[0] == "object_not_verified":
        response = jsonify({
            "error": "object_not_verified",
            "message": "Оценки доступны только для объектов с подтверждённым источником.",
        })
        response.status_code = 409
    elif outcome[0] == "duplicate":
        response = jsonify({"error": "duplicate_review", "message": "Такой текст уже отправляли за последние сутки. Опишите особенности этого объекта."})
        response.status_code = 409
    elif outcome[0] == "already_submitted":
        response = jsonify({"error": "already_submitted", "message": "Вы уже отправили отзыв об этом объекте."})
        response.status_code = 409
    elif outcome[0] == "rate_limited":
        response = jsonify({"error": "rate_limited", "message": "Слишком много отправок. Попробуйте позже."})
        response.status_code = 429
    else:
        response = jsonify(outcome[1])
        response.status_code = 201
    return _with_client_cookie(response, token, created)


@civic_api.get("/api/engagement/meta")
def public_engagement_meta() -> Response:
    return jsonify({"report_kinds": REPORT_KINDS, "districts": DISTRICTS})


@civic_api.post("/api/engagement/reports")
def create_public_control_report() -> tuple[Response, int] | Response:
    token, created = _client_token()
    payload = _json_body()
    try:
        object_id_value = payload.get("object_id")
        object_id = int(object_id_value) if object_id_value not in (None, "") else None
    except (TypeError, ValueError):
        object_id = -1
    kind = str(payload.get("kind", "")).strip().lower()
    district = str(payload.get("district", "")).strip()
    location = str(payload.get("location", "")).strip()[:220]
    body = str(payload.get("body", "")).strip()
    if object_id == -1 or kind not in REPORT_KINDS or len(body) < 30 or len(body) > 2000 or (object_id is None and (len(location) < 4 or district not in DISTRICTS)):
        response = jsonify({"error": "invalid_report", "message": "Укажите место и опишите проблему минимум в 30 символах."})
        response.status_code = 400
        return _with_client_cookie(response, token, created)
    receipt_code = "EAO-" + secrets.token_hex(16).upper()
    outcome, report_id = submit_control_report(
        receipt_code=receipt_code,
        object_id=object_id,
        kind=kind,
        location=location,
        body=body,
        ip_address=_request_ip_address(),
        client_token=token,
        district=district,
    )
    if outcome == "object_not_found":
        response = jsonify({"error": "object_not_found"})
        response.status_code = 404
    elif outcome == "object_not_verified":
        response = jsonify({
            "error": "object_not_verified",
            "message": "Неподтверждённую запись нельзя связывать с обращением. Укажите место вручную.",
        })
        response.status_code = 409
    elif outcome == "invalid_district":
        response = jsonify({"error": "invalid_district", "message": "Выберите район из списка."})
        response.status_code = 400
    elif outcome == "duplicate":
        response = jsonify({"error": "duplicate_report", "message": "Такое сообщение уже отправлено."})
        response.status_code = 409
    elif outcome == "rate_limited":
        response = jsonify({"error": "rate_limited", "message": "Лимит отправок достигнут. Попробуйте позже."})
        response.status_code = 429
    else:
        response = jsonify({"id": report_id, "receipt_code": receipt_code, "status": "received"})
        response.status_code = 201
    return _with_client_cookie(response, token, created)


@civic_api.post("/api/engagement/reports/status")
def public_control_report_status() -> tuple[Response, int] | Response:
    payload = _json_body()
    code = str(payload.get("code", "")).strip()
    if len(code) < 12 or len(code) > 60:
        return jsonify({"error": "report_not_found"}), 404
    result = get_control_report_status(code)
    if result is None:
        return jsonify({"error": "report_not_found"}), 404
    return jsonify(result)


@civic_api.get("/api/engagement/polls")
def public_open_polls() -> Response:
    token, created = _client_token()
    response = jsonify({"polls": list_public_polls(token)})
    return _with_client_cookie(response, token, created)


@civic_api.post("/api/engagement/polls/<int:poll_id>/votes")
def public_poll_vote(poll_id: int) -> tuple[Response, int] | Response:
    token, created = _client_token()
    payload = _json_body()
    try:
        option_id = int(payload.get("option_id", 0))
    except (TypeError, ValueError):
        option_id = 0
    outcome, result = submit_poll_vote(poll_id, option_id, _request_ip_address(), token)
    if outcome == "not_found":
        response = jsonify({"error": "poll_not_found"})
        response.status_code = 404
    elif outcome == "closed":
        response = jsonify({"error": "poll_closed"})
        response.status_code = 409
    elif outcome == "invalid_option":
        response = jsonify({"error": "invalid_option"})
        response.status_code = 400
    elif outcome == "already_voted":
        response = jsonify({"error": "already_voted", "poll": result})
        response.status_code = 409
    elif outcome == "rate_limited":
        response = jsonify({"error": "rate_limited"})
        response.status_code = 429
    else:
        response = jsonify({"poll": result, "message": "Голос учтён."})
        response.status_code = 201
    return _with_client_cookie(response, token, created)


@civic_api.get("/api/engagement/ideas")
def public_ideas() -> Response:
    token, created = _client_token()
    result = list_public_ideas(token, page=_page_arg("page", 1), page_size=12)
    response = jsonify({**result, "districts": DISTRICTS})
    response.headers["Cache-Control"] = "private, no-store"
    return _with_client_cookie(response, token, created)


@civic_api.post("/api/engagement/ideas")
def public_create_idea() -> tuple[Response, int] | Response:
    token, created = _client_token()
    payload = _json_body()
    title = str(payload.get("title", "")).strip()
    description = str(payload.get("description", "")).strip()
    district = str(payload.get("district", "")).strip()
    locality = str(payload.get("locality", "")).strip()
    place = str(payload.get("place", "")).strip()
    if district not in DISTRICTS:
        return _with_client_cookie(jsonify({"error": "invalid_district"}), token, created), 400
    try:
        outcome, result = create_public_idea(
            title, description, district, locality, place, _request_ip_address(), token,
        )
    except ValueError:
        return _with_client_cookie(jsonify({"error": "invalid_idea"}), token, created), 400
    if outcome == "duplicate":
        response = jsonify({"error": "duplicate_idea", "message": "Предложение с таким описанием уже отправлено."})
        response.status_code = 409
    elif outcome == "rate_limited":
        response = jsonify({"error": "rate_limited", "message": "Лимит предложений достигнут. Попробуйте завтра."})
        response.status_code = 429
    else:
        response = jsonify({"idea": result, "message": "Идея отправлена на проверку. После одобрения она появится в общем списке."})
        response.status_code = 201
    response.headers["Cache-Control"] = "no-store"
    return _with_client_cookie(response, token, created)


@civic_api.post("/api/engagement/ideas/<int:idea_id>/votes")
def public_idea_vote(idea_id: int) -> tuple[Response, int] | Response:
    token, created = _client_token()
    outcome, idea = submit_idea_vote(idea_id, _request_ip_address(), token)
    if outcome == "not_found":
        response = jsonify({"error": "idea_not_found"})
        response.status_code = 404
    elif outcome == "closed":
        response = jsonify({"error": "idea_closed", "idea": idea})
        response.status_code = 409
    elif outcome == "already_voted":
        response = jsonify({"error": "already_voted", "idea": idea})
        response.status_code = 409
    elif outcome == "rate_limited":
        response = jsonify({"error": "rate_limited", "message": "Лимит голосов достигнут. Попробуйте позже."})
        response.status_code = 429
    else:
        response = jsonify({"idea": idea, "message": "Ваш голос учтён."})
        response.status_code = 201
    response.headers["Cache-Control"] = "no-store"
    return _with_client_cookie(response, token, created)


@civic_api.get("/api/admin/engagement/summary")
@_admin_required
def admin_engagement_summary() -> Response:
    return jsonify({"summary": get_admin_engagement_summary()})


@civic_api.get("/api/admin/project-activities")
@_admin_required
def admin_project_activities() -> tuple[Response, int] | Response:
    kind = request.args.get("kind", "")
    status = request.args.get("status", "")
    if kind and kind not in PROJECT_ACTIVITY_KINDS:
        return jsonify({"error": "invalid_activity_kind"}), 400
    if status and status not in PROJECT_ACTIVITY_STATES:
        return jsonify({"error": "invalid_activity_status"}), 400
    return jsonify(list_admin_project_activities(
        kind=kind,
        status=status,
        page=_page_arg("page", 1),
        page_size=_page_arg("page_size", 20),
    ))


@civic_api.post("/api/admin/project-activities")
@_admin_required
def admin_create_project_activity() -> tuple[Response, int] | Response:
    payload = _json_body()
    kind = str(payload.get("kind", "")).strip()
    title = str(payload.get("title", "")).strip()
    activity_date = str(payload.get("activity_date", "")).strip()
    evidence_url = str(payload.get("evidence_url", "")).strip()
    notes = str(payload.get("notes", "")).strip()
    try:
        quantity_value = payload.get("quantity", 1)
        if isinstance(quantity_value, bool):
            raise ValueError
        quantity = int(quantity_value)
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_activity_quantity"}), 400
    try:
        if date.fromisoformat(activity_date).isoformat() != activity_date:
            raise ValueError
    except ValueError:
        return jsonify({"error": "invalid_activity_date"}), 400
    try:
        parsed_url = urlsplit(evidence_url)
    except ValueError:
        return jsonify({"error": "invalid_evidence_url"}), 400
    if (
        kind not in PROJECT_ACTIVITY_KINDS
        or len(title) < 3 or len(title) > 180
        or not 1 <= quantity <= 10000
        or len(evidence_url) > 1000
        or parsed_url.scheme not in {"http", "https"}
        or not parsed_url.hostname
        or parsed_url.username is not None
        or parsed_url.password is not None
        or len(notes) > 1200
    ):
        return jsonify({"error": "invalid_project_activity"}), 400
    try:
        activity = create_project_activity(
            kind=kind,
            title=title,
            activity_date=activity_date,
            quantity=quantity,
            evidence_url=evidence_url,
            notes=notes,
            admin_id=int(_admin()["id"]),
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 409 if str(error) == "duplicate_project_partner" else 400
    _write_audit(
        "project_activity_create", "project_activity", int(activity["id"]), title,
        {"kind": kind, "quantity": quantity},
    )
    return jsonify({"activity": activity}), 201


@civic_api.patch("/api/admin/project-activities/<int:activity_id>")
@_admin_required
def admin_review_project_activity(activity_id: int) -> tuple[Response, int] | Response:
    payload = _json_body()
    status = str(payload.get("status", "")).strip()
    if status not in {"confirmed", "rejected"}:
        return jsonify({"error": "invalid_activity_status"}), 400
    activity = review_project_activity(activity_id, status, int(_admin()["id"]))
    if activity is None:
        return jsonify({"error": "activity_missing_or_already_reviewed"}), 409
    _write_audit(
        "project_activity_review", "project_activity", activity_id,
        str(activity["title"]), {"status": status},
    )
    return jsonify({"activity": activity})


@civic_api.get("/api/admin/engagement/reviews")
@_admin_required
def admin_engagement_reviews() -> Response:
    status = request.args.get("status", "pending")
    if status not in REVIEW_STATES:
        status = ""
    return jsonify(list_admin_reviews(
        status=status,
        query=request.args.get("q", ""),
        page=_page_arg("page", 1),
        page_size=_page_arg("page_size", 30),
    ))


@civic_api.patch("/api/admin/engagement/reviews/<int:review_id>")
@_admin_required
def admin_moderate_review(review_id: int) -> tuple[Response, int] | Response:
    payload = _json_body()
    status = str(payload.get("status", "")).strip()
    response_text = str(payload.get("response", "")).strip()
    if status not in {"approved", "rejected"} or len(response_text) > 1200:
        return jsonify({"error": "invalid_payload"}), 400
    result = moderate_object_review(review_id, status, response_text, int(_admin()["id"]))
    if result is None:
        return jsonify({"error": "review_not_found"}), 404
    _write_audit("public_review_moderated", "review", review_id, f"Отзыв #{review_id}", {"status": status})
    return jsonify({"review": result})


@civic_api.get("/api/admin/engagement/reports")
@_admin_required
def admin_engagement_reports() -> Response:
    status = request.args.get("status", "")
    if status not in REPORT_STATES:
        status = ""
    district = request.args.get("district", "")
    if district not in DISTRICTS:
        district = ""
    result = list_admin_reports(
        status=status,
        district=district,
        query=request.args.get("q", ""),
        page=_page_arg("page", 1),
        page_size=_page_arg("page_size", 30),
    )
    result["representatives"] = list_department_representatives()
    return jsonify(result)


@civic_api.get("/api/admin/engagement/ideas")
@_admin_required
def admin_engagement_ideas() -> Response:
    status = request.args.get("status", "pending")
    if status not in IDEA_STATES:
        status = ""
    return jsonify(list_admin_ideas(
        status=status,
        query=request.args.get("q", ""),
        page=_page_arg("page", 1),
        page_size=_page_arg("page_size", 30),
    ))


@civic_api.patch("/api/admin/engagement/ideas/<int:idea_id>")
@_admin_required
def admin_moderate_idea(idea_id: int) -> tuple[Response, int] | Response:
    status = str(_json_body().get("status", "")).strip()
    if status not in IDEA_STATES or status == "pending":
        return jsonify({"error": "invalid_idea_status"}), 400
    outcome, idea = moderate_public_idea(idea_id, status, int(_admin()["id"]))
    if outcome == "not_found":
        return jsonify({"error": "idea_not_found"}), 404
    if outcome == "invalid_transition":
        return jsonify({"error": "idea_status_conflict", "idea": idea}), 409
    if outcome == "unchanged":
        return jsonify({"idea": idea})
    _write_audit("beautification_idea_moderated", "beautification_idea", idea_id, str(idea["title"]), {"status": status})
    return jsonify({"idea": idea})


@civic_api.patch("/api/admin/engagement/reports/<int:report_id>")
@_admin_required
def admin_update_report(report_id: int) -> tuple[Response, int] | Response:
    payload = _json_body()
    status = str(payload.get("status", "")).strip()
    public_update = str(payload.get("public_update", "")).strip()
    internal_note = str(payload.get("internal_note", "")).strip()
    if status not in REPORT_STATES or len(public_update) > 1200 or len(internal_note) > 2000:
        return jsonify({"error": "invalid_payload"}), 400
    result = update_control_report(report_id, status, public_update, internal_note, int(_admin()["id"]))
    if result is None:
        return jsonify({"error": "report_not_found"}), 404
    _write_audit("public_report_updated", "report", report_id, f"Сообщение #{report_id}", {"status": status})
    return jsonify({"report": result})


@civic_api.post("/api/admin/engagement/reports/<int:report_id>/assignment")
@_admin_required
def admin_assign_control_report(report_id: int) -> tuple[Response, int] | Response:
    payload = _json_body()
    try:
        representative_id = int(payload.get("representative_id", 0))
    except (TypeError, ValueError):
        representative_id = 0
    if representative_id <= 0:
        return jsonify({"error": "representative_required"}), 400
    outcome, result = assign_control_report(report_id, representative_id, int(_admin()["id"]))
    if outcome == "report_not_found":
        return jsonify({"error": "report_not_found"}), 404
    if outcome == "representative_not_found":
        return jsonify({"error": "representative_not_found"}), 404
    if outcome == "report_closed":
        return jsonify({"error": "report_closed", "message": "Закрытое обращение нельзя назначить. Сначала верните его в работу."}), 409
    _write_audit(
        "public_report_assigned", "report", report_id, f"Сообщение #{report_id}",
        {"representative_id": representative_id},
    )
    return jsonify({"assignment": result})


@civic_api.get("/api/department/reports")
@_admin_required
def department_control_reports() -> Response:
    status = request.args.get("status", "")
    if status not in REPORT_STATES:
        status = ""
    district = request.args.get("district", "")
    if district not in DISTRICTS:
        district = ""
    return jsonify(list_department_reports(
        int(_admin()["id"]),
        status=status,
        district=district,
        query=request.args.get("q", ""),
        page=_page_arg("page", 1),
        page_size=_page_arg("page_size", 20),
    ))


@civic_api.post("/api/department/reports/<int:report_id>/responses")
@_admin_required
def department_submit_control_report_response(report_id: int) -> tuple[Response, int] | Response:
    response_text = str(request.form.get("response", "")).strip()
    actions_taken = str(request.form.get("actions_taken", "")).strip()
    if not 10 <= len(response_text) <= 5000 or len(actions_taken) > 2000:
        return jsonify({"error": "invalid_response", "message": "Ответ должен содержать от 10 до 5000 символов. Описание действий — до 2000 символов."}), 400

    uploads = [item for item in request.files.getlist("files") if item and item.filename]
    if len(uploads) > MAX_REPORT_ATTACHMENTS:
        return jsonify({"error": "too_many_attachments", "message": "Можно приложить не больше шести файлов."}), 400
    if request.content_length and request.content_length > MAX_REPORT_ATTACHMENT_BATCH_BYTES + 512 * 1024:
        return jsonify({"error": "attachments_too_large", "message": "Общий размер файлов не должен превышать 30 МБ."}), 413

    ready: list[dict[str, Any]] = []
    total_bytes = 0
    for upload in uploads:
        incoming_name = str(upload.filename or "").replace("\\", "/").split("/")[-1]
        extension = Path(incoming_name).suffix.lower()
        if extension not in REPORT_IMAGE_TYPES:
            return jsonify({"error": "invalid_attachment_type", "message": "Поддерживаются PDF, JPEG, PNG и WebP."}), 400
        content = upload.stream.read(MAX_REPORT_ATTACHMENT_FILE_BYTES + 1)
        if len(content) > MAX_REPORT_ATTACHMENT_FILE_BYTES:
            return jsonify({"error": "attachment_too_large", "message": "Размер одного файла не должен превышать 15 МБ."}), 413
        total_bytes += len(content)
        if total_bytes > MAX_REPORT_ATTACHMENT_BATCH_BYTES:
            return jsonify({"error": "attachments_too_large", "message": "Общий размер файлов не должен превышать 30 МБ."}), 413
        if extension == ".pdf":
            if not content.startswith(b"%PDF-"):
                return jsonify({"error": "invalid_attachment_file", "message": "Файл не соответствует формату PDF."}), 400
            content_type = "application/pdf"
        else:
            expected_signature = (
                (extension in {".jpg", ".jpeg"} and content.startswith(b"\xff\xd8\xff"))
                or (extension == ".png" and content.startswith(b"\x89PNG\r\n\x1a\n"))
                or (extension == ".webp" and len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP")
            )
            if not expected_signature:
                return jsonify({"error": "invalid_attachment_file", "message": "Файл не соответствует выбранному формату."}), 400
            try:
                content = _strip_photo_metadata(content, extension)
            except ValueError:
                return jsonify({"error": "invalid_attachment_file", "message": "Не удалось безопасно обработать изображение."}), 400
            content_type = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[extension]
        safe_name = secure_filename(incoming_name)[:160] or f"document{extension}"
        ready.append({
            "storage_key": secrets.token_hex(16) + extension,
            "original_name": safe_name,
            "content_type": content_type,
            "file_size": len(content),
            "content": content,
        })

    REPORT_RESPONSE_MEDIA_DIRECTORY.mkdir(parents=True, exist_ok=True)
    stored_paths: list[Path] = []
    try:
        for attachment in ready:
            path = REPORT_RESPONSE_MEDIA_DIRECTORY / str(attachment["storage_key"])
            path.write_bytes(attachment.pop("content"))
            stored_paths.append(path)
        outcome, result = add_control_report_response(
            report_id,
            int(_admin()["id"]),
            response_text,
            actions_taken,
            [{key: value for key, value in item.items() if key != "content"} for item in ready],
        )
    except Exception:
        for path in stored_paths:
            path.unlink(missing_ok=True)
        raise
    if outcome != "saved":
        for path in stored_paths:
            path.unlink(missing_ok=True)
        if outcome == "report_not_found":
            return jsonify({"error": "report_not_found"}), 404
        if outcome == "report_closed":
            return jsonify({"error": "report_closed", "message": "Обращение закрыто. Свяжитесь с координатором, чтобы вернуть его в работу."}), 409
        if outcome == "forbidden":
            return jsonify({"error": "forbidden"}), 403
        return jsonify({"error": outcome}), 400
    _write_audit(
        "agency_report_response", "report", report_id, f"Сообщение #{report_id}",
        {"attachment_count": len(ready)},
    )
    return jsonify({"response": result}), 201


@civic_api.get("/api/admin/control-report-attachments/<int:attachment_id>")
@_admin_required
def department_get_control_report_attachment(attachment_id: int) -> Response | tuple[Response, int]:
    admin = _admin()
    staff_roles = {"admin", "monitor"}
    attachment = get_control_report_attachment(
        attachment_id,
        int(admin["id"]),
        allow_all_assigned=str(admin.get("role")) in staff_roles,
    )
    if attachment is None:
        return jsonify({"error": "attachment_not_found"}), 404
    storage_key = str(attachment["storage_key"])
    if Path(storage_key).name != storage_key:
        return jsonify({"error": "attachment_not_found"}), 404
    try:
        response = send_from_directory(
            REPORT_RESPONSE_MEDIA_DIRECTORY,
            storage_key,
            as_attachment=True,
            download_name=str(attachment["original_name"] or "attachment"),
            mimetype=str(attachment["content_type"]),
            conditional=False,
        )
    except NotFound:
        return jsonify({"error": "attachment_not_found"}), 404
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@civic_api.get("/api/admin/engagement/polls")
@_admin_required
def admin_engagement_polls() -> Response:
    return jsonify({"polls": list_admin_polls()})


@civic_api.get("/api/admin/engagement/poll-projects")
@_admin_required
def admin_poll_project_candidates() -> Response:
    return jsonify({"projects": list_poll_project_candidates()})


@civic_api.post("/api/admin/engagement/polls")
@_admin_required
def admin_create_poll() -> tuple[Response, int] | Response:
    payload = _json_body()
    title = str(payload.get("title", "")).strip()
    description = str(payload.get("description", "")).strip()
    options = payload.get("options", [])
    status = str(payload.get("status", "draft")).strip()
    if (
        len(title) < 6 or len(title) > 180 or len(description) > 1200
        or not isinstance(options, list) or any(not isinstance(option, dict) for option in options)
    ):
        return jsonify({"error": "invalid_payload"}), 400
    if status not in POLL_STATES:
        return jsonify({"error": "invalid_poll_status"}), 400
    try:
        result = create_admin_poll(title, description, options, status, int(_admin()["id"]))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    _write_audit("poll_create", "poll", int(result["id"]), title, {"options": len(result["options"]), "status": status})
    return jsonify({"poll": result}), 201


@civic_api.patch("/api/admin/engagement/polls/<int:poll_id>")
@_admin_required
def admin_change_poll(poll_id: int) -> tuple[Response, int] | Response:
    payload = _json_body()
    status = str(payload.get("status", "")).strip()
    if status not in POLL_STATES:
        return jsonify({"error": "invalid_poll_status"}), 400
    result = set_admin_poll_status(poll_id, status)
    if result is None:
        return jsonify({"error": "poll_not_found"}), 404
    _write_audit("poll_status_change", "poll", poll_id, str(result["title"]), {"status": status})
    return jsonify({"poll": result})


@civic_api.get("/api/admin/inspections")
@_admin_required
def admin_inspections() -> Response:
    admin = _admin()
    volunteer_id = int(admin["id"]) if str(admin.get("role")) == "volunteer" else None
    inspections = list_admin_inspections(volunteer_id=volunteer_id)
    if volunteer_id is not None:
        return jsonify({"inspections": inspections, "volunteers": [], "objects": []})
    return jsonify({
        "inspections": inspections,
        "volunteers": list_inspection_volunteers(),
        "objects": list_poll_project_candidates(),
    })


@civic_api.post("/api/admin/inspections")
@_admin_required
def admin_create_inspection() -> tuple[Response, int] | Response:
    payload = _json_body()
    try:
        object_id = int(payload.get("object_id", 0))
        volunteer_id = int(payload.get("volunteer_id", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_payload"}), 400
    title = str(payload.get("title", "")).strip()
    instructions = str(payload.get("instructions", "")).strip()
    due_date = str(payload.get("due_date", "")).strip()
    try:
        inspection_id = create_public_inspection(
            object_id=object_id,
            title=title,
            instructions=instructions,
            due_date=due_date,
            volunteer_id=volunteer_id,
            coordinator_id=int(_admin()["id"]),
        )
    except ValueError as error:
        code = str(error)
        http_status = 404 if code in {"inspection_object_not_found", "inspection_volunteer_not_found"} else 409 if code == "inspection_object_not_verified" else 400
        return jsonify({"error": code}), http_status
    inspection = next(
        (item for item in list_admin_inspections() if int(item["id"]) == inspection_id),
        None,
    )
    _write_audit(
        "public_inspection_assigned", "inspection", inspection_id, title,
        {"volunteer_id": volunteer_id, "object_id": object_id, "due_date": due_date},
    )
    return jsonify({"inspection": inspection}), 201


@civic_api.patch("/api/admin/inspections/<int:inspection_id>/submit")
@_admin_required
def admin_submit_inspection(inspection_id: int) -> tuple[Response, int] | Response:
    payload = _json_body()
    try:
        submit_public_inspection(
            inspection_id=inspection_id,
            volunteer_id=int(_admin()["id"]),
            report_body=str(payload.get("report_body", "")),
            evidence_url=str(payload.get("evidence_url", "")),
        )
    except ValueError as error:
        code = str(error)
        if code == "inspection_pdf_required":
            return jsonify({"error": code, "message": "Перед отправкой приложите итоговый PDF-отчёт."}), 400
        return jsonify({"error": code}), 404 if code == "inspection_not_found" else 409 if code == "inspection_wrong_state" else 400
    inspection = next(
        (item for item in list_admin_inspections(volunteer_id=int(_admin()["id"])) if int(item["id"]) == inspection_id),
        None,
    )
    _write_audit("public_inspection_report_submitted", "inspection", inspection_id, f"Проверка #{inspection_id}", {})
    return jsonify({"inspection": inspection})


@civic_api.patch("/api/admin/inspections/<int:inspection_id>/review")
@_admin_required
def admin_review_inspection(inspection_id: int) -> tuple[Response, int] | Response:
    payload = _json_body()
    status = str(payload.get("status", "")).strip()
    note = str(payload.get("note", "")).strip()
    try:
        review_public_inspection(
            inspection_id=inspection_id,
            coordinator_id=int(_admin()["id"]),
            status=status,
            note=note,
        )
    except ValueError as error:
        code = str(error)
        return jsonify({"error": code}), 404 if code == "inspection_not_found" else 409 if code == "inspection_wrong_state" else 400
    inspection = next(
        (item for item in list_admin_inspections() if int(item["id"]) == inspection_id),
        None,
    )
    _write_audit(
        "public_inspection_reviewed", "inspection", inspection_id,
        f"Проверка #{inspection_id}", {"status": status},
    )
    return jsonify({"inspection": inspection})
