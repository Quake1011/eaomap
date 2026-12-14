from __future__ import annotations

import hashlib
import re
import sqlite3
import unicodedata
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from app.settings import demo_data_enabled
from app.database import COUNTED_COORDINATE_METHODS, DISTRICTS, db_cursor, hash_feedback_client_token, hash_feedback_ip, list_poll_project_candidates, utc_now_iso


REVIEW_STATES = {"pending", "approved", "rejected"}
REPORT_STATES = {"received", "reviewing", "forwarded", "resolved", "closed"}
POLL_STATES = {"draft", "open", "closed"}
IDEA_STATES = {"pending", "open", "rejected", "closed", "implemented"}
PROJECT_ACTIVITY_STATES = {"pending", "confirmed", "rejected"}
INSPECTION_STATES = {"assigned", "submitted", "revision_requested", "confirmed", "cancelled"}
PROJECT_ACTIVITY_KINDS = {
    "publication": "Публикация о проекте",
    "volunteer_training": "Обучение волонтёров",
    "partner_support": "Партнёрская поддержка",
}
PROJECT_ACTIVITY_TARGETS = {
    "publication": 100,
    "volunteer_training": 20,
    "partner_support": 3,
}
PROJECT_UNIQUE_VISITOR_TARGET = 10_000
PROJECT_UNIQUE_VISITOR_DEADLINE = "2026-12-31"
PROJECT_UNIQUE_VISITOR_SOURCE = "https://xn--80aj2a.xn--80af5akm8c.xn--p1ai/public/application/item?id=310aa117-9812-441d-92bf-847db022c197"
REPORT_KINDS = {
    "quality": "Качество работ",
    "schedule": "Сроки работ",
    "safety": "Безопасность",
    "access": "Доступность объекта",
    "other": "Другое",
}


