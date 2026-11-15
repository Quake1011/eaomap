from __future__ import annotations

from typing import Collection

from flask import session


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


def current_admin() -> dict[str, object] | None:
    try:
        admin_id = int(session.get("admin_id", 0))
    except (TypeError, ValueError):
        return None
    if admin_id <= 0:
        return None

    from app.data_access import get_admin

    return get_admin(admin_id)
