from __future__ import annotations

from hashlib import sha256
import secrets
from typing import Collection

from flask import request, session


ADMIN_ROLE = "admin"
EDITOR_ROLE = "editor"
MONITOR_ROLE = "monitor"
VOLUNTEER_ROLE = "volunteer"
AGENCY_ROLE = "agency"
ADMIN_ROLES = frozenset({ADMIN_ROLE})
ADMIN_ONLY = ADMIN_ROLES
EDITOR_ROLES = frozenset({ADMIN_ROLE, EDITOR_ROLE})
MONITOR_ROLES = frozenset({ADMIN_ROLE, MONITOR_ROLE})
STAFF_ROLES = frozenset({ADMIN_ROLE, EDITOR_ROLE, MONITOR_ROLE})
VOLUNTEER_ROLES = frozenset({VOLUNTEER_ROLE})
AGENCY_ROLES = frozenset({AGENCY_ROLE})
ALL_ROLES = frozenset({ADMIN_ROLE, EDITOR_ROLE, MONITOR_ROLE, VOLUNTEER_ROLE, AGENCY_ROLE})

ROLE_LABELS = {
    ADMIN_ROLE: "Администратор",
    EDITOR_ROLE: "Редактор объектов",
    MONITOR_ROLE: "Модератор обращений",
    VOLUNTEER_ROLE: "Волонтёр",
    AGENCY_ROLE: "Представитель ведомства",
}


def normalize_role(value: object) -> str:
    role = str(value or "").strip().lower()
    return role if role in ALL_ROLES else ""


def role_allows(admin: dict[str, object] | None, allowed_roles: Collection[str]) -> bool:
    return bool(admin) and normalize_role(admin.get("role")) in allowed_roles


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def _session_hash(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def end_session() -> None:
    from app.data_access import revoke_admin_session

    if session.get("sid"):
        revoke_admin_session(_session_hash(session["sid"]))
    session.clear()


def authenticate(username: str, password: str) -> dict[str, object] | None:
    from app.data_access import verify_admin_credentials

    if not username or not password or len(username) > 128 or len(password) > 256:
        return None
    sid = secrets.token_urlsafe(32)
    admin = verify_admin_credentials(username, password, _session_hash(sid))
    if admin:
        end_session()
        session["admin_id"] = int(admin["id"])
        session["sid"] = sid
        csrf_token()
    return admin


def current_admin() -> dict[str, object] | None:
    try:
        admin_id = int(session.get("admin_id", 0))
    except (TypeError, ValueError):
        return None
    if admin_id <= 0 or not session.get("sid"):
        return None

    from app.data_access import get_admin

    touch = request.path not in {"/api/admin/notifications", "/api/admin/session"}
    return get_admin(admin_id, _session_hash(session["sid"]), touch)