def initialize_civic_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS quality_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            object_id INTEGER NOT NULL,
            rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'approved', 'rejected')),
            client_hash TEXT NOT NULL,
            ip_hash TEXT NOT NULL DEFAULT '',
            admin_response TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            moderated_by INTEGER,
            moderated_at TEXT,
            FOREIGN KEY (object_id) REFERENCES objects(id) ON DELETE CASCADE,
            FOREIGN KEY (moderated_by) REFERENCES admins(id) ON DELETE SET NULL,
            UNIQUE (object_id, client_hash)
        );
        CREATE INDEX IF NOT EXISTS idx_quality_reviews_status_created
            ON quality_reviews(status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_quality_reviews_object_status
            ON quality_reviews(object_id, status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_quality_reviews_ip_created
            ON quality_reviews(ip_hash, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_quality_reviews_client_created
            ON quality_reviews(client_hash, created_at DESC);

        CREATE TABLE IF NOT EXISTS control_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            receipt_hash TEXT NOT NULL UNIQUE,
            object_id INTEGER,
            object_label TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'received'
                CHECK (status IN ('received', 'reviewing', 'forwarded', 'resolved', 'closed')),
            public_update TEXT NOT NULL DEFAULT '',
            internal_note TEXT NOT NULL DEFAULT '',
            client_hash TEXT NOT NULL,
            ip_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            public_updated_at TEXT NOT NULL DEFAULT '',
            updated_by INTEGER,
            district TEXT NOT NULL DEFAULT '',
            assigned_to INTEGER,
            assigned_by INTEGER,
            assigned_at TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (object_id) REFERENCES objects(id) ON DELETE SET NULL,
            FOREIGN KEY (updated_by) REFERENCES admins(id) ON DELETE SET NULL,
            FOREIGN KEY (assigned_to) REFERENCES admins(id) ON DELETE SET NULL,
            FOREIGN KEY (assigned_by) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_control_reports_status_created
            ON control_reports(status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_control_reports_object
            ON control_reports(object_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_control_reports_client_created
            ON control_reports(client_hash, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_control_reports_ip_created
            ON control_reports(ip_hash, created_at DESC);

        CREATE TABLE IF NOT EXISTS control_report_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            actor_id INTEGER,
            actor_label TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL,
            from_status TEXT NOT NULL DEFAULT '',
            to_status TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES control_reports(id) ON DELETE CASCADE,
            FOREIGN KEY (actor_id) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_control_report_events_report
            ON control_report_events(report_id, created_at, id);

        CREATE TABLE IF NOT EXISTS control_report_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            author_id INTEGER,
            agency_name TEXT NOT NULL DEFAULT '',
            response TEXT NOT NULL,
            actions_taken TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES control_reports(id) ON DELETE CASCADE,
            FOREIGN KEY (author_id) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_control_report_responses_report
            ON control_report_responses(report_id, created_at, id);

        CREATE TABLE IF NOT EXISTS control_report_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            response_id INTEGER NOT NULL,
            storage_key TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL DEFAULT '',
            content_type TEXT NOT NULL,
            file_size INTEGER NOT NULL CHECK (file_size BETWEEN 1 AND 15728640),
            uploaded_by INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (response_id) REFERENCES control_report_responses(id) ON DELETE CASCADE,
            FOREIGN KEY (uploaded_by) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_control_report_attachments_response
            ON control_report_attachments(response_id, id);

        CREATE TABLE IF NOT EXISTS admin_notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipient_admin_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            entity_type TEXT NOT NULL DEFAULT '',
            entity_id INTEGER,
            created_at TEXT NOT NULL,
            read_at TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (recipient_admin_id) REFERENCES admins(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_admin_notifications_recipient
            ON admin_notifications(recipient_admin_id, read_at, created_at DESC);

        CREATE TABLE IF NOT EXISTS public_polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'open', 'closed')),
            created_by INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (created_by) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_public_polls_status_created
            ON public_polls(status, created_at DESC);

        CREATE TABLE IF NOT EXISTS public_poll_options (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id INTEGER NOT NULL,
            object_id INTEGER,
            label TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (poll_id) REFERENCES public_polls(id) ON DELETE CASCADE,
            FOREIGN KEY (object_id) REFERENCES objects(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_public_poll_options_poll
            ON public_poll_options(poll_id, id);

        CREATE TABLE IF NOT EXISTS public_poll_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id INTEGER NOT NULL,
            option_id INTEGER NOT NULL,
            client_hash TEXT NOT NULL,
            ip_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (poll_id) REFERENCES public_polls(id) ON DELETE CASCADE,
            FOREIGN KEY (option_id) REFERENCES public_poll_options(id) ON DELETE CASCADE,
            UNIQUE (poll_id, client_hash)
        );
        CREATE INDEX IF NOT EXISTS idx_public_poll_votes_poll
            ON public_poll_votes(poll_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_public_poll_votes_ip_created
            ON public_poll_votes(ip_hash, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_public_poll_votes_client_created
            ON public_poll_votes(client_hash, created_at DESC);

        CREATE TABLE IF NOT EXISTS site_visitors (
            visitor_hash TEXT PRIMARY KEY,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            session_count INTEGER NOT NULL DEFAULT 1,
            first_channel TEXT NOT NULL DEFAULT 'map'
        );
        CREATE INDEX IF NOT EXISTS idx_site_visitors_last_seen
            ON site_visitors(last_seen DESC);

        CREATE TABLE IF NOT EXISTS project_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK (kind IN ('publication', 'volunteer_training', 'partner_support')),
            title TEXT NOT NULL,
            partner_key TEXT NOT NULL DEFAULT '',
            activity_date TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity BETWEEN 1 AND 10000),
            evidence_url TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'confirmed', 'rejected')),
            created_by INTEGER,
            reviewed_by INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (created_by) REFERENCES admins(id) ON DELETE SET NULL,
            FOREIGN KEY (reviewed_by) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_project_activities_status_date
            ON project_activities(status, activity_date DESC);
        CREATE INDEX IF NOT EXISTS idx_project_activities_kind_status
            ON project_activities(kind, status);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_project_activities_partner_unique
            ON project_activities(partner_key)
            WHERE kind = 'partner_support' AND status IN ('pending', 'confirmed') AND partner_key != '';
        """
    )
    if "is_demo" not in {row[1] for row in connection.execute("PRAGMA table_info(quality_reviews)")}:
        connection.execute("ALTER TABLE quality_reviews ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK(is_demo IN (0, 1))")
    report_columns = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(control_reports)").fetchall()
    }
    if "public_updated_at" not in report_columns:
        connection.execute("ALTER TABLE control_reports ADD COLUMN public_updated_at TEXT NOT NULL DEFAULT ''")
    if "district" not in report_columns:
        connection.execute("ALTER TABLE control_reports ADD COLUMN district TEXT NOT NULL DEFAULT ''")
    if "assigned_to" not in report_columns:
        connection.execute("ALTER TABLE control_reports ADD COLUMN assigned_to INTEGER REFERENCES admins(id) ON DELETE SET NULL")
    if "assigned_by" not in report_columns:
        connection.execute("ALTER TABLE control_reports ADD COLUMN assigned_by INTEGER REFERENCES admins(id) ON DELETE SET NULL")
    if "assigned_at" not in report_columns:
        connection.execute("ALTER TABLE control_reports ADD COLUMN assigned_at TEXT NOT NULL DEFAULT ''")
    connection.execute(
        """
        UPDATE control_reports
        SET district = COALESCE((SELECT district FROM objects WHERE objects.id = control_reports.object_id), '')
        WHERE district = '' AND object_id IS NOT NULL
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_control_reports_assigned_status ON control_reports(assigned_to, status, created_at DESC)"
    )
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS beautification_ideas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            district TEXT NOT NULL,
            locality TEXT NOT NULL,
            place TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'open', 'rejected', 'closed', 'implemented')),
            client_hash TEXT NOT NULL,
            ip_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            reviewed_by INTEGER,
            reviewed_at TEXT,
            FOREIGN KEY (reviewed_by) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_beautification_ideas_status_created
            ON beautification_ideas(status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_beautification_ideas_client_created
            ON beautification_ideas(client_hash, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_beautification_ideas_ip_created
            ON beautification_ideas(ip_hash, created_at DESC);

        CREATE TABLE IF NOT EXISTS beautification_idea_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            idea_id INTEGER NOT NULL,
            client_hash TEXT NOT NULL,
            ip_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (idea_id) REFERENCES beautification_ideas(id) ON DELETE CASCADE,
            UNIQUE (idea_id, client_hash)
        );
        CREATE INDEX IF NOT EXISTS idx_beautification_idea_votes_idea_created
            ON beautification_idea_votes(idea_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_beautification_idea_votes_client_created
            ON beautification_idea_votes(client_hash, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_beautification_idea_votes_ip_created
            ON beautification_idea_votes(ip_hash, created_at DESC);

        CREATE TABLE IF NOT EXISTS public_inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            object_id INTEGER,
            object_label TEXT NOT NULL,
            title TEXT NOT NULL,
            instructions TEXT NOT NULL DEFAULT '',
            due_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'assigned'
                CHECK (status IN ('assigned', 'submitted', 'revision_requested', 'confirmed', 'cancelled')),
            assigned_to INTEGER,
            created_by INTEGER,
            report_body TEXT NOT NULL DEFAULT '',
            evidence_url TEXT NOT NULL DEFAULT '',
            coordinator_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            submitted_at TEXT,
            confirmed_at TEXT,
            reviewed_by INTEGER,
            reviewed_at TEXT,
            FOREIGN KEY (object_id) REFERENCES objects(id) ON DELETE SET NULL,
            FOREIGN KEY (assigned_to) REFERENCES admins(id) ON DELETE SET NULL,
            FOREIGN KEY (created_by) REFERENCES admins(id) ON DELETE SET NULL,
            FOREIGN KEY (reviewed_by) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_public_inspections_status_due
            ON public_inspections(status, due_date);
        CREATE INDEX IF NOT EXISTS idx_public_inspections_assignee
            ON public_inspections(assigned_to, status, due_date);

        CREATE TABLE IF NOT EXISTS public_inspection_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inspection_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            from_status TEXT NOT NULL DEFAULT '',
            to_status TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            actor_id INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (inspection_id) REFERENCES public_inspections(id) ON DELETE CASCADE,
            FOREIGN KEY (actor_id) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_public_inspection_events_inspection
            ON public_inspection_events(inspection_id, created_at, id);

        CREATE TABLE IF NOT EXISTS public_inspection_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inspection_id INTEGER NOT NULL,
            storage_key TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            uploaded_by INTEGER,
            uploaded_at TEXT NOT NULL,
            FOREIGN KEY (inspection_id) REFERENCES public_inspections(id) ON DELETE CASCADE,
            FOREIGN KEY (uploaded_by) REFERENCES admins(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_public_inspection_attachments_inspection
            ON public_inspection_attachments(inspection_id, uploaded_at, id);
        """
    )


def _iso_after(hours: int = 0, days: int = 0) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours, days=days)).isoformat()


def _comparable_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return " ".join("".join(c for c in normalized if unicodedata.category(c) != "Cf").split())


def list_inspection_volunteers() -> list[dict[str, Any]]:
    with db_cursor() as connection:
        rows = connection.execute(
            "SELECT id, username FROM admins WHERE role = 'volunteer' ORDER BY username COLLATE NOCASE"
        ).fetchall()
    return [dict(row) for row in rows]


def list_admin_inspections(*, volunteer_id: int | None = None) -> list[dict[str, Any]]:
    where = " WHERE i.assigned_to = ?" if volunteer_id is not None else ""
    values: list[Any] = [volunteer_id] if volunteer_id is not None else []
    with db_cursor() as connection:
        rows = connection.execute(
            """
            SELECT i.*, o.locality AS object_locality, o.district AS object_district,
                   a.username AS volunteer_username, c.username AS coordinator_username,
                   r.username AS reviewer_username
            FROM public_inspections i
            LEFT JOIN objects o ON o.id = i.object_id
            LEFT JOIN admins a ON a.id = i.assigned_to
            LEFT JOIN admins c ON c.id = i.created_by
            LEFT JOIN admins r ON r.id = i.reviewed_by
            """ + where + """
            ORDER BY CASE i.status
                WHEN 'submitted' THEN 0 WHEN 'assigned' THEN 1
                WHEN 'revision_requested' THEN 2 WHEN 'confirmed' THEN 3 ELSE 4 END,
                i.due_date ASC, i.id DESC
            LIMIT 500
            """,
            values,
        ).fetchall()
        inspections = [dict(row) for row in rows]
        if not inspections:
            return []
        ids = [int(row["id"]) for row in inspections]
        placeholders = ",".join("?" for _ in ids)
        events = connection.execute(
            f"""
            SELECT e.inspection_id, e.action, e.from_status, e.to_status, e.note,
                   e.created_at, a.username AS actor_username
            FROM public_inspection_events e
            LEFT JOIN admins a ON a.id = e.actor_id
            WHERE e.inspection_id IN ({placeholders})
            ORDER BY e.created_at, e.id
            """,
            ids,
        ).fetchall()
        attachments = connection.execute(
            f"""
            SELECT id, inspection_id, original_name, content_type, size_bytes, uploaded_at
            FROM public_inspection_attachments
            WHERE inspection_id IN ({placeholders})
            ORDER BY uploaded_at, id
            """,
            ids,
        ).fetchall()
    by_id = {int(item["id"]): item for item in inspections}
    for item in inspections:
        item["history"] = []
    for event in events:
        by_id[int(event["inspection_id"])]["history"].append({
            key: event[key]
            for key in ("action", "from_status", "to_status", "note", "created_at", "actor_username")
        })
    for item in inspections:
        item["attachments"] = []
    for attachment in attachments:
        by_id[int(attachment["inspection_id"])]["attachments"].append({
            key: attachment[key]
            for key in ("id", "original_name", "content_type", "size_bytes", "uploaded_at")
        })
    return inspections


def create_public_inspection(
    *, object_id: int, title: str, instructions: str, due_date: str,
    volunteer_id: int, coordinator_id: int,
) -> int:
    clean_title = " ".join(str(title or "").split())
    clean_instructions = str(instructions or "").strip()
    clean_due_date = str(due_date or "").strip()
    if not clean_title or len(clean_title) > 160:
        raise ValueError("invalid_inspection_title")
    if len(clean_instructions) > 1600:
        raise ValueError("invalid_inspection_instructions")
    try:
        date.fromisoformat(clean_due_date)
    except ValueError as error:
        raise ValueError("invalid_inspection_due_date") from error

    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        item = connection.execute(
            "SELECT id, name, verification_status, coordinate_method FROM objects WHERE id = ?",
            (object_id,),
        ).fetchone()
        if not item:
            raise ValueError("inspection_object_not_found")
        if str(item["verification_status"] or "") != "verified" or str(item["coordinate_method"] or "") not in COUNTED_COORDINATE_METHODS:
            raise ValueError("inspection_object_not_verified")
        volunteer = connection.execute(
            "SELECT id FROM admins WHERE id = ? AND role = 'volunteer'", (volunteer_id,)
        ).fetchone()
        if not volunteer:
            raise ValueError("inspection_volunteer_not_found")
        cursor = connection.execute(
            """
            INSERT INTO public_inspections
                (object_id, object_label, title, instructions, due_date, status,
                 assigned_to, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'assigned', ?, ?, ?, ?)
            """,
            (object_id, str(item["name"]), clean_title, clean_instructions[:1600], clean_due_date,
             volunteer_id, coordinator_id, now, now),
        )
        inspection_id = int(cursor.lastrowid)
        connection.execute(
            """
            INSERT INTO public_inspection_events
                (inspection_id, action, from_status, to_status, note, actor_id, created_at)
            VALUES (?, 'assigned', '', 'assigned', ?, ?, ?)
            """,
            (inspection_id, f"Назначена волонтёру #{volunteer_id}", coordinator_id, now),
        )
        _add_admin_notifications(
            connection, {volunteer_id}, kind="inspection_assigned",
            title="Назначена общественная проверка",
            body=f"Вам назначена проверка объекта «{str(item['name'])[:140]}».",
            entity_type="inspection", entity_id=inspection_id,
        )
    return inspection_id


def submit_public_inspection(
    *, inspection_id: int, volunteer_id: int, report_body: str, evidence_url: str = "",
) -> None:
    clean_report = str(report_body or "").strip()
    clean_url = str(evidence_url or "").strip()
    if not 30 <= len(clean_report) <= 5000:
        raise ValueError("invalid_inspection_report")
    if clean_url:
        parsed = urlsplit(clean_url)
        if parsed.scheme != "https" or not parsed.netloc or len(clean_url) > 500:
            raise ValueError("invalid_inspection_evidence_url")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        row = connection.execute(
            "SELECT status, created_by FROM public_inspections WHERE id = ? AND assigned_to = ?",
            (inspection_id, volunteer_id),
        ).fetchone()
        if not row:
            raise ValueError("inspection_not_found")
        previous = str(row["status"])
        if previous not in {"assigned", "revision_requested"}:
            raise ValueError("inspection_wrong_state")
        report_pdf_count = int(connection.execute(
            "SELECT COUNT(*) FROM public_inspection_attachments WHERE inspection_id = ? AND content_type = 'application/pdf'",
            (inspection_id,),
        ).fetchone()[0])
        if report_pdf_count < 1:
            raise ValueError("inspection_pdf_required")
        connection.execute(
            """
            UPDATE public_inspections
            SET status = 'submitted', report_body = ?, evidence_url = ?, updated_at = ?, submitted_at = ?
            WHERE id = ?
            """,
            (clean_report[:5000], clean_url, now, now, inspection_id),
        )
        connection.execute(
            """
            INSERT INTO public_inspection_events
                (inspection_id, action, from_status, to_status, note, actor_id, created_at)
            VALUES (?, 'report_submitted', ?, 'submitted', 'Волонтёр передал отчёт', ?, ?)
            """,
            (inspection_id, previous, volunteer_id, now),
        )
        recipients = _admin_ids_for_roles(connection, ("admin", "monitor"))
        if row["created_by"] is not None:
            recipients.add(int(row["created_by"]))
        _add_admin_notifications(
            connection, recipients, kind="inspection_report_submitted",
            title="Получен отчёт о проверке",
            body=f"Волонтёр передал результаты проверки #{inspection_id} на рассмотрение.",
            entity_type="inspection", entity_id=inspection_id,
        )


def add_public_inspection_attachments(
    *, inspection_id: int, volunteer_id: int, attachments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not attachments or len(attachments) > 6:
        raise ValueError("invalid_inspection_attachments")
    allowed_types = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
    total_bytes = 0
    for item in attachments:
        content_type = str(item.get("content_type", ""))
        size_bytes = int(item.get("size_bytes", 0))
        storage_key = str(item.get("storage_key", ""))
        original_name = str(item.get("original_name", "")).strip()
        if content_type not in allowed_types or not 0 < size_bytes <= 15 * 1024 * 1024:
            raise ValueError("invalid_inspection_attachment")
        if not re.fullmatch(r"[0-9a-f]{32}\.(pdf|jpg|jpeg|png|webp)", storage_key):
            raise ValueError("invalid_inspection_attachment")
        if not original_name or len(original_name) > 160:
            raise ValueError("invalid_inspection_attachment")
        total_bytes += size_bytes
    if total_bytes > 30 * 1024 * 1024:
        raise ValueError("inspection_attachments_too_large")

    now = utc_now_iso()
    created: list[dict[str, Any]] = []
    with db_cursor(commit=True) as connection:
        row = connection.execute(
            "SELECT status FROM public_inspections WHERE id = ? AND assigned_to = ?",
            (inspection_id, volunteer_id),
        ).fetchone()
        if not row:
            raise ValueError("inspection_not_found")
        if str(row["status"]) not in {"assigned", "revision_requested"}:
            raise ValueError("inspection_wrong_state")
        existing = connection.execute(
            "SELECT COUNT(*) AS total, SUM(CASE WHEN content_type = 'application/pdf' THEN 1 ELSE 0 END) AS pdfs FROM public_inspection_attachments WHERE inspection_id = ?",
            (inspection_id,),
        ).fetchone()
        if int(existing["total"] or 0) + len(attachments) > 6:
            raise ValueError("inspection_attachments_limit")
        if int(existing["pdfs"] or 0) + sum(str(item["content_type"]) == "application/pdf" for item in attachments) > 1:
            raise ValueError("inspection_pdf_limit")
        for item in attachments:
            cursor = connection.execute(
                """
                INSERT INTO public_inspection_attachments
                    (inspection_id, storage_key, original_name, content_type, size_bytes, uploaded_by, uploaded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (inspection_id, str(item["storage_key"]), str(item["original_name"]),
                 str(item["content_type"]), int(item["size_bytes"]), volunteer_id, now),
            )
            created.append({"id": int(cursor.lastrowid), "original_name": str(item["original_name"])})
        connection.execute(
            """
            INSERT INTO public_inspection_events
                (inspection_id, action, from_status, to_status, note, actor_id, created_at)
            VALUES (?, 'evidence_uploaded', ?, ?, ?, ?, ?)
            """,
            (inspection_id, str(row["status"]), str(row["status"]), f"Добавлено материалов: {len(attachments)}", volunteer_id, now),
        )
    return created


def get_public_inspection_attachment(
    *, attachment_id: int, actor_id: int, actor_role: str,
) -> dict[str, Any] | None:
    where_scope = "" if actor_role in {"admin", "monitor"} else " AND i.assigned_to = ?"
    values: list[Any] = [attachment_id]
    if where_scope:
        values.append(actor_id)
    with db_cursor() as connection:
        row = connection.execute(
            """
            SELECT a.id, a.inspection_id, a.storage_key, a.original_name, a.content_type,
                   a.size_bytes, a.uploaded_at
            FROM public_inspection_attachments a
            JOIN public_inspections i ON i.id = a.inspection_id
            WHERE a.id = ?
            """ + where_scope,
            values,
        ).fetchone()
    return dict(row) if row else None


def review_public_inspection(
    *, inspection_id: int, coordinator_id: int, status: str, note: str = "",
) -> None:
    if status not in {"confirmed", "revision_requested", "cancelled"}:
        raise ValueError("invalid_inspection_review_status")
    clean_note = str(note or "").strip()
    if len(clean_note) > 1200:
        raise ValueError("invalid_inspection_review_note")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        row = connection.execute(
            "SELECT status, assigned_to FROM public_inspections WHERE id = ?", (inspection_id,)
        ).fetchone()
        if not row:
            raise ValueError("inspection_not_found")
        previous = str(row["status"])
        if previous != "submitted":
            raise ValueError("inspection_wrong_state")
        connection.execute(
            """
            UPDATE public_inspections
            SET status = ?, coordinator_note = ?, updated_at = ?, reviewed_by = ?, reviewed_at = ?,
                confirmed_at = CASE WHEN ? = 'confirmed' THEN ? ELSE NULL END
            WHERE id = ?
            """,
            (status, clean_note[:1200], now, coordinator_id, now, status, now, inspection_id),
        )
        event_note = clean_note or {
            "confirmed": "Координатор подтвердил результаты проверки",
            "revision_requested": "Координатор запросил уточнения",
            "cancelled": "Координатор отменил проверку",
        }[status]
        connection.execute(
            """
            INSERT INTO public_inspection_events
                (inspection_id, action, from_status, to_status, note, actor_id, created_at)
            VALUES (?, 'coordinator_review', ?, ?, ?, ?, ?)
            """,
            (inspection_id, previous, status, event_note[:1200], coordinator_id, now),
        )
        if row["assigned_to"] is not None:
            review_titles = {
                "confirmed": "Результаты проверки подтверждены",
                "revision_requested": "Нужны уточнения по проверке",
                "cancelled": "Проверка отменена",
            }
            review_messages = {
                "confirmed": f"Координатор подтвердил результаты проверки #{inspection_id}.",
                "revision_requested": f"Координатор запросил уточнения по проверке #{inspection_id}.",
                "cancelled": f"Координатор отменил проверку #{inspection_id}.",
            }
            _add_admin_notifications(
                connection, {int(row["assigned_to"])}, kind=f"inspection_{status}",
                title=review_titles[status], body=review_messages[status],
                entity_type="inspection", entity_id=inspection_id,
            )


def _client_hash(client_token: str | None) -> str:
    return hash_feedback_client_token(client_token) or ""


def record_public_visit(client_token: str | None) -> bool:
    visitor_hash = _client_hash(client_token)
    if not visitor_hash:
        return False
    now = datetime.now(UTC)
    now_iso = now.isoformat()
    recent_boundary = (now - timedelta(minutes=30)).isoformat()
    with db_cursor(commit=True) as connection:
        row = connection.execute(
            "SELECT last_seen FROM site_visitors WHERE visitor_hash = ?", (visitor_hash,)
        ).fetchone()
        if not row:
            connection.execute(
                "INSERT INTO site_visitors (visitor_hash, first_seen, last_seen, session_count) VALUES (?, ?, ?, 1)",
                (visitor_hash, now_iso, now_iso),
            )
        elif str(row["last_seen"]) < recent_boundary:
            connection.execute(
                "UPDATE site_visitors SET last_seen = ?, session_count = session_count + 1 WHERE visitor_hash = ?",
                (now_iso, visitor_hash),
            )
        else:
            connection.execute(
                "UPDATE site_visitors SET last_seen = ? WHERE visitor_hash = ?",
                (now_iso, visitor_hash),
            )
    return True


def _ip_hash(ip_address: str | None) -> str:
    return hash_feedback_ip(ip_address) or ""


def _receipt_hash(code: str) -> str:
    normalized = "".join(str(code or "").upper().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _page_values(page: int, page_size: int) -> tuple[int, int]:
    safe_page = max(1, min(int(page or 1), 100_000))
    safe_size = max(1, min(int(page_size or 30), 100))
    return safe_page, safe_size


def _review_scope(project: sqlite3.Row) -> str:
    if project["verification_status"] == "demo" or project["coordinate_method"] == "demo":
        return "demo" if demo_data_enabled() else "hidden"
    return str(project["verification_status"])


def get_object_reviews(
    object_id: int,
    *,
    client_token: str | None = None,
) -> dict[str, Any] | None:
    client_hash = _client_hash(client_token)
    with db_cursor() as connection:
        project = connection.execute(
            "SELECT verification_status, coordinate_method FROM objects WHERE id = ?", (object_id,)
        ).fetchone()
        if not project:
            return None
        scope = _review_scope(project)
        if scope == "hidden":
            return None
        is_demo = int(scope == "demo")
        if is_demo and client_hash:
            client_hash = "demo:" + client_hash
        if scope not in {"verified", "demo"}:
            return {
                "count": 0,
                "average": 0.0,
                "has_submitted": False,
                "own_status": "",
                "reviews": [],
            }
        aggregate = connection.execute(
            """
            SELECT COUNT(*) AS count, ROUND(AVG(rating), 1) AS average
            FROM quality_reviews WHERE object_id = ? AND is_demo = ? AND status = 'approved'
            """,
            (object_id, is_demo),
        ).fetchone()
        rows = connection.execute(
            """
            SELECT id, rating, body, created_at
            FROM quality_reviews
            WHERE object_id = ? AND is_demo = ? AND status = 'approved'
            ORDER BY created_at DESC, id DESC LIMIT 5
            """,
            (object_id, is_demo),
        ).fetchall()
        own_review = connection.execute(
            """SELECT id, status, rating, body, created_at FROM quality_reviews
               WHERE object_id = ? AND client_hash = ? AND is_demo = ?""",
            (object_id, client_hash, is_demo),
        ).fetchone() if client_hash else None
    own_id = own_review["id"] if own_review else None
    return {
        "count": int(aggregate["count"] or 0),
        "average": float(aggregate["average"] or 0),
        "has_submitted": own_review is not None and str(own_review["status"]) != "rejected",
        "own_status": str(own_review["status"]) if own_review else "",
        "own_review": {key: own_review[key] for key in ("rating", "body", "created_at")}
        if own_review else None,
        "reviews": [
            {"rating": int(row["rating"]), "body": str(row["body"]), "created_at": str(row["created_at"]),
             "is_own": row["id"] == own_id}
            for row in rows
        ],
    }


def submit_object_review(
    object_id: int,
    rating: int,
    body: str,
    ip_address: str | None,
    client_token: str | None,
) -> tuple[str, dict[str, Any]] | None:
    client_hash = _client_hash(client_token)
    ip_hash = _ip_hash(ip_address)
    now = utc_now_iso()
    if not client_hash:
        raise ValueError("feedback_client_required")
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        project = connection.execute(
            "SELECT verification_status, coordinate_method FROM objects WHERE id = ?", (object_id,)
        ).fetchone()
        if not project:
            return None
        scope = _review_scope(project)
        if scope == "hidden":
            return None
        is_demo = int(scope == "demo")
        if is_demo and client_hash:
            client_hash = "demo:" + client_hash
        if scope not in {"verified", "demo"}:
            return "object_not_verified", {
                "status": "unavailable",
                "message": "Оценки доступны только для объектов с подтверждённым источником.",
            }
        existing = connection.execute(
            "SELECT id, status FROM quality_reviews WHERE object_id = ? AND client_hash = ?",
            (object_id, client_hash),
        ).fetchone()
        if existing and str(existing["status"]) != "rejected":
            return "already_submitted", {"status": "already_submitted"}
        recent_client = int(connection.execute(
            "SELECT COUNT(*) FROM quality_reviews WHERE client_hash = ? AND created_at >= ?",
            (client_hash, _iso_after(hours=1)),
        ).fetchone()[0])
        recent_ip = int(connection.execute(
            "SELECT COUNT(*) FROM quality_reviews WHERE ip_hash = ? AND ip_hash != '' AND created_at >= ?",
            (ip_hash, _iso_after(days=1)),
        ).fetchone()[0]) if ip_hash else 0
        if recent_client >= 5 or recent_ip >= 12:
            return "rate_limited", {"status": "rate_limited"}
        previous = connection.execute(
            """SELECT body FROM quality_reviews WHERE created_at >= ? AND is_demo = ?
               AND (client_hash = ? OR (object_id = ? AND ip_hash = ? AND ip_hash != ''))""",
            (_iso_after(days=1), is_demo, client_hash, object_id, ip_hash),
        )
        if any(_comparable_text(row["body"]) == _comparable_text(body) for row in previous):
            return "duplicate", {"status": "duplicate"}
        if existing:
            connection.execute(
                """
                UPDATE quality_reviews
                SET rating = ?, body = ?, status = 'pending', admin_response = '', ip_hash = ?,
                    created_at = ?, updated_at = ?, moderated_by = NULL, moderated_at = NULL
                WHERE id = ?
                """,
                (rating, body, ip_hash, now, now, int(existing["id"])),
            )
            return "created", {"status": "pending", "message": "Отзыв отправлен на повторную проверку."}
        connection.execute(
            """
            INSERT INTO quality_reviews
                (object_id, rating, body, status, client_hash, ip_hash, created_at, updated_at, is_demo)
            VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (object_id, rating, body, client_hash, ip_hash, now, now, is_demo),
        )
    return "created", {"status": "pending", "message": "Отзыв отправлен на проверку."}


def list_admin_reviews(
    *, status: str = "pending", query: str = "", page: int = 1, page_size: int = 30,
) -> dict[str, Any]:
    safe_page, safe_size = _page_values(page, page_size)
    filters: list[str] = []
    values: list[Any] = []
    if status in REVIEW_STATES:
        filters.append("r.status = ?")
        values.append(status)
    if query.strip():
        term = f"%{query.strip()[:100]}%"
        filters.append("(r.body LIKE ? OR o.name LIKE ? OR o.locality LIKE ?)")
        values.extend([term, term, term])
    where = " WHERE " + " AND ".join(filters) if filters else ""
    with db_cursor() as connection:
        total = int(connection.execute(
            "SELECT COUNT(*) FROM quality_reviews r JOIN objects o ON o.id = r.object_id" + where,
            values,
        ).fetchone()[0])
        rows = connection.execute(
            """
            SELECT r.id, r.object_id, r.rating, r.body, r.status, r.created_at, r.is_demo, o.coordinate_method,
                   r.admin_response, o.name AS object_name, o.locality, o.district,
                   o.verification_status, o.verification_status AS object_verification_status
            FROM quality_reviews r JOIN objects o ON o.id = r.object_id
            """ + where + " ORDER BY r.created_at DESC, r.id DESC LIMIT ? OFFSET ?",
            [*values, safe_size, (safe_page - 1) * safe_size],
        ).fetchall()
    return {
        "rows": [
            {**dict(row), "can_publish": _review_scope(row) == ("demo" if row["is_demo"] else "verified")}
            for row in rows
        ],
        "pagination": {
            "page": safe_page, "page_size": safe_size, "total_items": total,
            "total_pages": max(1, (total + safe_size - 1) // safe_size),
        },
    }


def moderate_object_review(
    review_id: int, status: str, response: str, admin_id: int,
) -> dict[str, Any] | None:
    if status not in {"approved", "rejected"}:
        raise ValueError("invalid_review_status")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT o.verification_status, o.coordinate_method, r.is_demo
               FROM quality_reviews r JOIN objects o ON r.object_id = o.id WHERE r.id = ?""",
            (review_id,),
        ).fetchone()
        if not row or (status == "approved" and _review_scope(row) != ("demo" if row["is_demo"] else "verified")):
            return None
        cursor = connection.execute(
            """
            UPDATE quality_reviews
            SET status = ?, admin_response = ?, updated_at = ?, moderated_at = ?, moderated_by = ?
            WHERE id = ?
            """,
            (status, response[:1200], now, now, admin_id, review_id),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            "SELECT id, object_id, rating, status FROM quality_reviews WHERE id = ?", (review_id,)
        ).fetchone()
    return dict(row) if row else None


def _add_report_event(
    connection: sqlite3.Connection,
    *,
    report_id: int,
    event_type: str,
    actor_id: int | None = None,
    actor_label: str = "",
    from_status: str = "",
    to_status: str = "",
    summary: str = "",
) -> None:
    if actor_id is not None and not actor_label:
        actor = connection.execute("SELECT username FROM admins WHERE id = ?", (actor_id,)).fetchone()
        actor_label = str(actor["username"]) if actor else "Сотрудник"
    connection.execute(
        """
        INSERT INTO control_report_events
            (report_id, actor_id, actor_label, event_type, from_status, to_status, summary, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (report_id, actor_id, actor_label[:120], event_type, from_status, to_status, summary[:500], utc_now_iso()),
    )


def _add_admin_notifications(
    connection: sqlite3.Connection,
    recipient_ids: list[int] | set[int],
    *,
    kind: str,
    title: str,
    body: str,
    entity_type: str,
    entity_id: int,
) -> None:
    now = utc_now_iso()
    for recipient_id in sorted({int(value) for value in recipient_ids if int(value) > 0}):
        connection.execute(
            """
            INSERT INTO admin_notifications
                (recipient_admin_id, kind, title, body, entity_type, entity_id, created_at)
            SELECT id, ?, ?, ?, ?, ?, ? FROM admins WHERE id = ?
            """,
            (kind, title[:180], body[:400], entity_type[:60], entity_id, now, recipient_id),
        )


def _admin_ids_for_roles(connection: sqlite3.Connection, roles: tuple[str, ...]) -> set[int]:
    if not roles:
        return set()
    placeholders = ",".join("?" for _ in roles)
    rows = connection.execute(
        f"SELECT id FROM admins WHERE role IN ({placeholders})", roles
    ).fetchall()
    return {int(row["id"]) for row in rows}


def _control_report_responses(connection: sqlite3.Connection, report_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT cr.id, cr.report_id, cr.author_id, cr.agency_name, cr.response,
               cr.actions_taken, cr.created_at, a.username AS author_username
        FROM control_report_responses cr
        LEFT JOIN admins a ON a.id = cr.author_id
        WHERE cr.report_id = ?
        ORDER BY cr.created_at, cr.id
        """,
        (report_id,),
    ).fetchall()
    responses: list[dict[str, Any]] = []
    for row in rows:
        response = dict(row)
        response["attachments"] = [
            dict(attachment)
            for attachment in connection.execute(
                """
                SELECT id, original_name, content_type, file_size, created_at
                FROM control_report_attachments WHERE response_id = ? ORDER BY id
                """,
                (int(row["id"]),),
            ).fetchall()
        ]
        responses.append(response)
    return responses


def _control_report_events(connection: sqlite3.Connection, report_id: int) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in connection.execute(
            """
            SELECT id, actor_label, event_type, from_status, to_status, summary, created_at
            FROM control_report_events WHERE report_id = ? ORDER BY created_at, id
            """,
            (report_id,),
        ).fetchall()
    ]


def submit_control_report(
    *, receipt_code: str, object_id: int | None, kind: str, location: str,
    body: str, ip_address: str | None, client_token: str | None, district: str = "",
) -> tuple[str, int | None]:
    if kind not in REPORT_KINDS:
        raise ValueError("invalid_report_kind")
    client_hash = _client_hash(client_token)
    ip_hash = _ip_hash(ip_address)
    if not client_hash:
        raise ValueError("feedback_client_required")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        object_label = ""
        report_district = str(district or "").strip()
        if object_id is not None:
            row = connection.execute(
                "SELECT name, verification_status, district FROM objects WHERE id = ?", (object_id,)
            ).fetchone()
            if not row:
                return "object_not_found", None
            if str(row["verification_status"] or "") != "verified":
                return "object_not_verified", None
            object_label = str(row["name"])
            report_district = str(row["district"] or "").strip()
        elif report_district not in DISTRICTS:
            return "invalid_district", None
        recent_client = int(connection.execute(
            "SELECT COUNT(*) FROM control_reports WHERE client_hash = ? AND created_at >= ?",
            (client_hash, _iso_after(hours=1)),
        ).fetchone()[0])
        recent_ip = int(connection.execute(
            "SELECT COUNT(*) FROM control_reports WHERE ip_hash = ? AND ip_hash != '' AND created_at >= ?",
            (ip_hash, _iso_after(days=1)),
        ).fetchone()[0]) if ip_hash else 0
        if recent_client >= 3 or recent_ip >= 8:
            return "rate_limited", None
        previous = connection.execute(
            """
            SELECT body FROM control_reports
            WHERE (client_hash = ? OR (ip_hash = ? AND ip_hash != '')) AND kind = ? AND created_at >= ?
            """,
            (client_hash, ip_hash, kind, _iso_after(days=1)),
        )
        if any(_comparable_text(row["body"]) == _comparable_text(body) for row in previous):
            return "duplicate", None
        cursor = connection.execute(
            """
            INSERT INTO control_reports
                (receipt_hash, object_id, object_label, kind, location, district, body, status,
                 client_hash, ip_hash, created_at, updated_at, public_updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'received', ?, ?, ?, ?, ?)
            """,
            (_receipt_hash(receipt_code), object_id, object_label, kind, location[:220], report_district, body,
             client_hash, ip_hash, now, now, now),
        )
        report_id = int(cursor.lastrowid)
        _add_report_event(
            connection, report_id=report_id, event_type="created", actor_label="Житель",
            to_status="received", summary="Сообщение зарегистрировано",
        )
        _add_admin_notifications(
            connection, _admin_ids_for_roles(connection, ("admin", "monitor")),
            kind="report_received", title="Новое сообщение жителя",
            body=f"Получено сообщение #{report_id} для первичной проверки.",
            entity_type="control_report", entity_id=report_id,
        )
    return "created", report_id


def get_control_report_status(receipt_code: str) -> dict[str, Any] | None:
    code_hash = _receipt_hash(receipt_code)
    if not code_hash:
        return None
    with db_cursor() as connection:
        row = connection.execute(
            """
            SELECT id, object_label, kind, location, district, status, public_update, created_at,
                   COALESCE(NULLIF(public_updated_at, ''), created_at) AS public_updated_at
            FROM control_reports WHERE receipt_hash = ?
            """,
            (code_hash,),
        ).fetchone()
    return dict(row) if row else None


def list_admin_reports(
    *, status: str = "", district: str = "", query: str = "", page: int = 1, page_size: int = 30,
) -> dict[str, Any]:
    safe_page, safe_size = _page_values(page, page_size)
    filters: list[str] = []
    values: list[Any] = []
    if status in REPORT_STATES:
        filters.append("r.status = ?")
        values.append(status)
    if district in DISTRICTS:
        filters.append("COALESCE(NULLIF(r.district, ''), o.district, '') = ?")
        values.append(district)
    if query.strip():
        term = f"%{query.strip()[:100]}%"
        filters.append("(r.body LIKE ? OR r.object_label LIKE ? OR r.location LIKE ? OR r.district LIKE ?)")
        values.extend([term, term, term, term])
    where = " WHERE " + " AND ".join(filters) if filters else ""
    with db_cursor() as connection:
        total = int(connection.execute(
            "SELECT COUNT(*) FROM control_reports r LEFT JOIN objects o ON o.id = r.object_id" + where,
            values,
        ).fetchone()[0])
        rows = connection.execute(
            """
            SELECT r.id, r.object_id, r.object_label, r.kind, r.location, r.body, r.status,
                   r.public_update, r.internal_note, r.created_at, r.updated_at,
                   COALESCE(NULLIF(r.district, ''), o.district, '') AS district,
                   r.assigned_to, r.assigned_by, r.assigned_at,
                   assigned.username AS assigned_username, assigned.agency_name AS assigned_agency_name,
                   assigning.username AS assigned_by_username,
                   o.verification_status AS object_verification_status
            FROM control_reports r
            LEFT JOIN objects o ON o.id = r.object_id
            LEFT JOIN admins assigned ON assigned.id = r.assigned_to
            LEFT JOIN admins assigning ON assigning.id = r.assigned_by
            """ + where + " ORDER BY r.created_at DESC, r.id DESC LIMIT ? OFFSET ?",
            [*values, safe_size, (safe_page - 1) * safe_size],
        ).fetchall()
        result_rows = []
        for row in rows:
            item = dict(row)
            item["events"] = _control_report_events(connection, int(row["id"]))
            item["responses"] = _control_report_responses(connection, int(row["id"]))
            result_rows.append(item)
    return {
        "rows": result_rows,
        "pagination": {
            "page": safe_page, "page_size": safe_size, "total_items": total,
            "total_pages": max(1, (total + safe_size - 1) // safe_size),
        },
    }


def update_control_report(
    report_id: int, status: str, public_update: str, internal_note: str, admin_id: int,
) -> dict[str, Any] | None:
    if status not in REPORT_STATES:
        raise ValueError("invalid_report_status")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        previous = connection.execute(
            "SELECT status, assigned_to FROM control_reports WHERE id = ?", (report_id,)
        ).fetchone()
        if not previous:
            return None
        previous_status = str(previous["status"])
        assigned_to = int(previous["assigned_to"]) if previous["assigned_to"] is not None else None
        cursor = connection.execute(
            """
            UPDATE control_reports
            SET status = ?, public_update = ?, internal_note = ?, updated_at = ?,
                public_updated_at = CASE
                    WHEN status != ? OR public_update != ? THEN ?
                    WHEN public_updated_at = '' THEN created_at
                    ELSE public_updated_at
                END,
                updated_by = ?
            WHERE id = ?
            """,
            (status, public_update[:1200], internal_note[:2000], now,
             status, public_update[:1200], now, admin_id, report_id),
        )
        if cursor.rowcount == 0:
            return None
        if previous_status != status:
            _add_report_event(
                connection, report_id=report_id, event_type="status_changed", actor_id=admin_id,
                from_status=previous_status, to_status=status,
                summary="Координатор обновил статус обращения",
            )
            if assigned_to is not None:
                _add_admin_notifications(
                    connection, {assigned_to}, kind="report_status_changed",
                    title="Обновлён статус обращения",
                    body=f"Статус сообщения #{report_id} изменён координатором.",
                    entity_type="control_report", entity_id=report_id,
                )
        row = connection.execute(
            "SELECT id, object_id, object_label, status, updated_at FROM control_reports WHERE id = ?",
            (report_id,),
        ).fetchone()
    return dict(row) if row else None


def list_department_representatives() -> list[dict[str, Any]]:
    with db_cursor() as connection:
        rows = connection.execute(
            "SELECT id, username, agency_name FROM admins WHERE role = 'agency' ORDER BY agency_name COLLATE NOCASE, username COLLATE NOCASE"
        ).fetchall()
    return [dict(row) for row in rows]


def assign_control_report(report_id: int, representative_id: int, coordinator_id: int) -> tuple[str, dict[str, Any] | None]:
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        representative = connection.execute(
            "SELECT id, username, agency_name FROM admins WHERE id = ? AND role = 'agency'",
            (representative_id,),
        ).fetchone()
        if not representative:
            return "representative_not_found", None
        report = connection.execute(
            "SELECT id, status, assigned_to FROM control_reports WHERE id = ?", (report_id,)
        ).fetchone()
        if not report:
            return "report_not_found", None
        previous_status = str(report["status"])
        if previous_status in {"resolved", "closed"}:
            return "report_closed", None
        previous_assignee = int(report["assigned_to"]) if report["assigned_to"] is not None else None
        connection.execute(
            """
            UPDATE control_reports
            SET assigned_to = ?, assigned_by = ?, assigned_at = ?, status = 'forwarded',
                updated_at = ?, updated_by = ?,
                public_updated_at = CASE WHEN status != 'forwarded' THEN ? ELSE public_updated_at END
            WHERE id = ?
            """,
            (representative_id, coordinator_id, now, now, coordinator_id, now, report_id),
        )
        event_type = "reassigned" if previous_assignee is not None and previous_assignee != representative_id else "assigned"
        _add_report_event(
            connection, report_id=report_id, event_type=event_type, actor_id=coordinator_id,
            from_status=previous_status, to_status="forwarded",
            summary=f"Назначено ведомству «{str(representative['agency_name'])[:160]}»",
        )
        recipients = {representative_id}
        if previous_assignee is not None and previous_assignee != representative_id:
            recipients.add(previous_assignee)
        _add_admin_notifications(
            connection, recipients, kind="report_assigned",
            title="Назначено новое обращение",
            body=f"Вам назначено сообщение #{report_id}.",
            entity_type="control_report", entity_id=report_id,
        )
        row = connection.execute(
            """
            SELECT r.id, r.status, r.assigned_to, r.assigned_at, a.username AS assigned_username,
                   a.agency_name AS assigned_agency_name
            FROM control_reports r LEFT JOIN admins a ON a.id = r.assigned_to WHERE r.id = ?
            """,
            (report_id,),
        ).fetchone()
    return "assigned", dict(row) if row else None


def list_department_reports(
    representative_id: int,
    *,
    status: str = "",
    district: str = "",
    query: str = "",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    safe_page, safe_size = _page_values(page, page_size)
    filters = ["r.assigned_to = ?"]
    values: list[Any] = [representative_id]
    if status in REPORT_STATES:
        filters.append("r.status = ?")
        values.append(status)
    if district in DISTRICTS:
        filters.append("COALESCE(NULLIF(r.district, ''), o.district, '') = ?")
        values.append(district)
    if query.strip():
        term = f"%{query.strip()[:100]}%"
        filters.append("(r.body LIKE ? OR r.object_label LIKE ? OR r.location LIKE ?)")
        values.extend([term, term, term])
    where = " WHERE " + " AND ".join(filters)
    with db_cursor() as connection:
        summary_row = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN r.status IN ('received', 'reviewing', 'forwarded') THEN 1 ELSE 0 END) AS active,
                   SUM(CASE WHEN r.status = 'forwarded' AND NOT EXISTS (
                       SELECT 1 FROM control_report_responses rr WHERE rr.report_id = r.id
                   ) THEN 1 ELSE 0 END) AS awaiting_response,
                   SUM(CASE WHEN r.status = 'resolved' THEN 1 ELSE 0 END) AS resolved,
                   SUM(CASE WHEN r.status = 'closed' THEN 1 ELSE 0 END) AS closed
            FROM control_reports r WHERE r.assigned_to = ?
            """,
            (representative_id,),
        ).fetchone()
        total = int(connection.execute(
            "SELECT COUNT(*) FROM control_reports r LEFT JOIN objects o ON o.id = r.object_id" + where,
            values,
        ).fetchone()[0])
        rows = connection.execute(
            """
            SELECT r.id, r.object_id, r.object_label, r.kind, r.location, r.body, r.status,
                   r.created_at, r.updated_at, r.assigned_at,
                   COALESCE(NULLIF(r.district, ''), o.district, '') AS district,
                   o.locality AS object_locality, o.verification_status AS object_verification_status
            FROM control_reports r
            LEFT JOIN objects o ON o.id = r.object_id
            """ + where + " ORDER BY r.created_at DESC, r.id DESC LIMIT ? OFFSET ?",
            [*values, safe_size, (safe_page - 1) * safe_size],
        ).fetchall()
        result_rows = []
        for row in rows:
            item = dict(row)
            item["events"] = _control_report_events(connection, int(row["id"]))
            item["responses"] = _control_report_responses(connection, int(row["id"]))
            result_rows.append(item)
    return {
        "rows": result_rows,
        "districts": list(DISTRICTS),
        "summary": {key: int(summary_row[key] or 0) for key in ("total", "active", "awaiting_response", "resolved", "closed")},
        "pagination": {
            "page": safe_page, "page_size": safe_size, "total_items": total,
            "total_pages": max(1, (total + safe_size - 1) // safe_size),
        },
    }


def add_control_report_response(
    report_id: int,
    author_id: int,
    response: str,
    actions_taken: str,
    attachments: list[dict[str, Any]],
) -> tuple[str, dict[str, Any] | None]:
    clean_response = str(response or "").strip()
    clean_actions = str(actions_taken or "").strip()
    if not 10 <= len(clean_response) <= 5000 or len(clean_actions) > 2000:
        return "invalid_response", None
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        account = connection.execute(
            "SELECT role, agency_name, username FROM admins WHERE id = ?", (author_id,)
        ).fetchone()
        if not account or str(account["role"]) != "agency":
            return "forbidden", None
        report = connection.execute(
            "SELECT assigned_to, assigned_by, status FROM control_reports WHERE id = ?", (report_id,)
        ).fetchone()
        if not report:
            return "report_not_found", None
        if report["assigned_to"] is None or int(report["assigned_to"]) != author_id:
            return "forbidden", None
        if str(report["status"]) in {"resolved", "closed"}:
            return "report_closed", None
        cursor = connection.execute(
            """
            INSERT INTO control_report_responses
                (report_id, author_id, agency_name, response, actions_taken, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (report_id, author_id, str(account["agency_name"] or ""), clean_response, clean_actions, now),
        )
        response_id = int(cursor.lastrowid)
        for attachment in attachments:
            connection.execute(
                """
                INSERT INTO control_report_attachments
                    (response_id, storage_key, original_name, content_type, file_size, uploaded_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    response_id, str(attachment["storage_key"]), str(attachment["original_name"])[:180],
                    str(attachment["content_type"]), int(attachment["file_size"]), author_id, now,
                ),
            )
        connection.execute(
            "UPDATE control_reports SET updated_at = ?, updated_by = ? WHERE id = ?",
            (now, author_id, report_id),
        )
        _add_report_event(
            connection, report_id=report_id, event_type="agency_response", actor_id=author_id,
            summary="Представитель ведомства передал ответ и информацию о действиях",
        )
        assigned_by = int(report["assigned_by"]) if report["assigned_by"] is not None else None
        recipients = {assigned_by} if assigned_by is not None else _admin_ids_for_roles(connection, ("admin", "monitor"))
        _add_admin_notifications(
            connection, recipients, kind="report_response_received",
            title="Получен ответ ведомства",
            body=f"По сообщению #{report_id} поступил ответ. Проверьте его перед обновлением статуса жителя.",
            entity_type="control_report", entity_id=report_id,
        )
        saved = connection.execute(
            """
            SELECT cr.id, cr.report_id, cr.author_id, cr.agency_name, cr.response,
                   cr.actions_taken, cr.created_at, a.username AS author_username
            FROM control_report_responses cr LEFT JOIN admins a ON a.id = cr.author_id
            WHERE cr.id = ?
            """,
            (response_id,),
        ).fetchone()
        result = dict(saved) if saved else None
        if result is not None:
            result["attachments"] = [
                dict(row) for row in connection.execute(
                    "SELECT id, original_name, content_type, file_size, created_at FROM control_report_attachments WHERE response_id = ? ORDER BY id",
                    (response_id,),
                ).fetchall()
            ]
    return "saved", result


def get_control_report_attachment(
    attachment_id: int, user_id: int, *, allow_all_assigned: bool = False,
) -> dict[str, Any] | None:
    with db_cursor() as connection:
        row = connection.execute(
            """
            SELECT a.id, a.storage_key, a.original_name, a.content_type, a.file_size,
                   r.assigned_to, r.id AS report_id
            FROM control_report_attachments a
            JOIN control_report_responses rr ON rr.id = a.response_id
            JOIN control_reports r ON r.id = rr.report_id
            WHERE a.id = ?
            """,
            (attachment_id,),
        ).fetchone()
    if not row:
        return None
    if not allow_all_assigned and (row["assigned_to"] is None or int(row["assigned_to"]) != user_id):
        return None
    return dict(row)


def list_admin_notifications(admin_id: int, limit: int = 30) -> dict[str, Any]:
    safe_limit = max(1, min(60, int(limit)))
    with db_cursor() as connection:
        unread_count = int(connection.execute(
            "SELECT COUNT(*) FROM admin_notifications WHERE recipient_admin_id = ? AND read_at = ''",
            (admin_id,),
        ).fetchone()[0])
        rows = connection.execute(
            """
            SELECT id, kind, title, body, entity_type, entity_id, created_at, read_at
            FROM admin_notifications WHERE recipient_admin_id = ?
            ORDER BY created_at DESC, id DESC LIMIT ?
            """,
            (admin_id, safe_limit),
        ).fetchall()
    return {"rows": [dict(row) for row in rows], "unread_count": unread_count}


def mark_admin_notifications_read(admin_id: int, notification_ids: list[int] | None = None) -> int:
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        if notification_ids:
            ids = sorted({int(value) for value in notification_ids if int(value) > 0})[:100]
            if not ids:
                return 0
            placeholders = ",".join("?" for _ in ids)
            cursor = connection.execute(
                f"UPDATE admin_notifications SET read_at = ? WHERE recipient_admin_id = ? AND read_at = '' AND id IN ({placeholders})",
                [now, admin_id, *ids],
            )
        else:
            cursor = connection.execute(
                "UPDATE admin_notifications SET read_at = ? WHERE recipient_admin_id = ? AND read_at = ''",
                (now, admin_id),
            )
    return int(cursor.rowcount)


def _poll_payload(connection: sqlite3.Connection, poll: sqlite3.Row, client_hash: str = "") -> dict[str, Any]:
    options = connection.execute(
        """
        SELECT o.id, o.object_id, o.label, COUNT(v.id) AS votes
        FROM public_poll_options o
        LEFT JOIN public_poll_votes v ON v.option_id = o.id
        WHERE o.poll_id = ?
        GROUP BY o.id
        ORDER BY o.id
        """,
        (int(poll["id"]),),
    ).fetchall()
    total_votes = sum(int(option["votes"] or 0) for option in options)
    has_voted = bool(client_hash) and connection.execute(
        "SELECT 1 FROM public_poll_votes WHERE poll_id = ? AND client_hash = ?",
        (int(poll["id"]), client_hash),
    ).fetchone() is not None
    return {
        "id": int(poll["id"]),
        "title": str(poll["title"]),
        "description": str(poll["description"] or ""),
        "status": str(poll["status"]),
        "created_at": str(poll["created_at"]),
        "total_votes": total_votes,
        "has_voted": has_voted,
        "options": [
            {
                "id": int(option["id"]),
                "object_id": int(option["object_id"]) if option["object_id"] is not None else None,
                "label": str(option["label"]),
                "votes": int(option["votes"] or 0),
            }
            for option in options
        ],
    }


def list_public_polls(client_token: str | None = None) -> list[dict[str, Any]]:
    client_hash = _client_hash(client_token)
    now = utc_now_iso()
    with db_cursor() as connection:
        rows = connection.execute(
            """
            SELECT id, title, description, status, created_at
            FROM public_polls
            WHERE status = 'open'
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()
        active = []
        for row in rows:
            options = connection.execute(
                "SELECT COUNT(*) FROM public_poll_options WHERE poll_id = ?", (int(row["id"]),)
            ).fetchone()[0]
            if options >= 2:
                active.append(_poll_payload(connection, row, client_hash))
    return active


def submit_poll_vote(
    poll_id: int, option_id: int, ip_address: str | None, client_token: str | None,
) -> tuple[str, dict[str, Any] | None]:
    client_hash = _client_hash(client_token)
    ip_hash = _ip_hash(ip_address)
    if not client_hash:
        raise ValueError("feedback_client_required")
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        poll = connection.execute(
            "SELECT id, title, description, status, created_at FROM public_polls WHERE id = ?",
            (poll_id,),
        ).fetchone()
        if not poll:
            return "not_found", None
        if str(poll["status"]) != "open":
            return "closed", None
        option = connection.execute(
            "SELECT 1 FROM public_poll_options WHERE id = ? AND poll_id = ?", (option_id, poll_id)
        ).fetchone()
        if not option:
            return "invalid_option", None
        if connection.execute(
            "SELECT 1 FROM public_poll_votes WHERE poll_id = ? AND client_hash = ?",
            (poll_id, client_hash),
        ).fetchone():
            return "already_voted", _poll_payload(connection, poll, client_hash)
        cutoff = _iso_after(days=1)
        rate_count = int(connection.execute(
            "SELECT COUNT(*) FROM public_poll_votes WHERE client_hash = ? AND created_at >= ?",
            (client_hash, cutoff),
        ).fetchone()[0])
        ip_count = int(connection.execute(
            "SELECT COUNT(*) FROM public_poll_votes WHERE ip_hash = ? AND created_at >= ?",
            (ip_hash, cutoff),
        ).fetchone()[0]) if ip_hash else 0
        if rate_count >= 20 or ip_count >= 80:
            return "rate_limited", None
        connection.execute(
            "INSERT INTO public_poll_votes (poll_id, option_id, client_hash, ip_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (poll_id, option_id, client_hash, ip_hash, utc_now_iso()),
        )
        refreshed = connection.execute(
            "SELECT id, title, description, status, created_at FROM public_polls WHERE id = ?", (poll_id,)
        ).fetchone()
        return "created", _poll_payload(connection, refreshed, client_hash)


def list_admin_polls() -> list[dict[str, Any]]:
    with db_cursor() as connection:
        rows = connection.execute(
            "SELECT id, title, description, status, created_at FROM public_polls ORDER BY created_at DESC, id DESC"
        ).fetchall()
        return [_poll_payload(connection, row) for row in rows]


def create_admin_poll(
    title: str, description: str, options: list[dict[str, Any]], status: str, admin_id: int,
) -> dict[str, Any]:
    if status not in POLL_STATES:
        raise ValueError("invalid_poll_status")
    if not isinstance(options, list) or any(not isinstance(option, dict) for option in options):
        raise ValueError("invalid_poll_options")
    if len(options) < 2:
        raise ValueError("poll_requires_two_options")
    if len(options) > 20:
        raise ValueError("poll_too_many_options")
    normalized_options: list[tuple[int | None, str]] = []
    seen: set[str] = set()
    eligible_projects = {
        int(item["db_id"]): str(item["name"])
        for item in list_poll_project_candidates()
    }
    for option in options:
        label = str(option.get("label", "")).strip()[:180]
        object_value = option.get("object_id")
        try:
            object_id = int(object_value) if object_value not in (None, "") else None
        except (TypeError, ValueError) as error:
            raise ValueError("invalid_poll_object") from error
        if object_id is not None:
            project_name = eligible_projects.get(object_id)
            if not project_name:
                raise ValueError("poll_project_not_verified")
        if not label and object_id is not None:
            label = project_name
        if label:
            key = label.casefold()
            if key in seen:
                raise ValueError("duplicate_poll_option")
            seen.add(key)
            normalized_options.append((object_id, label))
    if len(normalized_options) < 2:
        raise ValueError("poll_requires_two_options")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        cursor = connection.execute(
            "INSERT INTO public_polls (title, description, status, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title.strip()[:180], description.strip()[:1200], status, admin_id, now, now),
        )
        poll_id = int(cursor.lastrowid)
        connection.executemany(
            "INSERT INTO public_poll_options (poll_id, object_id, label, created_at) VALUES (?, ?, ?, ?)",
            [(poll_id, object_id, label, now) for object_id, label in normalized_options],
        )
        poll = connection.execute(
            "SELECT id, title, description, status, created_at FROM public_polls WHERE id = ?", (poll_id,)
        ).fetchone()
        return _poll_payload(connection, poll)


def set_admin_poll_status(poll_id: int, status: str) -> dict[str, Any] | None:
    if status not in POLL_STATES:
        raise ValueError("invalid_poll_status")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        cursor = connection.execute(
            "UPDATE public_polls SET status = ?, updated_at = ? WHERE id = ?", (status, now, poll_id)
        )
        if cursor.rowcount == 0:
            return None
        poll = connection.execute(
            "SELECT id, title, description, status, created_at FROM public_polls WHERE id = ?", (poll_id,)
        ).fetchone()
        return _poll_payload(connection, poll)


def _project_activity_payload(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "kind": str(row["kind"]),
        "title": str(row["title"]),
        "activity_date": str(row["activity_date"]),
        "quantity": int(row["quantity"]),
        "evidence_url": str(row["evidence_url"]),
        "notes": str(row["notes"] or ""),
        "status": str(row["status"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "created_by_name": str(row["created_by_name"] or ""),
        "reviewed_by_name": str(row["reviewed_by_name"] or ""),
    }


def list_admin_project_activities(
    *, kind: str = "", status: str = "", page: int = 1, page_size: int = 20,
) -> dict[str, Any]:
    safe_page, safe_size = _page_values(page, page_size)
    filters: list[str] = []
    values: list[Any] = []
    if kind in PROJECT_ACTIVITY_KINDS:
        filters.append("a.kind = ?")
        values.append(kind)
    if status in PROJECT_ACTIVITY_STATES:
        filters.append("a.status = ?")
        values.append(status)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    with db_cursor() as connection:
        total = int(connection.execute(
            "SELECT COUNT(*) FROM project_activities a" + where, values
        ).fetchone()[0])
        rows = connection.execute(
            """
            SELECT a.*, creator.username AS created_by_name, reviewer.username AS reviewed_by_name
            FROM project_activities a
            LEFT JOIN admins creator ON creator.id = a.created_by
            LEFT JOIN admins reviewer ON reviewer.id = a.reviewed_by
            """ + where + " ORDER BY CASE a.status WHEN 'pending' THEN 0 ELSE 1 END, a.activity_date DESC, a.id DESC LIMIT ? OFFSET ?",
            [*values, safe_size, (safe_page - 1) * safe_size],
        ).fetchall()
    total_pages = (total + safe_size - 1) // safe_size
    return {
        "rows": [_project_activity_payload(row) for row in rows],
        "pagination": {
            "page": safe_page,
            "page_size": safe_size,
            "total_items": total,
            "total_pages": total_pages,
        },
    }


def create_project_activity(
    *, kind: str, title: str, activity_date: str, quantity: int,
    evidence_url: str, notes: str, admin_id: int,
) -> dict[str, Any]:
    if kind not in PROJECT_ACTIVITY_KINDS:
        raise ValueError("invalid_project_activity_kind")
    title = title.strip()[:180]
    if len(title) < 3 or not 1 <= quantity <= 10000:
        raise ValueError("invalid_project_activity")
    partner_key = " ".join(title.split()).casefold() if kind == "partner_support" else ""
    if kind == "partner_support":
        quantity = 1
    now = utc_now_iso()
    try:
        with db_cursor(commit=True) as connection:
            cursor = connection.execute(
                """
                INSERT INTO project_activities
                    (kind, title, partner_key, activity_date, quantity, evidence_url, notes, status,
                     created_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
                """,
                (kind, title, partner_key, activity_date, quantity, evidence_url, notes[:1200], admin_id, now, now),
            )
            row = connection.execute(
                """
                SELECT a.*, creator.username AS created_by_name, reviewer.username AS reviewed_by_name
                FROM project_activities a
                LEFT JOIN admins creator ON creator.id = a.created_by
                LEFT JOIN admins reviewer ON reviewer.id = a.reviewed_by
                WHERE a.id = ?
                """,
                (int(cursor.lastrowid),),
            ).fetchone()
            return _project_activity_payload(row)
    except sqlite3.IntegrityError as error:
        if kind == "partner_support":
            raise ValueError("duplicate_project_partner") from error
        raise


def review_project_activity(
    activity_id: int, status: str, admin_id: int,
) -> dict[str, Any] | None:
    if status not in {"confirmed", "rejected"}:
        raise ValueError("invalid_project_activity_status")
    now = utc_now_iso()
    with db_cursor(commit=True) as connection:
        cursor = connection.execute(
            """
            UPDATE project_activities
            SET status = ?, reviewed_by = ?, updated_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (status, admin_id, now, activity_id),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            """
            SELECT a.*, creator.username AS created_by_name, reviewer.username AS reviewed_by_name
            FROM project_activities a
            LEFT JOIN admins creator ON creator.id = a.created_by
            LEFT JOIN admins reviewer ON reviewer.id = a.reviewed_by
            WHERE a.id = ?
            """,
            (activity_id,),
        ).fetchone()
        return _project_activity_payload(row)


def get_public_annual_results() -> list[dict[str, Any]]:
    """Return annual, non-identifying indicators for the public results dashboard."""
    results: dict[int, dict[str, Any]] = {
        year: {
            "year": year,
            "verified_objects": 0,
            "completed_objects": 0,
            "completion_rate": 0.0,
            "reports_received": 0,
            "reports_resolved": 0,
            "resolution_rate": 0.0,
            "confirmed_inspections": 0,
            "approved_reviews": 0,
            "average_rating": 0.0,
            "published_ideas": 0,
            "idea_votes": 0,
            "activities": {kind: 0 for kind in PROJECT_ACTIVITY_KINDS},
        }
        for year in range(2020, 2027)
    }

    def target_year(value: object) -> int | None:
        raw = str(value or "").strip()
        if len(raw) != 4 or not raw.isdecimal():
            return None
        year = int(raw)
        return year if year in results else None

    def is_completed(status: object) -> bool:
        normalized = str(status or "").strip().casefold()
        return any(term in normalized for term in ("заверш", "выполн", "сдан")) or normalized in {
            "done", "complete", "completed",
        }

    with db_cursor() as connection:
        coordinate_placeholders = ", ".join("?" for _ in COUNTED_COORDINATE_METHODS)
        object_rows = connection.execute(
            f"""
            SELECT TRIM(year) AS year, status, COUNT(*) AS total
            FROM objects
            WHERE verification_status = 'verified'
              AND latitude IS NOT NULL AND longitude IS NOT NULL
              AND coordinate_method IN ({coordinate_placeholders})
            GROUP BY TRIM(year), status
            """,
            COUNTED_COORDINATE_METHODS,
        ).fetchall()
        for row in object_rows:
            year = target_year(row["year"])
            if year is None:
                continue
            count = int(row["total"] or 0)
            results[year]["verified_objects"] += count
            if is_completed(row["status"]):
                results[year]["completed_objects"] += count

        review_rows = connection.execute(
            """
            SELECT SUBSTR(r.created_at, 1, 4) AS year,
                   COUNT(*) AS total,
                   ROUND(AVG(r.rating), 2) AS average_rating
            FROM quality_reviews r
            JOIN objects o ON o.id = r.object_id
            WHERE r.status = 'approved' AND r.is_demo = 0 AND o.verification_status = 'verified' AND o.coordinate_method != 'demo'
            GROUP BY SUBSTR(r.created_at, 1, 4)
            """
        ).fetchall()
        for row in review_rows:
            year = target_year(row["year"])
            if year is None:
                continue
            results[year]["approved_reviews"] = int(row["total"] or 0)
            results[year]["average_rating"] = float(row["average_rating"] or 0)

        report_rows = connection.execute(
            """
            SELECT SUBSTR(r.created_at, 1, 4) AS year,
                   COUNT(*) AS total,
                   SUM(CASE WHEN r.status = 'resolved' THEN 1 ELSE 0 END) AS resolved
            FROM control_reports r
            LEFT JOIN objects o ON o.id = r.object_id
            WHERE r.object_id IS NULL OR o.verification_status = 'verified'
            GROUP BY SUBSTR(r.created_at, 1, 4)
            """
        ).fetchall()
        for row in report_rows:
            year = target_year(row["year"])
            if year is None:
                continue
            results[year]["reports_received"] = int(row["total"] or 0)
            results[year]["reports_resolved"] = int(row["resolved"] or 0)

        inspection_rows = connection.execute(
            """
            SELECT SUBSTR(confirmed_at, 1, 4) AS year, COUNT(*) AS total
            FROM public_inspections
            WHERE status = 'confirmed' AND confirmed_at IS NOT NULL AND confirmed_at != ''
            GROUP BY SUBSTR(confirmed_at, 1, 4)
            """
        ).fetchall()
        for row in inspection_rows:
            year = target_year(row["year"])
            if year is not None:
                results[year]["confirmed_inspections"] = int(row["total"] or 0)

        idea_rows = connection.execute(
            """
            SELECT SUBSTR(created_at, 1, 4) AS year, COUNT(*) AS total
            FROM beautification_ideas
            WHERE status IN ('open', 'closed', 'implemented')
            GROUP BY SUBSTR(created_at, 1, 4)
            """
        ).fetchall()
        for row in idea_rows:
            year = target_year(row["year"])
            if year is not None:
                results[year]["published_ideas"] = int(row["total"] or 0)

        idea_vote_rows = connection.execute(
            """
            SELECT SUBSTR(v.created_at, 1, 4) AS year, COUNT(*) AS total
            FROM beautification_idea_votes v
            JOIN beautification_ideas i ON i.id = v.idea_id
            WHERE i.status IN ('open', 'closed', 'implemented')
            GROUP BY SUBSTR(v.created_at, 1, 4)
            """
        ).fetchall()
        for row in idea_vote_rows:
            year = target_year(row["year"])
            if year is not None:
                results[year]["idea_votes"] = int(row["total"] or 0)

        activity_rows = connection.execute(
            """
            SELECT kind, SUBSTR(activity_date, 1, 4) AS year,
                   SUM(CASE WHEN kind = 'partner_support' THEN 1 ELSE quantity END) AS total
            FROM project_activities
            WHERE status = 'confirmed'
            GROUP BY kind, SUBSTR(activity_date, 1, 4)
            """
        ).fetchall()
        for row in activity_rows:
            year = target_year(row["year"])
            kind = str(row["kind"] or "")
            if year is None or kind not in PROJECT_ACTIVITY_KINDS:
                continue
            results[year]["activities"][kind] = int(row["total"] or 0)

    for item in results.values():
        objects = item["verified_objects"]
        reports = item["reports_received"]
        item["completion_rate"] = round(item["completed_objects"] * 100 / objects, 1) if objects else 0.0
        item["resolution_rate"] = round(item["reports_resolved"] * 100 / reports, 1) if reports else 0.0
    return list(results.values())


def get_admin_engagement_summary() -> dict[str, Any]:
    with db_cursor() as connection:
        review = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN r.status = 'pending' THEN 1 ELSE 0 END) AS pending,
                   SUM(CASE WHEN r.status = 'approved' AND r.is_demo = 0 AND o.verification_status = 'verified' AND o.coordinate_method != 'demo' THEN 1 ELSE 0 END) AS approved,
                   ROUND(AVG(CASE WHEN r.status = 'approved' AND r.is_demo = 0 AND o.verification_status = 'verified' AND o.coordinate_method != 'demo' THEN r.rating END), 1) AS average
            FROM quality_reviews r
            JOIN objects o ON o.id = r.object_id
            """
        ).fetchone()
        report = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN r.status IN ('received', 'reviewing') THEN 1 ELSE 0 END) AS pending,
                   SUM(CASE WHEN r.status = 'forwarded' THEN 1 ELSE 0 END) AS forwarded,
                   SUM(CASE WHEN r.status = 'resolved' THEN 1 ELSE 0 END) AS resolved
            FROM control_reports r
            LEFT JOIN objects o ON o.id = r.object_id
            WHERE r.object_id IS NULL OR o.verification_status = 'verified'
            """
        ).fetchone()
        poll = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END) AS open
            FROM public_polls
            """
        ).fetchone()
        votes = int(connection.execute("SELECT COUNT(*) FROM public_poll_votes").fetchone()[0])
        ideas = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending,
                   SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END) AS open,
                   SUM(CASE WHEN status IN ('open', 'closed', 'implemented') THEN 1 ELSE 0 END) AS published
            FROM beautification_ideas
            """
        ).fetchone()
        idea_votes = int(connection.execute("SELECT COUNT(*) FROM beautification_idea_votes").fetchone()[0])
        visitor_total = int(connection.execute("SELECT COUNT(*) FROM site_visitors").fetchone()[0])
        visitor_30d = int(connection.execute(
            "SELECT COUNT(*) FROM site_visitors WHERE last_seen >= ?", (_iso_after(days=30),)
        ).fetchone()[0])
        sessions_30d = int(connection.execute(
            "SELECT COALESCE(SUM(session_count), 0) FROM site_visitors WHERE last_seen >= ?", (_iso_after(days=30),)
        ).fetchone()[0])
        activity_totals = {
            str(row["kind"]): int(row["total"] or 0)
            for row in connection.execute(
                """
                SELECT kind,
                       SUM(CASE WHEN kind = 'partner_support' THEN 1 ELSE quantity END) AS total
                FROM project_activities
                WHERE status = 'confirmed'
                GROUP BY kind
                """
            ).fetchall()
        }
        activity_pending = int(connection.execute(
            "SELECT COUNT(*) FROM project_activities WHERE status = 'pending'"
        ).fetchone()[0])
        inspections = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'assigned' THEN 1 ELSE 0 END) AS assigned,
                   SUM(CASE WHEN status = 'submitted' THEN 1 ELSE 0 END) AS submitted,
                   SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed
            FROM public_inspections
            """
        ).fetchone()
    return {
        "reviews": {
            "total": int(review["total"] or 0), "pending": int(review["pending"] or 0),
            "approved": int(review["approved"] or 0), "average": float(review["average"] or 0),
        },
        "reports": {
            "total": int(report["total"] or 0), "pending": int(report["pending"] or 0),
            "forwarded": int(report["forwarded"] or 0), "resolved": int(report["resolved"] or 0),
        },
        "polls": {"total": int(poll["total"] or 0), "open": int(poll["open"] or 0), "votes": votes},
        "ideas": {
            "total": int(ideas["total"] or 0), "pending": int(ideas["pending"] or 0),
            "open": int(ideas["open"] or 0), "published": int(ideas["published"] or 0),
            "votes": idea_votes,
        },
        "visitors": {"total": visitor_total, "active_30d": visitor_30d, "sessions_30d": sessions_30d},
        "project_activities": {
            "confirmed": {
                kind: activity_totals.get(kind, 0) for kind in PROJECT_ACTIVITY_KINDS
            },
            "pending": activity_pending,
            "targets": PROJECT_ACTIVITY_TARGETS,
        },
        "inspections": {
            "total": int(inspections["total"] or 0),
            "assigned": int(inspections["assigned"] or 0),
            "submitted": int(inspections["submitted"] or 0),
            "confirmed": int(inspections["confirmed"] or 0),
        },
        "targets": {"reviews": 1000, "control_reports": 50, "public_checks": 50},
    }


def _idea_payload_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "title": str(row["title"]),
        "description": str(row["description"]),
        "district": str(row["district"]),
        "locality": str(row["locality"]),
        "place": str(row["place"] or ""),
        "status": str(row["status"]),
        "created_at": str(row["created_at"]),
        "total_votes": int(row["total_votes"] or 0),
        "has_voted": bool(row["has_voted"]),
    }


def _get_idea_payload(
    connection: sqlite3.Connection, idea_id: int, client_hash: str = "",
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT i.id, i.title, i.description, i.district, i.locality, i.place,
               i.status, i.created_at,
               (SELECT COUNT(*) FROM beautification_idea_votes v WHERE v.idea_id = i.id) AS total_votes,
               EXISTS(
                   SELECT 1 FROM beautification_idea_votes v
                   WHERE v.idea_id = i.id AND v.client_hash = ?
               ) AS has_voted
        FROM beautification_ideas i
        WHERE i.id = ?
        """,
        (client_hash, idea_id),
    ).fetchone()
    return _idea_payload_from_row(row) if row else None


def list_public_ideas(
    client_token: str | None = None, *, page: int = 1, page_size: int = 12,
) -> dict[str, Any]:
    client_hash = _client_hash(client_token)
    safe_page, safe_size = _page_values(page, page_size)
    offset = (safe_page - 1) * safe_size
    with db_cursor() as connection:
        total_items = int(connection.execute(
            "SELECT COUNT(*) FROM beautification_ideas WHERE status IN ('open', 'closed', 'implemented')"
        ).fetchone()[0])
        rows = connection.execute(
            """
            SELECT i.id, i.title, i.description, i.district, i.locality, i.place,
                   i.status, i.created_at,
                   (SELECT COUNT(*) FROM beautification_idea_votes v WHERE v.idea_id = i.id) AS total_votes,
                   EXISTS(
                       SELECT 1 FROM beautification_idea_votes v
                       WHERE v.idea_id = i.id AND v.client_hash = ?
                   ) AS has_voted
            FROM beautification_ideas i
            WHERE i.status IN ('open', 'closed', 'implemented')
            ORDER BY CASE i.status WHEN 'open' THEN 0 WHEN 'closed' THEN 1 ELSE 2 END,
                     total_votes DESC, i.created_at DESC, i.id DESC
            LIMIT ? OFFSET ?
            """,
            (client_hash, safe_size, offset),
        ).fetchall()
    return {
        "ideas": [_idea_payload_from_row(row) for row in rows],
        "pagination": {
            "page": safe_page,
            "page_size": safe_size,
            "total_items": total_items,
            "total_pages": max(1, (total_items + safe_size - 1) // safe_size),
        },
    }


def create_public_idea(
    title: str,
    description: str,
    district: str,
    locality: str,
    place: str,
    ip_address: str | None,
    client_token: str | None,
) -> tuple[str, dict[str, Any] | None]:
    normalized = {
        "title": " ".join(str(title or "").split()),
        "description": str(description or "").strip(),
        "district": str(district or "").strip(),
        "locality": " ".join(str(locality or "").split()),
        "place": " ".join(str(place or "").split()),
    }
    if (
        not 5 <= len(normalized["title"]) <= 100
        or not 20 <= len(normalized["description"]) <= 1500
        or normalized["district"] not in DISTRICTS
        or not 2 <= len(normalized["locality"]) <= 100
        or len(normalized["place"]) > 220
    ):
        raise ValueError("invalid_idea")
    client_hash = _client_hash(client_token)
    ip_hash = _ip_hash(ip_address)
    if not client_hash:
        raise ValueError("feedback_client_required")
    cutoff = _iso_after(days=1)
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        client_count = int(connection.execute(
            "SELECT COUNT(*) FROM beautification_ideas WHERE client_hash = ? AND created_at >= ?",
            (client_hash, cutoff),
        ).fetchone()[0])
        ip_count = int(connection.execute(
            "SELECT COUNT(*) FROM beautification_ideas WHERE ip_hash = ? AND created_at >= ?",
            (ip_hash, cutoff),
        ).fetchone()[0]) if ip_hash else 0
        if client_count >= 3 or ip_count >= 8:
            return "rate_limited", None
        previous = connection.execute(
            """SELECT description FROM beautification_ideas
               WHERE (client_hash = ? OR (ip_hash = ? AND ip_hash != '')) AND created_at >= ?""",
            (client_hash, ip_hash, cutoff),
        )
        if any(_comparable_text(row["description"]) == _comparable_text(normalized["description"])
               for row in previous):
            return "duplicate", None
        now = utc_now_iso()
        cursor = connection.execute(
            """
            INSERT INTO beautification_ideas
                (title, description, district, locality, place, status, client_hash, ip_hash, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
            """,
            (
                normalized["title"], normalized["description"], normalized["district"],
                normalized["locality"], normalized["place"], client_hash, ip_hash, now, now,
            ),
        )
        return "created", {"id": int(cursor.lastrowid), "status": "pending", "created_at": now}


def submit_idea_vote(
    idea_id: int, ip_address: str | None, client_token: str | None,
) -> tuple[str, dict[str, Any] | None]:
    client_hash = _client_hash(client_token)
    ip_hash = _ip_hash(ip_address)
    if not client_hash:
        raise ValueError("feedback_client_required")
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT status FROM beautification_ideas WHERE id = ?", (idea_id,)
        ).fetchone()
        if not row:
            return "not_found", None
        if str(row["status"]) != "open":
            return "closed", _get_idea_payload(connection, idea_id, client_hash)
        if connection.execute(
            "SELECT 1 FROM beautification_idea_votes WHERE idea_id = ? AND client_hash = ?",
            (idea_id, client_hash),
        ).fetchone():
            return "already_voted", _get_idea_payload(connection, idea_id, client_hash)
        cutoff = _iso_after(days=1)
        client_count = int(connection.execute(
            "SELECT COUNT(*) FROM beautification_idea_votes WHERE client_hash = ? AND created_at >= ?",
            (client_hash, cutoff),
        ).fetchone()[0])
        ip_count = int(connection.execute(
            "SELECT COUNT(*) FROM beautification_idea_votes WHERE ip_hash = ? AND created_at >= ?",
            (ip_hash, cutoff),
        ).fetchone()[0]) if ip_hash else 0
        if client_count >= 20 or ip_count >= 80:
            return "rate_limited", None
        connection.execute(
            "INSERT INTO beautification_idea_votes (idea_id, client_hash, ip_hash, created_at) VALUES (?, ?, ?, ?)",
            (idea_id, client_hash, ip_hash, utc_now_iso()),
        )
        return "created", _get_idea_payload(connection, idea_id, client_hash)


def list_admin_ideas(
    *, status: str = "", query: str = "", page: int = 1, page_size: int = 30,
) -> dict[str, Any]:
    safe_page, safe_size = _page_values(page, page_size)
    conditions: list[str] = []
    params: list[Any] = []
    if status in IDEA_STATES:
        conditions.append("i.status = ?")
        params.append(status)
    normalized_query = str(query or "").strip()[:180]
    if normalized_query:
        conditions.append("(i.title LIKE ? OR i.description LIKE ? OR i.locality LIKE ? OR i.place LIKE ?)")
        pattern = f"%{normalized_query}%"
        params.extend([pattern] * 4)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (safe_page - 1) * safe_size
    with db_cursor() as connection:
        total_items = int(connection.execute(
            f"SELECT COUNT(*) FROM beautification_ideas i {where}", params
        ).fetchone()[0])
        rows = connection.execute(
            f"""
            SELECT i.id, i.title, i.description, i.district, i.locality, i.place,
                   i.status, i.created_at,
                   (SELECT COUNT(*) FROM beautification_idea_votes v WHERE v.idea_id = i.id) AS total_votes,
                   0 AS has_voted
            FROM beautification_ideas i
            {where}
            ORDER BY CASE i.status WHEN 'pending' THEN 0 WHEN 'open' THEN 1 WHEN 'closed' THEN 2
                     WHEN 'implemented' THEN 3 ELSE 4 END,
                     i.created_at DESC, i.id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, safe_size, offset],
        ).fetchall()
    return {
        "rows": [_idea_payload_from_row(row) for row in rows],
        "pagination": {
            "page": safe_page,
            "page_size": safe_size,
            "total_items": total_items,
            "total_pages": max(1, (total_items + safe_size - 1) // safe_size),
        },
    }


def moderate_public_idea(
    idea_id: int, status: str, admin_id: int,
) -> tuple[str, dict[str, Any] | None]:
    if status not in IDEA_STATES or status == "pending":
        return "invalid_status", None
    transitions = {
        "pending": {"open", "rejected"},
        "open": {"closed", "implemented"},
        "closed": {"open", "implemented"},
        "implemented": set(),
        "rejected": set(),
    }
    with db_cursor(commit=True) as connection:
        row = connection.execute(
            "SELECT status FROM beautification_ideas WHERE id = ?", (idea_id,)
        ).fetchone()
        if not row:
            return "not_found", None
        current_status = str(row["status"])
        if status == current_status:
            return "unchanged", _get_idea_payload(connection, idea_id)
        if status not in transitions.get(current_status, set()):
            return "invalid_transition", _get_idea_payload(connection, idea_id)
        now = utc_now_iso()
        connection.execute(
            "UPDATE beautification_ideas SET status = ?, updated_at = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
            (status, now, admin_id, now, idea_id),
        )
        return "updated", _get_idea_payload(connection, idea_id)
