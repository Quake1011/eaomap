from __future__ import annotations

import json
import os
import random
import re
import sqlite3
from app import passport
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterator

from werkzeug.security import check_password_hash, generate_password_hash

from generate_eao_svg import default_repair_objects
from app.settings import (
    categories as configured_categories,
    database_path as configured_database_path,
    demo_data_enabled,
    default_admin_password,
    default_admin_username,
    demo_object_target,
    districts as configured_districts,
    editor_password,
    monitor_password,
    statuses as configured_statuses,
    validate_runtime_security,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
DATABASE_PATH = configured_database_path()
CURRENT_DEMO_SEED_VERSION = "2026-11-14-v3"
DEMO_OBJECT_TARGET = demo_object_target()
FEEDBACK_BURST_WINDOW_MINUTES = 15
FEEDBACK_BURST_LIMIT = 8
FEEDBACK_DAILY_WINDOW_HOURS = 24
FEEDBACK_DAILY_LIMIT = 30

CATEGORIES = [
    "Образование",
    "Здравоохранение",
    "Дороги",
    "ЖКХ",
    "Культура",
    "Спорт",
    "Общественные пространства",
]
STATUSES = ["В работе", "План", "Завершен", "Пауза"]
COORDINATE_METHODS = {
    "unknown",
    "address_geocode",
    "official_registry",
    "manual_checked",
    "approximate",
    "demo",
}
COUNTED_COORDINATE_METHODS = ("address_geocode", "official_registry", "manual_checked")
OBJECT_READINESS_FILTERS = frozenset({"incomplete", "source", "coordinates", "photo", "complete", "demo"})
DISTRICTS = [
    "городской округ Биробиджан",
    "Биробиджанский район",
    "Ленинский район",
    "Облученский район",
    "Октябрьский район",
    "Смидовичский район",
]

CATEGORIES = configured_categories() or CATEGORIES
STATUSES = configured_statuses() or STATUSES
DISTRICTS = configured_districts() or DISTRICTS

DEFAULT_ADMIN_USERNAME = default_admin_username()
DEFAULT_ADMIN_PASSWORD = default_admin_password()
DEFAULT_ADMIN_ACCOUNTS = [
    (DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD, "admin"),
    ("editor", editor_password(), "editor"),
    ("monitor", monitor_password(), "monitor"),
]
DEMO_PHOTO_SOURCE_PATTERN = re.compile(r"^https?://picsum\.photos/seed/([^/?#]+)/1280/860/?$", re.IGNORECASE)


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def normalize_category_name(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def normalize_demo_photo_src(value: object) -> str:
    raw_value = str(value or "").strip()
    if not raw_value:
        return ""
    match = DEMO_PHOTO_SOURCE_PATTERN.match(raw_value)
    if match:
        return f"/api/demo-photo/{match.group(1)}.svg"
    return raw_value


def normalize_object_photos(photos: list[dict[str, object]] | tuple[dict[str, object], ...] | None) -> list[dict[str, str]]:
    normalized_photos: list[dict[str, str]] = []
    for photo in list(photos or []):
        if not isinstance(photo, dict):
            continue
        normalized_photos.append(
            {
                "src": normalize_demo_photo_src(photo.get("src", "")),
                "type": "video" if str(photo.get("type", "image")).strip().lower() == "video" else "image",
                "poster": str(photo.get("poster", "")).strip()[:1000],
                "alt": str(photo.get("alt", "")).strip(),
                "caption": str(photo.get("caption", "")).strip(),
                "updated_at": str(photo.get("updated_at", "")).strip(),
                "stage": str(photo.get("stage", "")).strip(),
            }
        )
    return normalized_photos


def normalize_search_text(value: object) -> str:
    lowered = str(value or "").lower().replace("ё", "е")
    collapsed = re.sub(r"[^0-9a-zа-я]+", " ", lowered, flags=re.IGNORECASE)
    return " ".join(collapsed.split())


def _search_ngrams(value: object) -> set[str]:
    compact = normalize_search_text(value).replace(" ", "")
    if not compact:
        return set()
    size = 2 if len(compact) <= 5 else 3
    if len(compact) <= size:
        return {compact}
    return {compact[index : index + size] for index in range(len(compact) - size + 1)}


def _dice_similarity(left: object, right: object) -> float:
    left_ngrams = _search_ngrams(left)
    right_ngrams = _search_ngrams(right)
    if not left_ngrams or not right_ngrams:
        return 0.0
    overlap = len(left_ngrams & right_ngrams)
    return (2 * overlap) / (len(left_ngrams) + len(right_ngrams))


def _single_search_score(term: object, candidate: object) -> float:
    normalized_term = normalize_search_text(term)
    normalized_candidate = normalize_search_text(candidate)
    if not normalized_term or not normalized_candidate:
        return 0.0
    candidate_words = normalized_candidate.split()
    if normalized_term == normalized_candidate:
        return 1.6
    if normalized_term in normalized_candidate:
        starts = normalized_candidate.startswith(normalized_term) or any(
            word.startswith(normalized_term) for word in candidate_words
        )
        coverage = min(1.0, len(normalized_term) / max(1, len(normalized_candidate)))
        return 1.05 + (0.18 if starts else 0.0) + (0.22 * coverage)
    similarity = _dice_similarity(normalized_term, normalized_candidate)
    for word in candidate_words:
        similarity = max(similarity, _dice_similarity(normalized_term, word))
    return similarity


def search_query_score(query: object, values: list[object] | tuple[object, ...]) -> float:
    normalized_query = normalize_search_text(query)
    if not normalized_query:
        return 1.0
    candidates = [normalize_search_text(value) for value in values]
    candidates = [value for value in candidates if value]
    if not candidates:
        return 0.0
    aggregate = " ".join(candidates)
    search_spaces = list(dict.fromkeys([aggregate, *candidates, *aggregate.split()]))
    phrase_score = max(_single_search_score(normalized_query, candidate) for candidate in search_spaces)
    terms = normalized_query.split()
    term_score = 0.0
    if terms:
        term_score = sum(
            max(_single_search_score(term, candidate) for candidate in search_spaces)
            for term in terms
        ) / len(terms)
        if len(terms) > 1 and all(term in aggregate for term in terms):
            term_score = max(term_score, 1.12)
    return max(phrase_score, term_score)


def search_query_threshold(query: object) -> float:
    compact = normalize_search_text(query).replace(" ", "")
    if len(compact) <= 2:
        return 1.01
    if len(compact) <= 4:
        return 0.58
    if len(compact) <= 7:
        return 0.46
    return 0.34


def search_query_matches(query: object, values: list[object] | tuple[object, ...]) -> tuple[bool, float]:
    score = search_query_score(query, values)
    return score >= search_query_threshold(query), score


def _resolve_category_name(connection: sqlite3.Connection, value: object) -> str:
    normalized = normalize_category_name(value)
    if not normalized:
        return ""
    existing = connection.execute(
        "SELECT name FROM categories WHERE lower(name) = lower(?) LIMIT 1",
        (normalized,),
    ).fetchone()
    return str(existing["name"]) if existing else normalized


def _ensure_category(connection: sqlite3.Connection, value: object) -> str:
    resolved = _resolve_category_name(connection, value)
    if not resolved:
        return ""
    connection.execute(
        "INSERT OR IGNORE INTO categories (name, created_at) VALUES (?, ?)",
        (resolved, utc_now_iso()),
    )
    return resolved


def connect_db() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def db_cursor(commit: bool = False) -> Iterator[sqlite3.Connection]:
    connection = connect_db()
    try:
        yield connection
        if commit:
            connection.commit()
    finally:
        connection.close()


def initialize_database() -> None:
    validate_runtime_security()
    with db_cursor(commit=True) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin'
                    CHECK (role IN ('admin', 'editor', 'monitor', 'volunteer', 'agency')),
                agency_name TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS objects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                district TEXT NOT NULL,
                locality TEXT NOT NULL,
                status TEXT NOT NULL,
                year TEXT NOT NULL,
                stage TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                responsible TEXT NOT NULL DEFAULT '',
                customer TEXT NOT NULL DEFAULT '',
                supervisor TEXT NOT NULL DEFAULT '',
                contractor TEXT NOT NULL DEFAULT '',
                progress INTEGER NOT NULL DEFAULT 0,
                start_date TEXT NOT NULL DEFAULT '',
                deadline TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                budget TEXT NOT NULL DEFAULT '',
                risk TEXT NOT NULL DEFAULT '',
                approximate_address TEXT NOT NULL DEFAULT '',
                tags_json TEXT NOT NULL DEFAULT '[]',
                photos_json TEXT NOT NULL DEFAULT '[]',
                registry_id TEXT NOT NULL DEFAULT '',
                source_name TEXT NOT NULL DEFAULT '',
                source_url TEXT NOT NULL DEFAULT '',
                source_date TEXT NOT NULL DEFAULT '',
                verification_status TEXT NOT NULL DEFAULT 'unverified',
                likes INTEGER NOT NULL DEFAULT 0,
                dislikes INTEGER NOT NULL DEFAULT 0,
                map_x REAL,
                map_y REAL,
                latitude REAL,
                longitude REAL,
                coordinate_method TEXT NOT NULL DEFAULT 'unknown',
                modified_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_objects_name ON objects(name);
            CREATE INDEX IF NOT EXISTS idx_objects_locality ON objects(locality);
            CREATE INDEX IF NOT EXISTS idx_objects_district ON objects(district);
            CREATE INDEX IF NOT EXISTS idx_objects_category ON objects(category);
            CREATE INDEX IF NOT EXISTS idx_objects_status ON objects(status);
            CREATE INDEX IF NOT EXISTS idx_categories_name ON categories(name);

            CREATE TABLE IF NOT EXISTS object_feedback_votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                object_id INTEGER NOT NULL,
                ip_hash TEXT NOT NULL,
                client_token_hash TEXT NOT NULL DEFAULT '',
                user_agent_hash TEXT NOT NULL DEFAULT '',
                vote TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (object_id) REFERENCES objects(id) ON DELETE CASCADE,
                UNIQUE(object_id, ip_hash)
            );

            CREATE INDEX IF NOT EXISTS idx_object_feedback_votes_object_id
                ON object_feedback_votes(object_id);
            CREATE INDEX IF NOT EXISTS idx_object_feedback_votes_ip_hash
                ON object_feedback_votes(ip_hash);

            CREATE TABLE IF NOT EXISTS admin_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                admin_id INTEGER,
                username TEXT NOT NULL DEFAULT '',
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL DEFAULT '',
                entity_id INTEGER,
                entity_label TEXT NOT NULL DEFAULT '',
                district TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT '',
                ip_hash TEXT NOT NULL DEFAULT '',
                user_agent TEXT NOT NULL DEFAULT '',
                details_json TEXT NOT NULL DEFAULT '{}',
                FOREIGN KEY (admin_id) REFERENCES admins(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_admin_audit_created_at
                ON admin_audit_log(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_admin_audit_action
                ON admin_audit_log(action);
            CREATE INDEX IF NOT EXISTS idx_admin_audit_username
                ON admin_audit_log(username);
            CREATE INDEX IF NOT EXISTS idx_admin_audit_district
                ON admin_audit_log(district);
            """
        )
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(categories)")}
        for field in ("icon", "color"):
            if field not in columns:
                connection.execute(f"ALTER TABLE categories ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
        _ensure_objects_geolocation_columns(connection)
        _ensure_object_provenance_columns(connection)
        _ensure_object_registry_id_column(connection)
        _ensure_coordinate_method_column(connection)
        _ensure_feedback_vote_columns(connection)
        passport.setup(connection)
        _ensure_admin_role_column(connection)
        _ensure_admin_role_values(connection)
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS admin_sessions (
                token_hash TEXT PRIMARY KEY,
                admin_id INTEGER NOT NULL REFERENCES admins(id) ON DELETE CASCADE,
                created_at INTEGER NOT NULL,
                last_seen INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_admin_session_owner ON admin_sessions(admin_id);
        """)
        from app.civic_data import initialize_civic_schema

        initialize_civic_schema(connection)
        _seed_categories(connection)
        _seed_admin_accounts(connection)
        _bootstrap_demo_dataset(connection)
        _remove_demo_seed_activity(connection)
        _mark_legacy_demo_objects(connection)
        connection.execute("UPDATE objects SET coordinate_method = 'demo' WHERE verification_status = 'demo'")
        _normalize_demo_photo_sources(connection)
        _sync_missing_object_coordinates(connection)


def _ensure_objects_geolocation_columns(connection: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(objects)").fetchall()
    }
    if "approximate_address" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN approximate_address TEXT NOT NULL DEFAULT ''")
    if "latitude" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN latitude REAL")
    if "longitude" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN longitude REAL")


def _ensure_object_provenance_columns(connection: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(objects)").fetchall()
    }
    if "source_name" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN source_name TEXT NOT NULL DEFAULT ''")
    if "source_url" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN source_url TEXT NOT NULL DEFAULT ''")
    if "source_date" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN source_date TEXT NOT NULL DEFAULT ''")
    if "verification_status" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN verification_status TEXT NOT NULL DEFAULT 'unverified'")


def _ensure_object_registry_id_column(connection: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(objects)").fetchall()
    }
    if "registry_id" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN registry_id TEXT NOT NULL DEFAULT ''")
    connection.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_objects_registry_id
            ON objects(registry_id)
            WHERE TRIM(registry_id) != ''
        """
    )


def _ensure_coordinate_method_column(connection: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(objects)").fetchall()
    }
    if "coordinate_method" not in columns:
        connection.execute("ALTER TABLE objects ADD COLUMN coordinate_method TEXT NOT NULL DEFAULT 'unknown'")
    connection.execute(
        "UPDATE objects SET coordinate_method = 'unknown' "
        "WHERE coordinate_method IS NULL OR TRIM(coordinate_method) = ''"
    )


def _ensure_feedback_vote_columns(connection: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(object_feedback_votes)").fetchall()
    }
    if "client_token_hash" not in columns:
        connection.execute("ALTER TABLE object_feedback_votes ADD COLUMN client_token_hash TEXT NOT NULL DEFAULT ''")
    if "user_agent_hash" not in columns:
        connection.execute("ALTER TABLE object_feedback_votes ADD COLUMN user_agent_hash TEXT NOT NULL DEFAULT ''")
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_object_feedback_votes_client_token_hash
            ON object_feedback_votes(client_token_hash)
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_object_feedback_votes_user_agent_hash
            ON object_feedback_votes(user_agent_hash)
        """
    )


def _ensure_admin_role_column(connection: sqlite3.Connection) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(admins)").fetchall()
    }
    if "role" in columns:
        return
    connection.execute(
        "ALTER TABLE admins ADD COLUMN role TEXT NOT NULL DEFAULT 'admin' "
        "CHECK (role IN ('admin', 'editor', 'monitor', 'volunteer', 'agency'))"
    )
    connection.execute(
        """
        UPDATE admins
        SET role = CASE
            WHEN username = ? THEN 'admin'
            WHEN username = 'editor' THEN 'editor'
            WHEN username = 'monitor' THEN 'monitor'
            ELSE 'admin'
        END
        """,
        (DEFAULT_ADMIN_USERNAME,),
    )


def _ensure_admin_role_values(connection: sqlite3.Connection) -> None:
    """Expand the existing SQLite role constraint without changing account IDs or references."""
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'admins'"
    ).fetchone()
    schema = str(row["sql"] or "").lower() if row else ""
    columns = {
        str(column[1]) for column in connection.execute("PRAGMA table_info(admins)").fetchall()
    }
    if "'volunteer'" in schema and "'agency'" in schema and "agency_name" in columns:
        return

    # Build a replacement under a temporary name. Keeping the original table name
    # in all foreign-key declarations avoids rewriting references during migration.
    if connection.in_transaction:
        connection.commit()
    connection.execute("PRAGMA foreign_keys = OFF")
    if int(connection.execute("PRAGMA foreign_keys").fetchone()[0]) != 0:
        raise RuntimeError("Could not pause foreign keys for admin role migration")
    try:
        connection.execute("BEGIN IMMEDIATE")
        agency_projection = "agency_name" if "agency_name" in columns else "''"
        connection.execute(
            """
            CREATE TABLE admins_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin'
                    CHECK (role IN ('admin', 'editor', 'monitor', 'volunteer', 'agency')),
                agency_name TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            f"""
            INSERT INTO admins_new (id, username, password_hash, role, agency_name, created_at)
            SELECT id, username, password_hash, role,
                   {agency_projection}, created_at FROM admins
            """
        )
        connection.execute("DROP TABLE admins")
        connection.execute("ALTER TABLE admins_new RENAME TO admins")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys = ON")
def _seed_categories(connection: sqlite3.Connection) -> None:
    now = utc_now_iso()
    existing_names = {
        normalize_category_name(row["name"]).casefold()
        for row in connection.execute("SELECT name FROM categories").fetchall()
        if normalize_category_name(row["name"])
    }
    # A renamed or removed default category must not reappear after a restart.
    seeded = _get_state(connection, "category_defaults_seeded")
    for category in (() if seeded else CATEGORIES):
        normalized = normalize_category_name(category)
        if normalized.casefold() in existing_names:
            continue
        connection.execute(
            "INSERT INTO categories (name, created_at) VALUES (?, ?)",
            (normalized, now),
        )
        existing_names.add(normalized.casefold())
    if not seeded:
        _set_state(connection, "category_defaults_seeded", "1")
    for row in connection.execute("SELECT DISTINCT category FROM objects WHERE TRIM(category) != ''").fetchall():
        category_name = normalize_category_name(row["category"])
        if not category_name or category_name.casefold() in existing_names:
            continue
        connection.execute(
            "INSERT INTO categories (name, created_at) VALUES (?, ?)",
            (category_name, now),
        )
        existing_names.add(category_name.casefold())


def _seed_admin_accounts(connection: sqlite3.Connection) -> None:
    # Bootstrap only a new database. Deleted bootstrap users must stay deleted.
    if connection.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
        return
    now = utc_now_iso()
    for username, password, role in DEFAULT_ADMIN_ACCOUNTS:
        if not username:
            continue
        connection.execute(
            """
            INSERT INTO admins (username, password_hash, role, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (username, generate_password_hash(password), role, now),
        )


def _bootstrap_demo_dataset(connection: sqlite3.Connection) -> None:
    if not demo_data_enabled():
        return
    version = _get_state(connection, "demo_seed_version")
    if version == CURRENT_DEMO_SEED_VERSION:
        return

    objects_count = int(connection.execute("SELECT COUNT(*) FROM objects").fetchone()[0])
    if objects_count:
        if version:
            _set_state(connection, "demo_seed_version", CURRENT_DEMO_SEED_VERSION)
        return

    _seed_demo_dataset(connection)


def reseed_demo_dataset(force: bool = True) -> None:
    if not demo_data_enabled():
        raise ValueError("demo_data_disabled")
    with db_cursor(commit=True) as connection:
        if force:
            connection.execute("DELETE FROM object_feedback_votes")
            connection.execute("DELETE FROM admin_audit_log")
            connection.execute("DELETE FROM objects")
            connection.execute("DELETE FROM sqlite_sequence WHERE name IN ('objects', 'object_feedback_votes', 'admin_audit_log')")
        _seed_admin_accounts(connection)
        _seed_demo_dataset(connection)


def _seed_demo_dataset(connection: sqlite3.Connection) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    rows = []
    for item in default_repair_objects(target_count=DEMO_OBJECT_TARGET):
        row = _object_payload_from_dict(item, modified_at=now.isoformat())
        row["verification_status"] = "demo"
        row["likes"] = 0
        row["dislikes"] = 0
        rows.append(row)

    connection.execute("DELETE FROM object_feedback_votes")
    connection.execute("DELETE FROM admin_audit_log")
    connection.execute("DELETE FROM objects")
    connection.execute("DELETE FROM sqlite_sequence WHERE name IN ('objects', 'object_feedback_votes', 'admin_audit_log')")
    connection.executemany(
        """
        INSERT INTO objects (
            name, category, district, locality, status, year, stage, description,
            responsible, customer, supervisor, contractor, progress, start_date,
            deadline, updated_at, budget, risk, approximate_address, tags_json, photos_json,
            source_name, source_url, source_date, verification_status, likes, dislikes,
            map_x, map_y, latitude, longitude, modified_at
        )
        VALUES (
            :name, :category, :district, :locality, :status, :year, :stage, :description,
            :responsible, :customer, :supervisor, :contractor, :progress, :start_date,
            :deadline, :updated_at, :budget, :risk, :approximate_address, :tags_json, :photos_json,
            :source_name, :source_url, :source_date, :verification_status, :likes, :dislikes,
            :map_x, :map_y, :latitude, :longitude, :modified_at
        )
        """,
        rows,
    )
    _sync_missing_object_coordinates(connection)

    _set_state(connection, "demo_seed_version", CURRENT_DEMO_SEED_VERSION)
    _set_state(connection, "dataset_mode", "demo")


def _remove_demo_seed_activity(connection: sqlite3.Connection) -> None:
    if _get_state(connection, "demo_seed_activity_cleaned"):
        return
    reserved_ip_hashes = [
        hash_feedback_ip(f"198.51.100.{address}")
        for address in range(1, 251)
    ] + [
        hash_feedback_ip(f"203.0.113.{address}")
        for address in range(1, 251)
    ]
    placeholders = ",".join("?" for _ in reserved_ip_hashes)
    connection.execute(
        f"DELETE FROM object_feedback_votes WHERE ip_hash IN ({placeholders})",
        reserved_ip_hashes,
    )
    connection.execute(
        "DELETE FROM admin_audit_log WHERE user_agent = 'demo-seed/1.0'"
    )
    _sync_feedback_counts(connection)
    _set_state(connection, "demo_seed_activity_cleaned", "2026-11-14")


def _mark_legacy_demo_objects(connection: sqlite3.Connection) -> None:
    if _get_state(connection, "object_provenance_initialized"):
        return
    seed_version = _get_state(connection, "demo_seed_version")
    if seed_version:
        connection.execute(
            """
            UPDATE objects
            SET verification_status = 'demo'
            WHERE source_name = '' AND source_url = '' AND source_date = ''
            """
        )
        _set_state(connection, "dataset_mode", "demo")
    _set_state(connection, "object_provenance_initialized", "2026-11-14")


def _sync_feedback_counts(connection: sqlite3.Connection) -> None:
    connection.execute("UPDATE objects SET likes = 0, dislikes = 0")
    connection.execute(
        """
        UPDATE objects
        SET likes = (
            SELECT COUNT(*) FROM object_feedback_votes
            WHERE vote = 'like' AND object_id = objects.id
        ),
        dislikes = (
            SELECT COUNT(*) FROM object_feedback_votes
            WHERE vote = 'dislike' AND object_id = objects.id
        )
        """
    )


def _get_state(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute(
        "SELECT value FROM app_state WHERE key = ?",
        (key,),
    ).fetchone()
    return str(row["value"]) if row else None


def _set_state(connection: sqlite3.Connection, key: str, value: str) -> None:
    connection.execute(
        """
        INSERT INTO app_state (key, value)
        VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


def _normalize_demo_photo_sources(connection: sqlite3.Connection) -> int:
    rows = connection.execute(
        "SELECT id, photos_json FROM objects WHERE photos_json IS NOT NULL AND TRIM(photos_json) != ''"
    ).fetchall()
    updates: list[tuple[str, int]] = []
    for row in rows:
        try:
            photos = json.loads(row["photos_json"] or "[]")
        except json.JSONDecodeError:
            continue
        normalized_photos = normalize_object_photos(photos)
        if normalized_photos == photos:
            continue
        updates.append((json.dumps(normalized_photos, ensure_ascii=False), int(row["id"])))
    if not updates:
        return 0
    connection.executemany(
        "UPDATE objects SET photos_json = ? WHERE id = ?",
        updates,
    )
    return len(updates)


def _sync_missing_object_coordinates(connection: sqlite3.Connection) -> int:
    missing_count = int(
        connection.execute(
            """SELECT COUNT(*) FROM objects
               WHERE verification_status = 'demo'
                 AND (latitude IS NULL OR longitude IS NULL)"""
        ).fetchone()[0]
    )
    if missing_count <= 0:
        return 0

    rows = connection.execute(
        """SELECT * FROM objects
           WHERE verification_status = 'demo'
             AND (latitude IS NULL OR longitude IS NULL)
           ORDER BY id ASC"""
    ).fetchall()
    if not rows:
        return 0

    from app.osm_bundle import resolve_object_coordinates

    items = [_row_to_object(row, with_frontend_id=True) for row in rows]
    resolved_items = resolve_object_coordinates(items)
    stored_by_id = {
        int(row["id"]): (row["latitude"], row["longitude"])
        for row in rows
    }
    updates: list[tuple[float, float, int]] = []
    for item in resolved_items:
        object_id = int(item.get("db_id") or 0)
        if object_id <= 0:
            continue
        latitude = item.get("latitude")
        longitude = item.get("longitude")
        if latitude is None or longitude is None:
            continue
        current_latitude, current_longitude = stored_by_id.get(object_id, (None, None))
        if current_latitude is not None and current_longitude is not None:
            continue
        updates.append((float(latitude), float(longitude), object_id))

    if not updates:
        return 0

    connection.executemany(
        """
        UPDATE objects
        SET latitude = ?, longitude = ?, coordinate_method = 'demo'
        WHERE id = ?
        """,
        updates,
    )
    return len(updates)


def sync_missing_object_coordinates() -> int:
    with db_cursor(commit=True) as connection:
        return _sync_missing_object_coordinates(connection)


def _ensure_object_coordinates(
    connection: sqlite3.Connection,
    object_id: int,
    *,
    force: bool = False,
) -> bool:
    row = connection.execute(
        "SELECT * FROM objects WHERE id = ?",
        (object_id,),
    ).fetchone()
    if not row:
        return False
    if str(row["verification_status"] or "unverified") != "demo":
        return False
    if not force and row["latitude"] is not None and row["longitude"] is not None:
        return False

    from app.osm_bundle import resolve_single_object_coordinates

    resolved = resolve_single_object_coordinates(_row_to_object(row, with_frontend_id=True))
    if not resolved or resolved.get("latitude") is None or resolved.get("longitude") is None:
        return False

    connection.execute(
        """
        UPDATE objects
        SET latitude = ?, longitude = ?, coordinate_method = 'demo'
        WHERE id = ?
        """,
        (float(resolved["latitude"]), float(resolved["longitude"]), object_id),
    )
    return True


def _object_payload_from_dict(data: dict[str, object], modified_at: str | None = None) -> dict[str, object]:
    normalized_photos = normalize_object_photos(list(data.get("photos", []) or []))
    source_name = str(data.get("source_name", "")).strip()[:240]
    source_url = str(data.get("source_url", "")).strip()[:1000]
    if source_url and not source_url.lower().startswith(("https://", "http://")):
        source_url = ""
    source_date = str(data.get("source_date", "")).strip()[:40]
    verification_status = str(data.get("verification_status", "unverified")).strip().lower()
    if verification_status not in {"unverified", "verified", "demo"}:
        verification_status = "unverified"
    if verification_status == "verified" and not (source_name and source_date):
        verification_status = "unverified"
    coordinate_method = str(data.get("coordinate_method", "unknown") or "unknown").strip().lower()
    if coordinate_method not in COORDINATE_METHODS:
        coordinate_method = "unknown"
    if verification_status == "demo":
        coordinate_method = "demo"
    elif (
        data.get("latitude") is None
        or data.get("longitude") is None
        or coordinate_method == "demo"
    ):
        coordinate_method = "unknown"
    return {
        "name": str(data.get("name", "")).strip(),
        "category": normalize_category_name(data.get("category", "")),
        "district": str(data.get("district", "")).strip(),
        "locality": str(data.get("locality", "")).strip(),
        "status": str(data.get("status", "")).strip(),
        "year": str(data.get("year", "")).strip(),
        "stage": str(data.get("stage", "")).strip(),
        "description": str(data.get("description", "")).strip(),
        "responsible": str(data.get("responsible", "")).strip(),
        "customer": str(data.get("customer", "")).strip(),
        "supervisor": str(data.get("supervisor", "")).strip(),
        "contractor": str(data.get("contractor", "")).strip(),
        "progress": max(0, min(100, int(data.get("progress", 0) or 0))),
        "start_date": str(data.get("start_date", "")).strip(),
        "deadline": str(data.get("deadline", "")).strip(),
        "updated_at": str(data.get("updated_at", "")).strip(),
        "budget": str(data.get("budget", "")).strip(),
        "risk": str(data.get("risk", "")).strip(),
        "approximate_address": str(data.get("approximate_address", "")).strip(),
        "tags_json": json.dumps(list(data.get("tags", []) or []), ensure_ascii=False),
        "photos_json": json.dumps(normalized_photos, ensure_ascii=False),
        "registry_id": str(data.get("registry_id", "")).strip()[:180],
        "source_name": source_name,
        "source_url": source_url,
        "source_date": source_date,
        "verification_status": verification_status,
        "coordinate_method": coordinate_method,
        "likes": max(0, int(data.get("likes", 0) or 0)),
        "dislikes": max(0, int(data.get("dislikes", 0) or 0)),
        "map_x": data.get("map_x"),
        "map_y": data.get("map_y"),
        "latitude": data.get("latitude"),
        "longitude": data.get("longitude"),
        "modified_at": modified_at or utc_now_iso(),
    }


def _row_to_object(row: sqlite3.Row, with_frontend_id: bool = False) -> dict[str, object]:
    item = {
        "db_id": int(row["id"]),
        "name": row["name"],
        "category": row["category"],
        "district": row["district"],
        "locality": row["locality"],
        "status": row["status"],
        "year": row["year"],
        "stage": row["stage"],
        "description": row["description"],
        "responsible": row["responsible"],
        "customer": row["customer"],
        "supervisor": row["supervisor"],
        "contractor": row["contractor"],
        "progress": int(row["progress"]),
        "start_date": row["start_date"],
        "deadline": row["deadline"],
        "updated_at": row["updated_at"],
        "budget": row["budget"],
        "risk": row["risk"],
        "approximate_address": row["approximate_address"],
        "tags": json.loads(row["tags_json"] or "[]"),
        "photos": json.loads(row["photos_json"] or "[]"),
        "registry_id": row["registry_id"] if "registry_id" in row.keys() else "",
        "source_name": row["source_name"] if "source_name" in row.keys() else "",
        "source_url": row["source_url"] if "source_url" in row.keys() else "",
        "source_date": row["source_date"] if "source_date" in row.keys() else "",
        "verification_status": row["verification_status"] if "verification_status" in row.keys() else "unverified",
        "coordinate_method": row["coordinate_method"] if "coordinate_method" in row.keys() else "unknown",
        "likes": int(row["likes"] or 0),
        "dislikes": int(row["dislikes"] or 0),
        "map_x": row["map_x"],
        "map_y": row["map_y"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "modified_at": row["modified_at"],
    }
    if with_frontend_id:
        item["id"] = f"db-{row['id']}"
    return item


def _summary_from_object(item: dict[str, object]) -> dict[str, object]:
    photos = list(item.get("photos", []) or [])
    description_preview = _description_preview_from_text(item.get("description", ""))
    return {
        "id": item.get("id"),
        "db_id": item.get("db_id"),
        "name": item.get("name"),
        "category": item.get("category"),
        "district": item.get("district"),
        "locality": item.get("locality"),
        "status": item.get("status"),
        "year": item.get("year"),
        "stage": item.get("stage"),
        "progress": item.get("progress"),
        "updated_at": item.get("updated_at"),
        "approximate_address": item.get("approximate_address"),
        "description_preview": description_preview,
        "likes": item.get("likes", 0),
        "dislikes": item.get("dislikes", 0),
        "map_x": item.get("map_x"),
        "map_y": item.get("map_y"),
        "latitude": item.get("latitude"),
        "longitude": item.get("longitude"),
        "photos_count": sum(map(_is_project_photo, photos)),
        "verification_status": item.get("verification_status", "unverified"),
        "coordinate_method": item.get("coordinate_method", "unknown"),
    }


def _description_preview_from_text(value: object, limit: int = 180) -> str:
    description = str(value or "").strip()
    preview = description[:limit].rstrip()
    if len(description) > limit:
        return f"{preview}…"
    return preview


def hash_feedback_ip(ip_address: str | None) -> str:
    normalized = str(ip_address or "").split(",")[0].strip()
    return sha256(normalized.encode("utf-8")).hexdigest() if normalized else ""


def hash_feedback_client_token(client_token: str | None) -> str:
    normalized = str(client_token or "").strip()
    return sha256(normalized.encode("utf-8")).hexdigest() if normalized else ""


def hash_feedback_user_agent(user_agent: str | None) -> str:
    normalized = " ".join(str(user_agent or "").strip().lower().split())
    return sha256(normalized.encode("utf-8")).hexdigest() if normalized else ""


def fetch_objects_for_map() -> list[dict[str, object]]:
    with db_cursor() as connection:
        rows = connection.execute(
            "SELECT * FROM objects ORDER BY name COLLATE NOCASE ASC"
        ).fetchall()
    return [_row_to_object(row, with_frontend_id=True) for row in rows]


def list_public_objects() -> list[dict[str, object]]:
    items = fetch_objects_for_map()
    if not demo_data_enabled():
        items = [
            item for item in items
            if item.get("verification_status") != "demo" and item.get("coordinate_method") != "demo"
        ]
    return [_summary_from_object(item) for item in items]


def list_public_object_summaries() -> list[dict[str, object]]:
    demo_filter = "" if demo_data_enabled() else "WHERE verification_status != 'demo' AND coordinate_method != 'demo'"
    with db_cursor() as connection:
        rows = connection.execute(
            f"""
            SELECT
                id,
                name,
                category,
                district,
                locality,
                status,
                year,
                stage,
                description,
                approximate_address,
                responsible,
                customer,
                supervisor,
                contractor,
                budget,
                risk,
                tags_json,
                source_name,
                source_url,
                source_date,
                registry_id,
                progress,
                updated_at,
                start_date,
                deadline,
                photos_json,
                latitude,
                longitude,
                coordinate_method,
                (SELECT changed_at FROM object_versions WHERE object_id=objects.id ORDER BY id DESC LIMIT 1) AS edited_at,
                verification_status,
                json_extract(p.content, '$.program') AS program,
                json_extract(p.content, '$.condition') AS condition,
                json_array_length(p.content, '$.shapes') AS shape_count,
                json_array_length(p.content, '$.events') AS event_count
            FROM objects
            LEFT JOIN object_passports p ON p.object_id=objects.id
            {demo_filter}
            ORDER BY name COLLATE NOCASE ASC
            """
        ).fetchall()
    summaries: list[dict[str, object]] = []
    for row in rows:
        try:
            parsed_tags = json.loads(row["tags_json"] or "[]")
        except (TypeError, ValueError):
            parsed_tags = []
        tags = [str(tag).strip() for tag in parsed_tags if str(tag).strip()] if isinstance(parsed_tags, list) else []
        try:
            parsed_photos = json.loads(row["photos_json"] or "[]")
        except (TypeError, ValueError):
            parsed_photos = []
        photos = [photo for photo in parsed_photos if isinstance(photo, dict)] if isinstance(parsed_photos, list) else []
        search_values = [
            row["id"], row["name"], row["category"], row["district"], row["locality"], row["status"],
            row["year"], row["stage"], row["description"], row["approximate_address"], row["responsible"],
            row["customer"], row["supervisor"], row["contractor"], row["budget"], row["risk"],
            row["source_name"], row["source_url"], row["source_date"], row["registry_id"], row["progress"],
            row["updated_at"], row["start_date"], row["deadline"], row["coordinate_method"],
            row["verification_status"], row["program"], row["condition"], *tags,
            *(value for photo in photos for value in (photo.get("alt"), photo.get("caption"), photo.get("stage"))),
        ]
        summaries.append({
            "id": f"db-{row['id']}",
            "db_id": row["id"],
            "edited_at": row["edited_at"] or "",
            "program": row["program"] or "",
            "condition": row["condition"] or "",
            "has_territory": bool(row["shape_count"]),
            "has_history": bool(row["event_count"]),
            "name": row["name"],
            "category": row["category"],
            "district": row["district"],
            "locality": row["locality"],
            "status": row["status"],
            "year": row["year"],
            "stage": row["stage"],
            "approximate_address": row["approximate_address"],
            "description_preview": _description_preview_from_text(row["description"]),
            "search_text": " ".join(str(value).strip() for value in search_values if value is not None and str(value).strip()),
            "responsible": row["responsible"],
            "customer": row["customer"],
            "supervisor": row["supervisor"],
            "contractor": row["contractor"],
            "budget": row["budget"],
            "risk": row["risk"],
            "tags": tags,
            "source_name": row["source_name"],
            "source_url": row["source_url"],
            "source_date": row["source_date"],
            "registry_id": row["registry_id"],
            "progress": int(row["progress"] or 0),
            "updated_at": row["updated_at"],
            "start_date": row["start_date"],
            "deadline": row["deadline"],
            "photos_count": sum(map(_is_project_photo, photos)),
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "coordinate_method": row["coordinate_method"] if "coordinate_method" in row.keys() else "unknown",
            "verification_status": row["verification_status"] if "verification_status" in row.keys() else "unverified",
        })
    return summaries


def get_public_object_detail(object_id: int) -> dict[str, object] | None:
    item = get_object(object_id, with_frontend_id=True)
    return item if item else None


def _object_filters_sql(
    filters: dict[str, object] | None = None,
    *,
    include_search: bool = True,
) -> tuple[str, list[object]]:
    settings = filters or {}
    sql = " FROM objects WHERE 1 = 1"
    params: list[object] = []
    search = str(settings.get("q", "") or "").strip()
    if include_search and search:
        sql += " AND (name LIKE ? OR locality LIKE ? OR district LIKE ? OR category LIKE ?)"
        token = f"%{search}%"
        params.extend([token, token, token, token])
    if settings.get("category"):
        sql += " AND category = ?"
        params.append(str(settings["category"]))
    if settings.get("district"):
        sql += " AND district = ?"
        params.append(str(settings["district"]))
    if settings.get("status"):
        sql += " AND status = ?"
        params.append(str(settings["status"]))
    return sql, params


def _object_readiness_flags(item: dict[str, object]) -> dict[str, bool]:
    verification_status = str(item.get("verification_status", "") or "")
    coordinate_method = str(item.get("coordinate_method", "") or "")
    is_demo = verification_status == "demo" or coordinate_method == "demo"
    has_source = (
        verification_status == "verified"
        and bool(str(item.get("source_name", "") or "").strip())
        and bool(str(item.get("source_date", "") or "").strip())
    )
    has_coordinates = (
        item.get("latitude") is not None
        and item.get("longitude") is not None
        and coordinate_method in COUNTED_COORDINATE_METHODS
    )
    has_photo = _has_project_photo(item.get("photos", []))
    return {
        "demo": is_demo,
        "source": has_source,
        "coordinates": has_coordinates,
        "photo": has_photo,
        "complete": has_source and has_coordinates and has_photo,
    }


def _matches_object_readiness(item: dict[str, object], readiness: str) -> bool:
    flags = _object_readiness_flags(item)
    if readiness == "demo":
        return flags["demo"]
    if flags["demo"]:
        return False
    if readiness == "incomplete":
        return not flags["complete"]
    if readiness == "source":
        return not flags["source"]
    if readiness == "coordinates":
        return not flags["coordinates"]
    if readiness == "photo":
        return not flags["photo"]
    if readiness == "complete":
        return flags["complete"]
    return True


def _objects_matching_readiness(filters: dict[str, object] | None, readiness: str) -> list[dict[str, object]]:
    base_filters = {key: value for key, value in (filters or {}).items() if key != "readiness"}
    items = _list_objects_fuzzy(base_filters) if base_filters.get("q") else list_objects(base_filters)
    return [item for item in items if _matches_object_readiness(item, readiness)]


def _object_search_values(item: dict[str, object]) -> tuple[object, ...]:
    return (
        item.get("name"),
        item.get("locality"),
        item.get("district"),
        item.get("category"),
        item.get("status"),
        item.get("year"),
        item.get("stage"),
        item.get("description"),
        item.get("approximate_address"),
        item.get("responsible"),
        item.get("customer"),
        item.get("supervisor"),
        item.get("contractor"),
        " ".join(item.get("tags", []) or []),
    )


def _list_objects_fuzzy(filters: dict[str, object] | None = None) -> list[dict[str, object]]:
    settings = filters or {}
    sql, params = _object_filters_sql(settings, include_search=False)
    query = f"SELECT *{sql} ORDER BY modified_at DESC, name COLLATE NOCASE ASC"
    with db_cursor() as connection:
        rows = connection.execute(query, params).fetchall()
    items = [_row_to_object(row) for row in rows]
    search = str(settings.get("q", "") or "").strip()
    if not search:
        return items
    scored: list[tuple[float, dict[str, object]]] = []
    for item in items:
        matched, score = search_query_matches(search, _object_search_values(item))
        if matched:
            scored.append((score, item))
    scored.sort(key=lambda entry: str(entry[1].get("name", "")).casefold())
    scored.sort(key=lambda entry: str(entry[1].get("modified_at", "")), reverse=True)
    scored.sort(key=lambda entry: entry[0], reverse=True)
    return [item for _, item in scored]


def count_objects(filters: dict[str, object] | None = None) -> int:
    settings = filters or {}
    readiness = str(settings.get("readiness", "") or "").strip()
    if readiness in OBJECT_READINESS_FILTERS:
        return len(_objects_matching_readiness(settings, readiness))
    if settings.get("q"):
        return len(_list_objects_fuzzy(settings))
    sql, params = _object_filters_sql(settings)
    with db_cursor() as connection:
        return int(connection.execute(f"SELECT COUNT(*){sql}", params).fetchone()[0])


def list_objects(
    filters: dict[str, object] | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[dict[str, object]]:
    settings = filters or {}
    readiness = str(settings.get("readiness", "") or "").strip()
    if readiness in OBJECT_READINESS_FILTERS:
        items = _objects_matching_readiness(settings, readiness)
        safe_offset = max(0, int(offset))
        if limit is None:
            return items[safe_offset:]
        safe_limit = max(1, min(int(limit), 500))
        return items[safe_offset : safe_offset + safe_limit]
    if settings.get("q"):
        items = _list_objects_fuzzy(settings)
        if limit is None:
            return items[max(0, int(offset)) :]
        safe_offset = max(0, int(offset))
        safe_limit = max(1, min(int(limit), 500))
        return items[safe_offset : safe_offset + safe_limit]
    sql, params = _object_filters_sql(settings)
    query = f"SELECT *{sql} ORDER BY modified_at DESC, name COLLATE NOCASE ASC"
    if limit is not None:
        query += " LIMIT ? OFFSET ?"
        params.extend([max(1, min(int(limit), 500)), max(0, int(offset))])
    with db_cursor() as connection:
        rows = connection.execute(query, params).fetchall()
    return [_row_to_object(row) for row in rows]


def get_object(object_id: int, with_frontend_id: bool = False, history: bool = False, version: int = 0) -> dict[str, object] | None:
    with db_cursor() as connection:
        row = connection.execute(
            "SELECT * FROM objects WHERE id = ?",
            (object_id,),
        ).fetchone()
        if not row:
            return None
        if version and history and not with_frontend_id:
            saved = connection.execute("SELECT snapshot FROM object_versions WHERE object_id=? AND id=?",
                                       (object_id, version)).fetchone()
            if not saved:
                return None
            item = json.loads(saved[0])
            passport.upgrade_passport(item.setdefault("passport", {}))
        else:
            item = passport.read(connection, _row_to_object(row, with_frontend_id=with_frontend_id), with_frontend_id)
        if history and not with_frontend_id:
            item["versions"] = passport.versions(connection, object_id)
        return item


def _ensure_registry_id_available(
    connection: sqlite3.Connection,
    registry_id: str,
    *,
    exclude_object_id: int | None = None,
) -> None:
    normalized = str(registry_id or "").strip()
    if not normalized:
        return
    query = "SELECT id FROM objects WHERE registry_id = ?"
    params: list[object] = [normalized]
    if exclude_object_id is not None:
        query += " AND id != ?"
        params.append(int(exclude_object_id))
    if connection.execute(query + " LIMIT 1", params).fetchone():
        raise ValueError(f"Номер записи реестра «{normalized}» уже закреплён за другим объектом.")


def create_object(data: dict[str, object]) -> int:
    payload = _object_payload_from_dict(data)
    with db_cursor(commit=True) as connection:
        payload["category"] = _ensure_category(connection, payload["category"])
        _ensure_registry_id_available(connection, str(payload["registry_id"]))
        cursor = connection.execute(
            """
            INSERT INTO objects (
                name, category, district, locality, status, year, stage, description,
                responsible, customer, supervisor, contractor, progress, start_date,
                deadline, updated_at, budget, risk, approximate_address, tags_json, photos_json,
                registry_id, source_name, source_url, source_date, verification_status,
                likes, dislikes, map_x, map_y, latitude, longitude, coordinate_method, modified_at
            )
            VALUES (
                :name, :category, :district, :locality, :status, :year, :stage, :description,
                :responsible, :customer, :supervisor, :contractor, :progress, :start_date,
                :deadline, :updated_at, :budget, :risk, :approximate_address, :tags_json, :photos_json,
                :registry_id, :source_name, :source_url, :source_date, :verification_status,
                :likes, :dislikes, :map_x, :map_y, :latitude, :longitude, :coordinate_method, :modified_at
            )
            """,
            payload,
        )
        object_id = int(cursor.lastrowid)
        passport.save(connection, object_id, payload["category"], data)
        if payload["latitude"] is None or payload["longitude"] is None:
            _ensure_object_coordinates(connection, object_id, force=True)
        return object_id


def update_object(object_id: int, data: dict[str, object]) -> None:
    payload = _object_payload_from_dict(data)
    payload["id"] = object_id
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM objects WHERE id=?", (object_id,)).fetchone()
        if not row:
            raise ValueError("Объект не найден.")
        if "_revision" in data:
            latest = connection.execute("SELECT COALESCE(MAX(id),0) FROM object_versions WHERE object_id=?",
                                        (object_id,)).fetchone()[0]
            if latest != data["_revision"]:
                raise ValueError("Карточку уже изменили. Скопируйте свои правки и заново откройте объект.")
        previous = _row_to_object(row)
        passport.remember(connection, previous, data.get("_author", "Редактор"), utc_now_iso())
        payload["category"] = _ensure_category(connection, payload["category"])
        _ensure_registry_id_available(connection, str(payload["registry_id"]), exclude_object_id=object_id)
        passport.save(connection, object_id, payload["category"], data)
        payload["likes"], payload["dislikes"] = row["likes"], row["dislikes"]
        connection.execute(
            """
            UPDATE objects
            SET
                name = :name,
                category = :category,
                district = :district,
                locality = :locality,
                status = :status,
                year = :year,
                stage = :stage,
                description = :description,
                responsible = :responsible,
                customer = :customer,
                supervisor = :supervisor,
                contractor = :contractor,
                progress = :progress,
                start_date = :start_date,
                deadline = :deadline,
                updated_at = :updated_at,
                budget = :budget,
                risk = :risk,
                approximate_address = :approximate_address,
                tags_json = :tags_json,
                photos_json = :photos_json,
                registry_id = :registry_id,
                source_name = :source_name,
                source_url = :source_url,
                source_date = :source_date,
                verification_status = :verification_status,
                likes = :likes,
                dislikes = :dislikes,
                map_x = :map_x,
                map_y = :map_y,
                latitude = :latitude,
                longitude = :longitude,
                coordinate_method = :coordinate_method,
                modified_at = :modified_at
            WHERE id = :id
            """,
            payload,
        )
        if payload["latitude"] is None or payload["longitude"] is None:
            _ensure_object_coordinates(connection, object_id, force=True)


def delete_object(object_id: int) -> None:
    with db_cursor(commit=True) as connection:
        connection.execute("DELETE FROM objects WHERE id = ?", (object_id,))


def get_admin_by_username(username: str) -> dict[str, object] | None:
    with db_cursor() as connection:
        row = connection.execute(
            "SELECT * FROM admins WHERE username = ?",
            (username,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "role": row["role"] if "role" in row.keys() else "admin",
        "agency_name": str(row["agency_name"] or "") if "agency_name" in row.keys() else "",
        "password_hash": row["password_hash"],
    }


SESSION_MAX_SECONDS = 8 * 3600
SESSION_IDLE_SECONDS = 30 * 60


def get_admin(admin_id: int, token_hash: str, touch: bool = True) -> dict[str, object] | None:
    now = int(datetime.now(UTC).timestamp())
    with db_cursor(commit=True) as connection:
        row = connection.execute(
            """SELECT a.id, a.username, a.role, a.agency_name, s.last_seen
               FROM admins a JOIN admin_sessions s ON s.admin_id = a.id
               WHERE a.id = ? AND s.token_hash = ? AND s.created_at > ? AND s.last_seen > ?""",
            (admin_id, token_hash, now - SESSION_MAX_SECONDS, now - SESSION_IDLE_SECONDS),
        ).fetchone()
        if touch and row and row["last_seen"] < now - 30:
            connection.execute("UPDATE admin_sessions SET last_seen=? WHERE token_hash=?", (now, token_hash))
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "role": row["role"] if "role" in row.keys() else "admin",
        "agency_name": str(row["agency_name"] or "") if "agency_name" in row.keys() else "",
    } if row else None


def revoke_admin_session(token_hash: str) -> None:
    with db_cursor(commit=True) as connection:
        connection.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (token_hash,))


def list_categories() -> list[str]:
    return [row["name"] for row in list_category_styles()]


def list_category_styles() -> list[dict[str, str]]:
    with db_cursor() as connection:
        rows = connection.execute(
            "SELECT name, icon, color FROM categories ORDER BY name COLLATE NOCASE ASC"
        ).fetchall()
    categories = []
    seen: set[str] = set()
    for row in rows:
        normalized = normalize_category_name(row["name"])
        if not normalized:
            continue
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        categories.append({"name": normalized, "icon": row["icon"], "color": row["color"]})
    return categories


CATEGORY_ICONS = frozenset("""
    pin road utilities health culture school park sport bus family building
    heart leaf bike factory shield light book music train bridge water paw star
""".split())


def _validate_category_design(icon: str, color: str) -> None:
    if icon not in CATEGORY_ICONS or not re.fullmatch(r"#[a-fA-F0-9]{6}", color):
        raise ValueError("Выберите значок и цвет из палитры.")


def create_category(name: str, icon: str = "", color: str = "", fields=None) -> str:
    normalized = normalize_category_name(name)
    if not normalized:
        raise ValueError("Название категории обязательно.")
    if len(normalized) > 100:
        raise ValueError("Название категории должно быть не длиннее 100 символов.")
    if icon or color:
        _validate_category_design(icon, color)
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        for row in connection.execute("SELECT name FROM categories"):
            if normalize_category_name(row["name"]).casefold() == normalized.casefold():
                return str(row["name"])
        connection.execute("INSERT INTO categories(name, icon, color, created_at, fields_json) VALUES (?, ?, ?, ?, ?)",
                           (normalized, icon, color, utc_now_iso(), passport.fields_json([] if fields is None else fields)))
        return normalized


def list_categories_with_usage() -> list[dict[str, object]]:
    with db_cursor() as connection:
        rows = connection.execute(
            """
            SELECT c.name, c.icon, c.color, c.fields_json, COUNT(o.id) AS object_count
            FROM categories c
            LEFT JOIN objects o ON lower(o.category) = lower(c.name)
            GROUP BY c.id, c.name
            ORDER BY c.name COLLATE NOCASE ASC
            """
        ).fetchall()
    categories: list[dict[str, object]] = []
    seen: set[str] = set()
    for row in rows:
        normalized = normalize_category_name(row["name"])
        if not normalized:
            continue
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        categories.append({
            "name": normalized,
            "object_count": int(row["object_count"] or 0),
            "fields": json.loads(row["fields_json"]),
            "icon": row["icon"],
            "color": row["color"],
        })
    return categories


def rename_category(current_name: str, new_name: str, icon: str = "", color: str = "", fields=None) -> dict[str, object]:
    normalized_current = normalize_category_name(current_name)
    normalized_new = normalize_category_name(new_name)
    if not normalized_current:
        raise ValueError("Не указана категория для переименования.")
    if not normalized_new:
        raise ValueError("Новое название категории обязательно.")
    if len(normalized_new) > 100 and normalized_new != normalized_current:
        raise ValueError("Название категории должно быть не длиннее 100 символов.")
    if icon or color:
        _validate_category_design(icon, color)
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        current_row = connection.execute(
            "SELECT id, name FROM categories WHERE lower(name) = lower(?) LIMIT 1",
            (normalized_current,),
        ).fetchone()
        if not current_row:
            raise ValueError("Категория не найдена.")
        current_resolved = normalize_category_name(current_row["name"])
        if not current_resolved:
            raise ValueError("Категория не найдена.")

        if fields is not None:
            connection.execute("UPDATE categories SET fields_json=? WHERE id=?",
                               (passport.fields_json(fields), current_row["id"]))
        if icon:
            if any(row["id"] != current_row["id"] and row["name"].casefold() == normalized_new.casefold()
                   for row in connection.execute("SELECT id, name FROM categories")):
                raise ValueError("Категория с таким названием уже есть.")
            connection.execute("UPDATE categories SET icon = ?, color = ? WHERE id = ?",
                               (icon, color, current_row["id"]))
            if current_resolved == normalized_new:
                return {"old_name": current_resolved, "new_name": normalized_new, "icon": icon,
                        "color": color, "affected_objects": 0, "affected_audit_rows": 0, "merged": False}

        target_row = connection.execute(
            "SELECT id, name FROM categories WHERE lower(name) = lower(?) LIMIT 1",
            (normalized_new,),
        ).fetchone()
        target_resolved = normalize_category_name(target_row["name"]) if target_row else normalized_new
        if icon:
            target_resolved = normalized_new

        if current_resolved == target_resolved:
            raise ValueError("Название категории не изменилось.")

        affected_objects = int(
            connection.execute(
                "SELECT COUNT(*) FROM objects WHERE lower(category) = lower(?)",
                (current_resolved,),
            ).fetchone()[0]
        )
        affected_audit_rows = int(
            connection.execute(
                "SELECT COUNT(*) FROM admin_audit_log WHERE lower(category) = lower(?)",
                (current_resolved,),
            ).fetchone()[0]
        )

        now = utc_now_iso()
        connection.execute(
            "UPDATE objects SET category = ?, modified_at = ? WHERE lower(category) = lower(?)",
            (target_resolved, now, current_resolved),
        )
        connection.execute(
            "UPDATE admin_audit_log SET category = ? WHERE lower(category) = lower(?)",
            (target_resolved, current_resolved),
        )

        merged = False
        if target_row and int(target_row["id"]) != int(current_row["id"]):
            connection.execute("DELETE FROM categories WHERE id = ?", (int(current_row["id"]),))
            merged = True
        else:
            connection.execute(
                "UPDATE categories SET name = ? WHERE id = ?",
                (target_resolved, int(current_row["id"])),
            )

        return {
            "old_name": current_resolved,
            "new_name": target_resolved,
            "affected_objects": affected_objects,
            "affected_audit_rows": affected_audit_rows,
            "merged": merged,
        }


def delete_category(name: str) -> dict[str, object]:
    normalized = normalize_category_name(name)
    if not normalized:
        raise ValueError("Не указана категория для удаления.")
    with db_cursor(commit=True) as connection:
        category_row = connection.execute(
            "SELECT id, name FROM categories WHERE lower(name) = lower(?) LIMIT 1",
            (normalized,),
        ).fetchone()
        if not category_row:
            raise ValueError("Категория уже удалена.")
        resolved = normalize_category_name(category_row["name"])
        attached_objects = int(
            connection.execute(
                "SELECT COUNT(*) FROM objects WHERE lower(category) = lower(?)",
                (resolved,),
            ).fetchone()[0]
        )
        if attached_objects:
            raise ValueError(
                f"Категорию «{resolved}» нельзя удалить: к ней привязано объектов: {attached_objects}."
            )
        connection.execute("DELETE FROM categories WHERE id = ?", (int(category_row["id"]),))
        return {
            "name": resolved,
            "affected_objects": attached_objects,
        }


def list_admins(include_sessions: bool = False) -> list[dict[str, object]]:
    with db_cursor() as connection:
        rows = connection.execute(
            "SELECT id, username, role, agency_name, created_at FROM admins ORDER BY username COLLATE NOCASE ASC"
        ).fetchall()
        if not include_sessions:
            return [dict(row) for row in rows]
        now = int(datetime.now(UTC).timestamp())
        counts = dict(connection.execute(
            """SELECT admin_id, count(*) FROM admin_sessions
               WHERE created_at > ? AND last_seen > ? GROUP BY admin_id""",
            (now - SESSION_MAX_SECONDS, now - SESSION_IDLE_SECONDS),
        ))
        return [dict(row, active_sessions=counts.get(row["id"], 0)) for row in rows]


def revoke_account_sessions(admin_id: int) -> dict[str, object] | None:
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT username FROM admins WHERE id=?", (admin_id,)).fetchone()
        if not row:
            return None
        connection.execute("DELETE FROM admin_sessions WHERE admin_id=?", (admin_id,))
        return {"username": row["username"]}


def _validate_admin_account(
    username: str,
    password: str | None,
    role: str | None = None,
    agency_name: str | None = None,
) -> tuple[str, str | None, str | None, str | None]:
    if not isinstance(username, str):
        raise ValueError("invalid_username")
    if password is not None and not isinstance(password, str):
        raise ValueError("invalid_password")
    if role is not None and not isinstance(role, str):
        raise ValueError("invalid_role")
    if agency_name is not None and not isinstance(agency_name, str):
        raise ValueError("invalid_agency_name")
    clean_username = username.strip()
    clean_password = password
    clean_role = role.strip().lower() if role is not None else None
    clean_agency_name = agency_name.strip()[:180] if agency_name is not None else None
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", clean_username):
        raise ValueError("invalid_username")
    if clean_password is not None and not 12 <= len(clean_password) <= 256:
        raise ValueError("invalid_password")
    if clean_role is not None and clean_role not in {"admin", "editor", "monitor", "volunteer", "agency"}:
        raise ValueError("invalid_role")
    if agency_name is not None and len(agency_name.strip()) > 180:
        raise ValueError("invalid_agency_name")
    return clean_username, clean_password, clean_role, clean_agency_name


def create_admin_account(
    username: str,
    password: str,
    role: str,
    agency_name: str | None = None,
) -> dict[str, object]:
    clean_username, clean_password, clean_role, clean_agency_name = _validate_admin_account(
        username, password, role, agency_name
    )
    if clean_password is None or clean_role is None:
        raise ValueError("invalid_payload")
    if clean_role == "agency" and not clean_agency_name:
        raise ValueError("agency_name_required")
    if clean_role != "agency":
        clean_agency_name = ""
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        duplicate = connection.execute(
            "SELECT 1 FROM admins WHERE lower(username) = lower(?) LIMIT 1", (clean_username,)
        ).fetchone()
        if duplicate:
            raise ValueError("duplicate_username")
        cursor = connection.execute(
            "INSERT INTO admins (username, password_hash, role, agency_name, created_at) VALUES (?, ?, ?, ?, ?)",
            (clean_username, generate_password_hash(clean_password), clean_role, clean_agency_name, utc_now_iso()),
        )
        row = connection.execute(
            "SELECT id, username, role, agency_name, created_at FROM admins WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return dict(row)


def update_admin_account(
    admin_id: int,
    *,
    role: str | None = None,
    password: str | None = None,
    agency_name: str | None = None,
) -> dict[str, object]:
    if role is None and password is None and agency_name is None:
        raise ValueError("empty_update")
    _, clean_password, clean_role, clean_agency_name = _validate_admin_account(
        "valid-user", password, role, agency_name
    )
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT id, username, role, agency_name, created_at FROM admins WHERE id = ?", (admin_id,)
        ).fetchone()
        if not row:
            raise ValueError("not_found")
        previous_role = str(row["role"])
        next_role = clean_role if clean_role is not None else previous_role
        next_agency_name = clean_agency_name if clean_agency_name is not None else str(row["agency_name"] or "")
        if next_role == "agency" and not next_agency_name.strip():
            raise ValueError("agency_name_required")
        if next_role != "agency":
            next_agency_name = ""
        if previous_role == "admin" and clean_role is not None and clean_role != "admin":
            admin_count = int(connection.execute("SELECT COUNT(*) FROM admins WHERE role = 'admin'").fetchone()[0])
            if admin_count <= 1:
                raise ValueError("last_admin_required")
        updates: list[str] = []
        values: list[object] = []
        if clean_role is not None:
            updates.append("role = ?")
            values.append(clean_role)
        if next_agency_name != str(row["agency_name"] or ""):
            updates.append("agency_name = ?")
            values.append(next_agency_name)
        if clean_password is not None:
            updates.append("password_hash = ?")
            values.append(generate_password_hash(clean_password))
        values.append(admin_id)
        connection.execute(f"UPDATE admins SET {', '.join(updates)} WHERE id = ?", values)
        if clean_password is not None or previous_role != next_role or next_agency_name != row["agency_name"]:
            connection.execute("DELETE FROM admin_sessions WHERE admin_id = ?", (admin_id,))
        result = connection.execute(
            "SELECT id, username, role, agency_name, created_at FROM admins WHERE id = ?", (admin_id,)
        ).fetchone()
    return dict(result)


def delete_admin_account(admin_id: int) -> dict[str, object]:
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT id, username, role, created_at FROM admins WHERE id = ?", (admin_id,)
        ).fetchone()
        if not row:
            raise ValueError("not_found")
        if str(row["role"]) == "admin":
            admin_count = int(connection.execute("SELECT COUNT(*) FROM admins WHERE role = 'admin'").fetchone()[0])
            if admin_count <= 1:
                raise ValueError("last_admin_required")
        connection.execute("DELETE FROM admins WHERE id = ?", (admin_id,))
    return dict(row)


def verify_admin_credentials(username: str, password: str, token_hash: str) -> dict[str, object] | None:
    admin = get_admin_by_username(username)
    if not admin:
        return None
    if not check_password_hash(str(admin["password_hash"]), password):
        return None
    now = int(datetime.now(UTC).timestamp())
    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "DELETE FROM admin_sessions WHERE created_at <= ? OR last_seen <= ?",
            (now - SESSION_MAX_SECONDS, now - SESSION_IDLE_SECONDS),
        )
        # A concurrent password reset must not resurrect access.
        inserted = connection.execute(
            """INSERT INTO admin_sessions (token_hash, admin_id, created_at, last_seen)
               SELECT ?, id, ?, ? FROM admins WHERE id = ? AND password_hash = ? AND role = ?""",
            (token_hash, now, now, admin["id"], admin["password_hash"], admin["role"]),
        )
        if not inserted.rowcount:
            return None
    return {
        "id": int(admin["id"]),
        "username": str(admin["username"]),
        "role": str(admin.get("role", "admin")),
        "agency_name": str(admin.get("agency_name", "")),
    }


def log_audit_event(
    *,
    action: str,
    admin_id: int | None = None,
    username: str = "",
    entity_type: str = "",
    entity_id: int | None = None,
    entity_label: str = "",
    district: str = "",
    category: str = "",
    status: str = "",
    ip_address: str | None = None,
    user_agent: str = "",
    details: dict[str, object] | None = None,
) -> None:
    with db_cursor(commit=True) as connection:
        connection.execute(
            """
            INSERT INTO admin_audit_log (
                created_at, admin_id, username, action, entity_type, entity_id, entity_label,
                district, category, status, ip_hash, user_agent, details_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                utc_now_iso(),
                admin_id,
                username,
                action,
                entity_type,
                entity_id,
                entity_label,
                district,
                category,
                status,
                hash_feedback_ip(ip_address),
                user_agent[:255],
                json.dumps(details or {}, ensure_ascii=False),
            ),
        )


def _audit_log_filters_sql(
    settings: dict[str, object],
    *,
    include_search: bool = True,
) -> tuple[str, list[object]]:
    sql = """
        FROM admin_audit_log
        WHERE 1 = 1
    """
    params: list[object] = []
    if settings.get("username"):
        sql += " AND username = ?"
        params.append(str(settings["username"]))
    if settings.get("action"):
        sql += " AND action = ?"
        params.append(str(settings["action"]))
    if settings.get("entity_type"):
        sql += " AND entity_type = ?"
        params.append(str(settings["entity_type"]))
    if settings.get("district"):
        sql += " AND district = ?"
        params.append(str(settings["district"]))
    if settings.get("category"):
        sql += " AND category = ?"
        params.append(str(settings["category"]))
    if settings.get("status"):
        sql += " AND status = ?"
        params.append(str(settings["status"]))
    if include_search and settings.get("q"):
        token = f"%{str(settings['q']).strip()}%"
        sql += " AND (entity_label LIKE ? OR details_json LIKE ? OR username LIKE ?)"
        params.extend([token, token, token])
    if settings.get("since"):
        sql += " AND created_at >= ?"
        params.append(str(settings["since"]))
    if settings.get("until"):
        sql += " AND created_at <= ?"
        params.append(str(settings["until"]))
    return sql, params


def _audit_search_values(event: dict[str, object]) -> tuple[object, ...]:
    return (
        event.get("entity_label"),
        event.get("username"),
        event.get("action"),
        event.get("entity_type"),
        event.get("district"),
        event.get("category"),
        event.get("status"),
        event.get("created_at"),
        json.dumps(event.get("details", {}), ensure_ascii=False),
    )


def _list_audit_log_fuzzy(filters: dict[str, object] | None = None) -> list[dict[str, object]]:
    settings = filters or {}
    filter_sql, params = _audit_log_filters_sql(settings, include_search=False)
    sql = f"SELECT * {filter_sql} ORDER BY created_at DESC"
    with db_cursor() as connection:
        rows = connection.execute(sql, params).fetchall()
    events = [_row_to_audit_event(row) for row in rows]
    search = str(settings.get("q", "") or "").strip()
    if not search:
        return events
    scored: list[tuple[float, dict[str, object]]] = []
    for event in events:
        matched, score = search_query_matches(search, _audit_search_values(event))
        if matched:
            scored.append((score, event))
    scored.sort(key=lambda entry: str(entry[1].get("entity_label", "")).casefold())
    scored.sort(key=lambda entry: str(entry[1].get("created_at", "")), reverse=True)
    scored.sort(key=lambda entry: entry[0], reverse=True)
    return [event for _, event in scored]


def count_audit_log(filters: dict[str, object] | None = None) -> int:
    settings = filters or {}
    if settings.get("q"):
        return len(_list_audit_log_fuzzy(settings))
    filter_sql, params = _audit_log_filters_sql(settings)
    sql = f"SELECT COUNT(*) {filter_sql}"
    with db_cursor() as connection:
        return int(connection.execute(sql, params).fetchone()[0])


def list_audit_log(
    filters: dict[str, object] | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[dict[str, object]]:
    settings = filters or {}
    if settings.get("q"):
        events = _list_audit_log_fuzzy(settings)
        safe_offset = max(0, int(offset))
        safe_limit = max(20, min(int(limit), 500))
        return events[safe_offset : safe_offset + safe_limit]
    filter_sql, params = _audit_log_filters_sql(settings)
    sql = f"SELECT * {filter_sql} ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params.extend([
        max(20, min(int(limit), 500)),
        max(0, int(offset)),
    ])

    with db_cursor() as connection:
        rows = connection.execute(sql, params).fetchall()
    return [_row_to_audit_event(row) for row in rows]


def _row_to_audit_event(row: sqlite3.Row) -> dict[str, object]:
    details = json.loads(row["details_json"] or "{}")
    return {
        "id": int(row["id"]),
        "created_at": row["created_at"],
        "admin_id": row["admin_id"],
        "username": row["username"],
        "action": row["action"],
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "entity_label": row["entity_label"],
        "district": row["district"],
        "category": row["category"],
        "status": row["status"],
        "ip_hash": row["ip_hash"],
        "user_agent": row["user_agent"],
        "details": details,
    }


def get_object_stats() -> dict[str, object]:
    with db_cursor() as connection:
        total = int(connection.execute("SELECT COUNT(*) FROM objects").fetchone()[0])
        by_category = {
            row["category"]: int(row["count"])
            for row in connection.execute(
                "SELECT category, COUNT(*) AS count FROM objects GROUP BY category ORDER BY category COLLATE NOCASE"
            ).fetchall()
        }
        by_status = {
            row["status"]: int(row["count"])
            for row in connection.execute(
                "SELECT status, COUNT(*) AS count FROM objects GROUP BY status ORDER BY status COLLATE NOCASE"
            ).fetchall()
        }
    return {"total": total, "by_category": by_category, "by_status": by_status}


def _is_project_photo(photo: object) -> bool:
    if not isinstance(photo, dict) or str(photo.get("type", "image")).strip().lower() != "image":
        return False
    source = str(photo.get("src", "") or "").strip()
    return bool(source) and not source.lower().startswith("/api/demo-photo/") and not DEMO_PHOTO_SOURCE_PATTERN.match(source)


def _has_project_photo(photos_json: object) -> bool:
    if isinstance(photos_json, list):
        photos = photos_json
    else:
        try:
            photos = json.loads(str(photos_json or "[]"))
        except (TypeError, ValueError):
            return False
    if not isinstance(photos, list):
        return False
    return any(map(_is_project_photo, photos))


def list_poll_project_candidates() -> list[dict[str, object]]:
    counted_methods = tuple(sorted(COUNTED_COORDINATE_METHODS))
    method_placeholders = ", ".join("?" for _ in counted_methods)
    with db_cursor() as connection:
        rows = connection.execute(
            f"""
            SELECT id, name, category, district, locality, year, photos_json
            FROM objects
            WHERE verification_status = 'verified'
              AND TRIM(source_name) != '' AND TRIM(source_date) != ''
              AND latitude IS NOT NULL AND longitude IS NOT NULL
              AND coordinate_method IN ({method_placeholders})
            ORDER BY name COLLATE NOCASE ASC, id ASC
            """,
            counted_methods,
        ).fetchall()
    return [
        {
            "db_id": int(row["id"]),
            "name": str(row["name"]),
            "category": str(row["category"]),
            "district": str(row["district"]),
            "locality": str(row["locality"]),
            "year": row["year"],
        }
        for row in rows
        if _has_project_photo(row["photos_json"])
    ]


def get_public_data_readiness() -> dict[str, object]:
    with db_cursor() as connection:
        total = int(connection.execute("SELECT COUNT(*) FROM objects").fetchone()[0])
        statuses = {
            str(row["verification_status"]): int(row["count"])
            for row in connection.execute(
                "SELECT verification_status, COUNT(*) AS count FROM objects GROUP BY verification_status"
            ).fetchall()
        }
        with_coordinates = int(connection.execute(
            "SELECT COUNT(*) FROM objects WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
        ).fetchone()[0])
        countable_methods = tuple(sorted(COUNTED_COORDINATE_METHODS))
        method_placeholders = ", ".join("?" for _ in countable_methods)
        verified_coordinate_rows = connection.execute(
            f"""
            SELECT photos_json FROM objects
            WHERE verification_status = 'verified'
              AND latitude IS NOT NULL AND longitude IS NOT NULL
              AND coordinate_method IN ({method_placeholders})
            """,
            countable_methods,
        ).fetchall()
        verified_with_coordinates = len(verified_coordinate_rows)
        verified_with_photos = sum(_has_project_photo(row["photos_json"]) for row in verified_coordinate_rows)
        locality_rows = connection.execute(
            f"""
            SELECT DISTINCT locality FROM objects
            WHERE verification_status = 'verified'
              AND latitude IS NOT NULL AND longitude IS NOT NULL
              AND coordinate_method IN ({method_placeholders})
              AND TRIM(locality) != ''
            """,
            countable_methods,
        ).fetchall()
        verified_locality_keys = set()
        for row in locality_rows:
            locality = str(row["locality"]).strip().casefold().replace("ё", "е")
            locality = re.sub(
                r"^(?:г(?:ород)?|пгт|рп|с(?:ело)?|п(?:ос[её]лок)?|д(?:еревня)?|ст(?:аница)?)[\s.,:-]+",
                "",
                locality,
            )
            key = re.sub(r"[^0-9a-zа-я]+", "", locality)
            if key:
                verified_locality_keys.add(key)
        verified_localities = len(verified_locality_keys)
        approximate_with_coordinates = int(connection.execute(
            """SELECT COUNT(*) FROM objects
               WHERE latitude IS NOT NULL AND longitude IS NOT NULL
                 AND coordinate_method = 'approximate'"""
        ).fetchone()[0])
        location_review_count = int(connection.execute(
            f"""SELECT COUNT(*) FROM objects
                WHERE verification_status != 'demo'
                  AND (latitude IS NULL OR longitude IS NULL
                       OR coordinate_method NOT IN ({method_placeholders}))""",
            countable_methods,
        ).fetchone()[0])
        category_count = int(connection.execute("SELECT COUNT(*) FROM categories").fetchone()[0])
    demo_count = statuses.get("demo", 0)
    verified_count = statuses.get("verified", 0)
    mode = "demo" if total and demo_count == total else (
        "verified" if total and verified_count == total else
        "mixed" if demo_count or verified_count else
        "unverified"
    )
    return {
        "total": total,
        "verified": verified_count,
        "unverified": statuses.get("unverified", 0),
        "demo": demo_count,
        "with_coordinates": with_coordinates,
        "verified_with_coordinates": verified_with_coordinates,
        "verified_with_photos": verified_with_photos,
        "verified_photo_missing": verified_with_coordinates - verified_with_photos,
        "approximate_with_coordinates": approximate_with_coordinates,
        "location_review_count": location_review_count,
        "verified_localities": verified_localities,
        "category_count": category_count,
        "registry_target": 500,
        "is_demo_only": bool(total and demo_count == total),
        "demo_hidden": not demo_data_enabled(),
        "mode": mode,
    }


def get_monitoring_snapshot(filters: dict[str, object] | None = None) -> dict[str, object]:
    settings = filters or {}
    audit_rows = list_audit_log(settings, limit=120)
    now = datetime.now(UTC)
    with db_cursor() as connection:
        total_objects = int(connection.execute("SELECT COUNT(*) FROM objects").fetchone()[0])
        feedback_totals_row = connection.execute(
            "SELECT COALESCE(SUM(likes), 0) AS likes, COALESCE(SUM(dislikes), 0) AS dislikes FROM objects"
        ).fetchone()
        updated_24h = int(
            connection.execute(
                "SELECT COUNT(*) FROM objects WHERE modified_at >= ?",
                ((now - timedelta(days=1)).isoformat(),),
            ).fetchone()[0]
        )
        updated_7d = int(
            connection.execute(
                "SELECT COUNT(*) FROM objects WHERE modified_at >= ?",
                ((now - timedelta(days=7)).isoformat(),),
            ).fetchone()[0]
        )
        audit_24h = int(
            connection.execute(
                "SELECT COUNT(*) FROM admin_audit_log WHERE created_at >= ?",
                ((now - timedelta(days=1)).isoformat(),),
            ).fetchone()[0]
        )
        votes_24h = int(
            connection.execute(
                """
                SELECT COUNT(*)
                FROM admin_audit_log
                WHERE created_at >= ? AND action = 'public_feedback_vote'
                """,
                ((now - timedelta(days=1)).isoformat(),),
            ).fetchone()[0]
        )
        districts = [
            {"district": row["district"], "count": int(row["count"])}
            for row in connection.execute(
                """
                SELECT district, COUNT(*) AS count
                FROM objects
                GROUP BY district
                ORDER BY count DESC, district COLLATE NOCASE ASC
                LIMIT 6
                """
            ).fetchall()
        ]
        admins = [
            {"username": row["username"], "count": int(row["count"])}
            for row in connection.execute(
                """
                SELECT username, COUNT(*) AS count
                FROM admin_audit_log
                WHERE username != 'public'
                GROUP BY username
                ORDER BY count DESC, username COLLATE NOCASE ASC
                LIMIT 6
                """
            ).fetchall()
        ]
        action_breakdown = [
            {"action": row["action"], "count": int(row["count"])}
            for row in connection.execute(
                """
                SELECT action, COUNT(*) AS count
                FROM admin_audit_log
                GROUP BY action
                ORDER BY count DESC, action ASC
                LIMIT 8
                """
            ).fetchall()
        ]

    return {
        "total_objects": total_objects,
        "updated_24h": updated_24h,
        "updated_7d": updated_7d,
        "audit_24h": audit_24h,
        "votes_24h": votes_24h,
        "feedback_totals": {
            "likes": int(feedback_totals_row["likes"] or 0),
            "dislikes": int(feedback_totals_row["dislikes"] or 0),
        },
        "stats": get_object_stats(),
        "top_districts": districts,
        "top_admins": admins,
        "action_breakdown": action_breakdown,
        "recent_events": audit_rows[:12],
        "audit_rows": audit_rows,
    }


def _find_existing_feedback_vote(
    connection: sqlite3.Connection,
    object_id: int,
    ip_hash: str,
    client_token_hash: str,
) -> sqlite3.Row | None:
    conditions: list[str] = []
    params: list[object] = [object_id]
    if ip_hash:
        conditions.append("ip_hash = ?")
        params.append(ip_hash)
    if client_token_hash:
        conditions.append("client_token_hash = ?")
        params.append(client_token_hash)
    if not conditions:
        return None
    where_clause = " OR ".join(conditions)
    return connection.execute(
        f"""
        SELECT vote
        FROM object_feedback_votes
        WHERE object_id = ? AND ({where_clause})
        ORDER BY id DESC
        LIMIT 1
        """,
        params,
    ).fetchone()


def _count_feedback_votes(
    connection: sqlite3.Connection,
    *,
    since: str,
    client_token_hash: str = "",
    ip_hash: str = "",
    user_agent_hash: str = "",
) -> int:
    if client_token_hash:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM object_feedback_votes
            WHERE client_token_hash = ? AND created_at >= ?
            """,
            (client_token_hash, since),
        ).fetchone()
        return int(row["total"] or 0)
    if ip_hash and user_agent_hash:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM object_feedback_votes
            WHERE ip_hash = ? AND user_agent_hash = ? AND created_at >= ?
            """,
            (ip_hash, user_agent_hash, since),
        ).fetchone()
        return int(row["total"] or 0)
    if ip_hash:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM object_feedback_votes
            WHERE ip_hash = ? AND created_at >= ?
            """,
            (ip_hash, since),
        ).fetchone()
        return int(row["total"] or 0)
    return 0


def _feedback_is_rate_limited(
    connection: sqlite3.Connection,
    *,
    ip_hash: str,
    client_token_hash: str,
    user_agent_hash: str,
) -> bool:
    now = datetime.now(UTC).replace(microsecond=0)
    burst_since = (now - timedelta(minutes=FEEDBACK_BURST_WINDOW_MINUTES)).isoformat()
    daily_since = (now - timedelta(hours=FEEDBACK_DAILY_WINDOW_HOURS)).isoformat()

    if client_token_hash:
        if _count_feedback_votes(connection, since=burst_since, client_token_hash=client_token_hash) >= FEEDBACK_BURST_LIMIT:
            return True
        if _count_feedback_votes(connection, since=daily_since, client_token_hash=client_token_hash) >= FEEDBACK_DAILY_LIMIT:
            return True

    if ip_hash:
        if _count_feedback_votes(connection, since=daily_since, ip_hash=ip_hash) >= 4 * FEEDBACK_DAILY_LIMIT:
            return True
        if _count_feedback_votes(
            connection,
            since=burst_since,
            ip_hash=ip_hash,
            user_agent_hash=user_agent_hash,
        ) >= FEEDBACK_BURST_LIMIT:
            return True
        if _count_feedback_votes(
            connection,
            since=daily_since,
            ip_hash=ip_hash,
            user_agent_hash=user_agent_hash,
        ) >= FEEDBACK_DAILY_LIMIT:
            return True
    return False


def get_public_object_feedback(
    object_id: int,
    ip_address: str | None = None,
    client_token: str | None = None,
) -> dict[str, object] | None:
    ip_hash = hash_feedback_ip(ip_address)
    client_token_hash = hash_feedback_client_token(client_token)
    with db_cursor() as connection:
        row = connection.execute(
            "SELECT likes, dislikes, verification_status, coordinate_method FROM objects WHERE id = ?",
            (object_id,),
        ).fetchone()
        if not row or (
            not demo_data_enabled()
            and (row["verification_status"] == "demo" or row["coordinate_method"] == "demo")
        ):
            return None
        existing_row = _find_existing_feedback_vote(connection, object_id, ip_hash, client_token_hash)
        existing_vote = str(existing_row["vote"]) if existing_row else None
    return {
        "likes": int(row["likes"] or 0),
        "dislikes": int(row["dislikes"] or 0),
        "can_vote": existing_vote is None,
        "user_vote": existing_vote,
    }


def add_object_feedback(
    object_id: int,
    vote: str,
    ip_address: str | None,
    *,
    client_token: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, dict[str, object]] | None:
    if vote not in {"like", "dislike"}:
        raise ValueError("vote must be 'like' or 'dislike'")
    ip_hash = hash_feedback_ip(ip_address)
    client_token_hash = hash_feedback_client_token(client_token)
    user_agent_hash = hash_feedback_user_agent(user_agent)
    if not ip_hash and not client_token_hash:
        raise ValueError("feedback source is required")
    stored_ip_hash = ip_hash or f"token:{client_token_hash}"

    with db_cursor(commit=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        object_row = connection.execute(
            "SELECT likes, dislikes, verification_status, coordinate_method FROM objects WHERE id = ?",
            (object_id,),
        ).fetchone()
        if not object_row or (
            not demo_data_enabled()
            and (object_row["verification_status"] == "demo" or object_row["coordinate_method"] == "demo")
        ):
            return None
        existing_vote = _find_existing_feedback_vote(connection, object_id, ip_hash, client_token_hash)
        if existing_vote:
            return (
                "already_voted",
                {
                    "likes": int(object_row["likes"] or 0),
                    "dislikes": int(object_row["dislikes"] or 0),
                    "can_vote": False,
                    "user_vote": str(existing_vote["vote"]),
                    "note": "Ваш голос уже учтен.",
                },
            )
        if _feedback_is_rate_limited(
            connection,
            ip_hash=ip_hash,
            client_token_hash=client_token_hash,
            user_agent_hash=user_agent_hash,
        ):
            return (
                "rate_limited",
                {
                    "likes": int(object_row["likes"] or 0),
                    "dislikes": int(object_row["dislikes"] or 0),
                    "can_vote": False,
                    "user_vote": None,
                    "note": "Слишком много голосов с вашего устройства. Попробуйте позже.",
                },
            )
        connection.execute(
            """
            INSERT INTO object_feedback_votes (object_id, ip_hash, client_token_hash, user_agent_hash, vote, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (object_id, stored_ip_hash, client_token_hash, user_agent_hash, vote, utc_now_iso()),
        )
        column = "likes" if vote == "like" else "dislikes"
        connection.execute(
            f"""
            UPDATE objects
            SET {column} = {column} + 1,
                modified_at = ?
            WHERE id = ?
            """,
            (utc_now_iso(), object_id),
        )
        refreshed = connection.execute(
            "SELECT likes, dislikes FROM objects WHERE id = ?",
            (object_id,),
        ).fetchone()
    return (
        "created",
        {
            "likes": int(refreshed["likes"] or 0),
            "dislikes": int(refreshed["dislikes"] or 0),
            "can_vote": False,
            "user_vote": vote,
            "note": "Ваш голос учтен.",
        },
    )


def sync_object_map_positions(items: list[dict[str, object]]) -> None:
    updates: list[tuple[object, object, int]] = []
    for item in items:
        object_id = int(item.get("db_id") or 0)
        if object_id <= 0:
            continue
        updates.append((item.get("map_x"), item.get("map_y"), object_id))
    if not updates:
        return
    with db_cursor(commit=True) as connection:
        connection.executemany(
            """
            UPDATE objects
            SET map_x = ?, map_y = ?
            WHERE id = ?
            """,
            updates,
        )


def diff_object_payload(before: dict[str, object], after: dict[str, object]) -> list[dict[str, object]]:
    tracked_fields = [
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
        "registry_id",
        "tags",
        "photos",
        "map_x",
        "map_y",
        "latitude",
        "longitude",
    ]
    changes: list[dict[str, object]] = []
    for field in tracked_fields:
        previous = before.get(field)
        current = after.get(field)
        if previous != current:
            changes.append({"field": field, "before": previous, "after": current})
    return changes
