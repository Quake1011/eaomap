from __future__ import annotations

import csv
import html
import re
import hashlib
import http.client
import io
import json
import mimetypes
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import fnmatch
from difflib import SequenceMatcher
from functools import wraps
from pathlib import Path, PurePosixPath

from flask import (
    Flask,
    Response,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from app.data_access import (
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
    list_public_object_summaries,
    log_audit_event,
    rename_category,
    sync_object_map_positions,
    update_object,
    verify_admin_credentials,
    runtime_database_label,
    uses_remote_service,
)
from app.osm_bundle import (
    get_map_bundle,
    get_map_bundle_json,
    resolve_approximate_object_position,
    resolve_single_object_coordinates,
)
from app.settings import (
    admin_secret,
    cors_allow_credentials,
    cors_allowed_origin_patterns,
    cors_allowed_origins,
    feature_enabled,
    npm_proxy_allowed_packages,
    npm_proxy_base_url,
    npm_proxy_cache_max_age,
    npm_proxy_retry_attempts,
    npm_proxy_retry_delay,
    npm_proxy_timeout,
    osm_search_cache_max_age,
    osm_search_country,
    osm_search_limit,
    osm_search_min_interval,
    osm_search_region,
    osm_search_retry_attempts,
    osm_search_retry_delay,
    osm_search_settlement_fuzzy_threshold,
    osm_search_timeout,
    osm_search_url,
    osm_tile_cache_max_age,
    osm_tile_max_z,
    osm_tile_retry_attempts,
    osm_tile_retry_delay,
    osm_tile_template,
    osm_tile_timeout,
    runtime_dev,
    service_host,
    service_port,
    service_public_url,
)
from generate_eao_svg import generate_snapshot, normalize_lookup_key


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
OSM_TILE_PROXY_TEMPLATE = osm_tile_template()
OSM_TILE_PROXY_MAX_Z = osm_tile_max_z()
OSM_TILE_CACHE_MAX_AGE = osm_tile_cache_max_age()
OSM_TILE_PROXY_TIMEOUT = osm_tile_timeout()
OSM_TILE_PROXY_RETRY_ATTEMPTS = osm_tile_retry_attempts()
OSM_TILE_PROXY_RETRY_DELAY = osm_tile_retry_delay()
NPM_PROXY_BASE_URL = npm_proxy_base_url()
NPM_PROXY_CACHE_DIR = ROOT_DIR / "cache" / "npm_proxy"
NPM_PROXY_CACHE_MAX_AGE = npm_proxy_cache_max_age()
NPM_PROXY_TIMEOUT = npm_proxy_timeout()
NPM_PROXY_RETRY_ATTEMPTS = npm_proxy_retry_attempts()
NPM_PROXY_RETRY_DELAY = npm_proxy_retry_delay()
NPM_PROXY_ALLOWED_PACKAGES = npm_proxy_allowed_packages()
OSM_ADDRESS_SEARCH_URL = osm_search_url()
OSM_ADDRESS_SEARCH_CACHE_DIR = ROOT_DIR / "cache" / "osm_address_search"
OSM_ADDRESS_SEARCH_CACHE_MAX_AGE = osm_search_cache_max_age()
OSM_ADDRESS_SEARCH_TIMEOUT = osm_search_timeout()
OSM_ADDRESS_SEARCH_RETRY_ATTEMPTS = osm_search_retry_attempts()
OSM_ADDRESS_SEARCH_RETRY_DELAY = osm_search_retry_delay()
OSM_ADDRESS_SEARCH_LIMIT = osm_search_limit()
OSM_ADDRESS_SEARCH_MIN_INTERVAL = osm_search_min_interval()
OSM_ADDRESS_SEARCH_REGION = osm_search_region()
OSM_ADDRESS_SEARCH_COUNTRY = osm_search_country()
OSM_ADDRESS_SETTLEMENT_FUZZY_THRESHOLD = osm_search_settlement_fuzzy_threshold()
OSM_ADDRESS_PLACE_PRIORITY = {
    "city": 4,
    "town": 3,
    "village": 2,
    "hamlet": 1,
    "locality": 1,
}
OSM_ADDRESS_LOCALITY_PREFIXES = {
    "г",
    "гор",
    "город",
    "пгт",
    "пос",
    "поселок",
    "с",
    "село",
    "д",
    "дер",
    "деревня",
}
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
    "approximate_address",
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
    return runtime_dev()


def normalize_public_url(value: object) -> str:
    return str(value or "").strip().rstrip("/")


def configured_frontend_public_url() -> str:
    return normalize_public_url(service_public_url("frontend"))


def configured_frontend_origins() -> set[str]:
    origins = {
        normalize_public_url(origin)
        for origin in cors_allowed_origins()
        if normalize_public_url(origin)
    }

    public_url = configured_frontend_public_url()
    if not public_url:
        return origins

    parsed = urllib.parse.urlsplit(public_url)
    if not parsed.scheme or not parsed.netloc:
        return origins

    origins.add(f"{parsed.scheme}://{parsed.netloc}")
    hostname = parsed.hostname or ""
    alternate_host = ""
    if hostname == "127.0.0.1":
        alternate_host = "localhost"
    elif hostname == "localhost":
        alternate_host = "127.0.0.1"

    if alternate_host:
        alternate_netloc = alternate_host
        if parsed.port:
            alternate_netloc = f"{alternate_host}:{parsed.port}"
        origins.add(f"{parsed.scheme}://{alternate_netloc}")

    return origins


def configured_frontend_origin_patterns() -> tuple[str, ...]:
    return tuple(pattern for pattern in cors_allowed_origin_patterns() if pattern)


def public_site_url() -> str:
    return configured_frontend_public_url()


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


def is_allowed_npm_proxy_resource(resource: str) -> bool:
    normalized = str(resource or "").strip().lstrip("/")
    if not normalized:
        return False
    return any(
        normalized == package_name or normalized.startswith(f"{package_name}/")
        for package_name in NPM_PROXY_ALLOWED_PACKAGES
    )


def npm_proxy_cache_path(resource: str) -> Path | None:
    normalized = str(resource or "").strip().lstrip("/")
    if not normalized:
        return None
    pure_path = PurePosixPath(normalized)
    if pure_path.is_absolute() or any(part in {"", ".", ".."} for part in pure_path.parts):
        return None
    digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()
    return NPM_PROXY_CACHE_DIR / digest[:2] / f"{digest}.cache"


def npm_proxy_content_type(resource: str, upstream_content_type: str | None = None) -> str:
    if upstream_content_type:
        return upstream_content_type
    normalized = str(resource or "").lower()
    if normalized.endswith("/+esm") or normalized.endswith(".js"):
        return "application/javascript; charset=utf-8"
    if normalized.endswith(".css"):
        return "text/css; charset=utf-8"
    if normalized.endswith(".json") or normalized.endswith(".map"):
        return "application/json; charset=utf-8"
    guessed_type, _ = mimetypes.guess_type(normalized)
    return guessed_type or "application/octet-stream"


_osm_address_search_lock = threading.Lock()
_osm_address_search_last_requested_at = 0.0
_osm_address_settlement_index: list[dict[str, object]] | None = None


def normalize_osm_search_text(value: str) -> str:
    normalized = str(value or "").strip().lower().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", " ", normalized).strip()


def tokenize_osm_search_text(value: str) -> list[str]:
    normalized = normalize_osm_search_text(value)
    return [token for token in normalized.split(" ") if token]


def build_osm_address_settlement_index() -> list[dict[str, object]]:
    global _osm_address_settlement_index
    if _osm_address_settlement_index is not None:
        return _osm_address_settlement_index

    bundle = get_map_bundle()
    settlements = bundle.get("settlements", []) if isinstance(bundle, dict) else []
    items: list[dict[str, object]] = []
    for settlement in settlements:
        if not isinstance(settlement, dict):
            continue
        name = str(settlement.get("name", "")).strip()
        normalized_key = normalize_lookup_key(str(settlement.get("normalized") or name))
        tokens = tokenize_osm_search_text(name)
        if not name or not normalized_key or not tokens:
            continue
        place = str(settlement.get("place", "")).strip().lower()
        items.append(
            {
                "name": name,
                "normalized_key": normalized_key,
                "tokens": tokens,
                "place": place,
                "priority": OSM_ADDRESS_PLACE_PRIORITY.get(place, 0),
            }
        )

    items.sort(
        key=lambda item: (
            -int(item["priority"]),
            -len(item["tokens"]),
            -len(str(item["normalized_key"])),
            str(item["name"]),
        )
    )
    _osm_address_settlement_index = items
    return items


def find_best_osm_settlement_match(value: str) -> dict[str, object] | None:
    query_tokens = tokenize_osm_search_text(value)
    if not query_tokens:
        return None

    best_match: dict[str, object] | None = None
    settlement_index = build_osm_address_settlement_index()
    for settlement in settlement_index:
        settlement_tokens = list(settlement["tokens"])
        if not settlement_tokens:
            continue
        min_window = max(1, len(settlement_tokens) - 1)
        max_window = min(len(query_tokens), len(settlement_tokens) + 2)
        for start in range(len(query_tokens)):
            for window_length in range(min_window, max_window + 1):
                end = start + window_length
                if end > len(query_tokens):
                    continue
                raw_window_tokens = query_tokens[start:end]
                cleaned_window_tokens = [
                    token for token in raw_window_tokens if token not in OSM_ADDRESS_LOCALITY_PREFIXES
                ]
                if not cleaned_window_tokens:
                    continue

                candidate_key = "".join(cleaned_window_tokens)
                exact_match = cleaned_window_tokens == settlement_tokens
                ratio = 1.0 if exact_match else SequenceMatcher(None, candidate_key, settlement["normalized_key"]).ratio()
                if not exact_match and ratio < OSM_ADDRESS_SETTLEMENT_FUZZY_THRESHOLD:
                    continue

                score = (
                    (2.0 if exact_match else ratio)
                    + float(settlement["priority"]) * 0.04
                    - abs(len(cleaned_window_tokens) - len(settlement_tokens)) * 0.02
                    - start * 0.003
                )
                candidate = {
                    "name": settlement["name"],
                    "normalized_key": settlement["normalized_key"],
                    "start": start,
                    "end": end,
                    "score": score,
                    "ratio": ratio,
                    "exact": exact_match,
                }
                if best_match is None or float(candidate["score"]) > float(best_match["score"]):
                    best_match = candidate
    return best_match


def strip_osm_locality_from_query(value: str, match: dict[str, object] | None) -> str:
    query_tokens = tokenize_osm_search_text(value)
    if not query_tokens or not match:
        return " ".join(query_tokens)

    start = int(match.get("start", -1))
    end = int(match.get("end", -1))
    if start < 0 or end <= start or end > len(query_tokens):
        return " ".join(query_tokens)

    remaining_tokens = query_tokens[:start] + query_tokens[end:]
    return " ".join(remaining_tokens).strip()


def resolve_osm_address_search_terms(
    approximate_address: str,
    locality: str = "",
) -> dict[str, str]:
    normalized_address = " ".join(str(approximate_address or "").strip().split())
    normalized_locality = " ".join(str(locality or "").strip().split())

    locality_match = find_best_osm_settlement_match(normalized_locality) if normalized_locality else None
    address_match = find_best_osm_settlement_match(normalized_address) if normalized_address else None

    resolved_locality = locality_match["name"] if locality_match else normalized_locality
    resolved_address = normalized_address

    if address_match:
        should_strip_locality = (
            not normalized_locality
            or not resolved_locality
            or normalize_lookup_key(resolved_locality) == str(address_match["normalized_key"])
            or (
                locality_match is not None
                and str(locality_match["normalized_key"]) == str(address_match["normalized_key"])
            )
        )
        if should_strip_locality:
            resolved_locality = resolved_locality or str(address_match["name"])
            resolved_address = strip_osm_locality_from_query(normalized_address, address_match)

    if normalized_locality and not resolved_locality:
        resolved_locality = normalized_locality

    resolved_address = " ".join(str(resolved_address or "").strip().split())
    resolved_locality = " ".join(str(resolved_locality or "").strip().split())
    return {
        "address": resolved_address,
        "locality": resolved_locality,
    }


def compose_osm_address_queries(
    address: str,
    locality: str = "",
    district: str = "",
) -> list[str]:
    normalized_address = " ".join(str(address or "").strip().split())
    normalized_locality = " ".join(str(locality or "").strip().split())
    normalized_district = " ".join(str(district or "").strip().split())
    queries: list[str] = []
    seen_queries: set[str] = set()

    def add_query(*parts: str) -> None:
        query_parts: list[str] = []
        seen_parts: set[str] = set()
        for raw_part in parts:
            part = " ".join(str(raw_part or "").strip().split())
            if not part:
                continue
            normalized_part = part.casefold()
            if normalized_part in seen_parts:
                continue
            seen_parts.add(normalized_part)
            query_parts.append(part)
        if not query_parts:
            return
        query = ", ".join(query_parts)
        normalized_query = query.casefold()
        if normalized_query in seen_queries:
            return
        seen_queries.add(normalized_query)
        queries.append(query)

    if normalized_address and normalized_locality:
        add_query(
            normalized_locality,
            normalized_address,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(
            normalized_address,
            normalized_locality,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(normalized_locality, normalized_address, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)
        add_query(normalized_address, normalized_locality, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)
    elif normalized_address:
        add_query(
            normalized_address,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(normalized_address, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)
    elif normalized_locality:
        add_query(
            normalized_locality,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(normalized_locality, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)

    return queries


def build_osm_address_queries(
    approximate_address: str,
    locality: str = "",
    district: str = "",
) -> list[str]:
    queries: list[str] = []
    seen_queries: set[str] = set()
    resolved_terms = resolve_osm_address_search_terms(approximate_address, locality=locality)
    normalized_address = resolved_terms["address"]
    normalized_locality = resolved_terms["locality"]
    normalized_district = " ".join(str(district or "").strip().split())

    for query in compose_osm_address_queries(
        normalized_address,
        locality=normalized_locality,
        district=normalized_district,
    ):
        normalized_query = query.casefold()
        if normalized_query in seen_queries:
            continue
        seen_queries.add(normalized_query)
        queries.append(query)

    for query in compose_osm_address_queries(
        approximate_address,
        locality=locality,
        district=normalized_district,
    ):
        normalized_query = query.casefold()
        if normalized_query in seen_queries:
            continue
        seen_queries.add(normalized_query)
        queries.append(query)

    return queries


def build_osm_address_query(
    approximate_address: str,
    locality: str = "",
    district: str = "",
) -> str:
    queries = build_osm_address_queries(approximate_address, locality=locality, district=district)
    return queries[0] if queries else ""


def build_osm_address_search_requests(
    approximate_address: str,
    locality: str = "",
    district: str = "",
) -> list[dict[str, str]]:
    resolved_terms = resolve_osm_address_search_terms(approximate_address, locality=locality)
    normalized_address = resolved_terms["address"]
    normalized_locality = resolved_terms["locality"]
    normalized_district = " ".join(str(district or "").strip().split())
    requests: list[dict[str, str]] = []
    seen: set[str] = set()

    def add_request(params: dict[str, str]) -> None:
        filtered = {key: value for key, value in params.items() if value}
        if not filtered:
            return
        key = json.dumps(filtered, ensure_ascii=False, sort_keys=True)
        if key in seen:
            return
        seen.add(key)
        requests.append(filtered)

    if normalized_address and normalized_locality:
        add_request(
            {
                "street": normalized_address,
                "city": normalized_locality,
                "county": normalized_district,
                "state": OSM_ADDRESS_SEARCH_REGION,
                "country": OSM_ADDRESS_SEARCH_COUNTRY,
            }
        )
        if normalized_district:
            add_request(
                {
                    "street": normalized_address,
                    "city": normalized_locality,
                    "state_district": normalized_district,
                    "state": OSM_ADDRESS_SEARCH_REGION,
                    "country": OSM_ADDRESS_SEARCH_COUNTRY,
                }
            )
    elif normalized_locality:
        add_request(
            {
                "city": normalized_locality,
                "county": normalized_district,
                "state": OSM_ADDRESS_SEARCH_REGION,
                "country": OSM_ADDRESS_SEARCH_COUNTRY,
            }
        )
        if normalized_district:
            add_request(
                {
                    "city": normalized_locality,
                    "state_district": normalized_district,
                    "state": OSM_ADDRESS_SEARCH_REGION,
                    "country": OSM_ADDRESS_SEARCH_COUNTRY,
                }
            )

    for query in build_osm_address_queries(
        approximate_address,
        locality=locality,
        district=district,
    ):
        add_request({"q": query})

    return requests


def describe_osm_address_search_request(search_params: dict[str, str]) -> str:
    if search_params.get("q"):
        return str(search_params["q"])
    parts = [
        str(search_params.get("street", "")).strip(),
        str(search_params.get("city", "")).strip(),
        str(search_params.get("county", "")).strip() or str(search_params.get("state_district", "")).strip(),
        str(search_params.get("state", "")).strip(),
        str(search_params.get("country", "")).strip(),
    ]
    return ", ".join(part for part in parts if part)


def osm_address_search_cache_path(search_params: dict[str, str]) -> Path:
    cache_key = json.dumps(search_params, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()
    return OSM_ADDRESS_SEARCH_CACHE_DIR / digest[:2] / f"{digest}.json"


def detect_osm_result_locality(address: dict[str, object]) -> str:
    for key in ("city", "town", "village", "hamlet", "municipality", "suburb", "quarter"):
        value = str(address.get(key, "")).strip()
        if value:
            return value
    return ""


def detect_osm_result_district(address: dict[str, object], display_name: str, fallback: str = "") -> str:
    haystacks = [
        str(address.get("county", "")).strip(),
        str(address.get("city_district", "")).strip(),
        str(address.get("municipality", "")).strip(),
        str(display_name or "").strip(),
    ]
    for district_name in DISTRICTS:
        normalized_district = district_name.casefold()
        for haystack in haystacks:
            normalized_haystack = haystack.casefold()
            if normalized_haystack and (
                normalized_district in normalized_haystack or normalized_haystack in normalized_district
            ):
                return district_name
    return fallback


def build_osm_result_address_line(address: dict[str, object], display_name: str) -> str:
    road = str(address.get("road", "")).strip()
    house_number = str(address.get("house_number", "")).strip()
    pedestrian = str(address.get("pedestrian", "")).strip()
    square = str(address.get("square", "")).strip()
    place = road or pedestrian or square
    if place and house_number:
        return f"{place}, {house_number}"
    if place:
        return place
    display_parts = [part.strip() for part in str(display_name or "").split(",") if part.strip()]
    return ", ".join(display_parts[:2]) if display_parts else ""


def score_osm_text_match(expected: str, candidate: str) -> float:
    expected_key = normalize_lookup_key(expected)
    candidate_key = normalize_lookup_key(candidate)
    if not expected_key or not candidate_key:
        return 0.0
    if expected_key == candidate_key:
        return 1.0
    if expected_key in candidate_key or candidate_key in expected_key:
        return 0.92
    return SequenceMatcher(None, expected_key, candidate_key).ratio()


def rank_osm_address_results(
    results: list[dict[str, object]],
    *,
    expected_address: str = "",
    expected_locality: str = "",
    expected_district: str = "",
) -> list[dict[str, object]]:
    if not results:
        return []

    scored_results: list[tuple[float, dict[str, object]]] = []
    for item in results:
        address = item.get("address") if isinstance(item.get("address"), dict) else {}
        display_name = str(item.get("display_name", "")).strip()
        locality = detect_osm_result_locality(address)
        district = detect_osm_result_district(address, display_name, fallback="")
        address_line = build_osm_result_address_line(address, display_name)
        score = 0.0
        if expected_address:
            score += score_osm_text_match(expected_address, address_line or display_name) * 4.0
        if expected_locality:
            score += score_osm_text_match(expected_locality, locality or display_name) * 3.0
        if expected_district:
            score += score_osm_text_match(expected_district, district or display_name) * 1.5
        scored_results.append((score, item))

    scored_results.sort(
        key=lambda pair: (
            -pair[0],
            str(pair[1].get("display_name", "")),
        )
    )
    return [item for _, item in scored_results]


def load_cached_osm_address_results(search_params: dict[str, str]) -> list[dict[str, object]] | None:
    cache_path = osm_address_search_cache_path(search_params)
    if not cache_path.exists():
        return None
    age = time.time() - cache_path.stat().st_mtime
    if age > OSM_ADDRESS_SEARCH_CACHE_MAX_AGE:
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, list) else None


def save_cached_osm_address_results(search_params: dict[str, str], results: list[dict[str, object]]) -> None:
    cache_path = osm_address_search_cache_path(search_params)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")


def fetch_osm_address_results(search_params: dict[str, str]) -> list[dict[str, object]]:
    cached_results = load_cached_osm_address_results(search_params)
    if cached_results is not None:
        return cached_results

    bounds = list(get_map_bundle().get("bounds", []))
    if len(bounds) != 4:
        raise RuntimeError("map_bounds_unavailable")
    min_lon, min_lat, max_lon, max_lat = bounds
    params = {
        "format": "jsonv2",
        "limit": str(OSM_ADDRESS_SEARCH_LIMIT),
        "addressdetails": "1",
        "countrycodes": "ru",
        "viewbox": f"{min_lon},{max_lat},{max_lon},{min_lat}",
        "bounded": "1",
        "accept-language": "ru",
    }
    params.update(search_params)
    upstream_url = f"{OSM_ADDRESS_SEARCH_URL}?{urllib.parse.urlencode(params)}"
    upstream_request = urllib.request.Request(
        upstream_url,
        headers={
            "User-Agent": f"EAOMapAddressSearch/1.0 (+{request.host_url.rstrip('/')})",
            "Accept": "application/json",
            "Accept-Language": "ru",
            "Connection": "close",
        },
    )

    for attempt in range(1, OSM_ADDRESS_SEARCH_RETRY_ATTEMPTS + 1):
        try:
            global _osm_address_search_last_requested_at
            with _osm_address_search_lock:
                wait_seconds = OSM_ADDRESS_SEARCH_MIN_INTERVAL - (
                    time.monotonic() - _osm_address_search_last_requested_at
                )
                if wait_seconds > 0:
                    time.sleep(wait_seconds)
                _osm_address_search_last_requested_at = time.monotonic()

            with urllib.request.urlopen(upstream_request, timeout=OSM_ADDRESS_SEARCH_TIMEOUT) as upstream_response:
                payload = json.loads(upstream_response.read().decode("utf-8"))
                results = payload if isinstance(payload, list) else []
                save_cached_osm_address_results(search_params, results)
                return results
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionResetError, http.client.HTTPException) as exc:
            if attempt < OSM_ADDRESS_SEARCH_RETRY_ATTEMPTS:
                time.sleep(OSM_ADDRESS_SEARCH_RETRY_DELAY * attempt)
                continue
            raise RuntimeError("osm_address_search_failed") from exc


def format_osm_address_result(
    item: dict[str, object],
    *,
    fallback_district: str = "",
) -> dict[str, object] | None:
    try:
        latitude = float(item.get("lat") or 0.0)
        longitude = float(item.get("lon") or 0.0)
    except (TypeError, ValueError):
        return None

    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None

    address = item.get("address") if isinstance(item.get("address"), dict) else {}
    display_name = str(item.get("display_name", "")).strip()
    locality = detect_osm_result_locality(address)
    district = detect_osm_result_district(address, display_name, fallback=fallback_district)
    address_line = build_osm_result_address_line(address, display_name)
    if address_line and locality and locality.casefold() not in address_line.casefold():
        display_value = f"{address_line}, {locality}"
    else:
        display_value = address_line or locality or display_name
    title = display_value or display_name or "Адрес из OSM"

    return {
        "source": "osm",
        "title": title,
        "displayValue": display_value or title,
        "approximateAddress": address_line or display_value or title,
        "meta": display_name or title,
        "badge": "OSM",
        "latitude": latitude,
        "longitude": longitude,
        "locality": locality,
        "district": district,
        "hint": f"Точная точка взята из OSM: «{title}».",
    }


def create_app() -> Flask:
    dev_mode = is_dev_mode()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = admin_secret()
    app.config.update(
        TEMPLATES_AUTO_RELOAD=dev_mode,
        SEND_FILE_MAX_AGE_DEFAULT=0 if dev_mode else None,
    )
    app.jinja_env.auto_reload = dev_mode
    app.json.ensure_ascii = False
    app.json.compact = True
    app.json.sort_keys = False
    initialize_database()

    frontend_origins = configured_frontend_origins()
    frontend_origin_patterns = configured_frontend_origin_patterns()
    allow_cors_credentials = cors_allow_credentials()

    def is_public_cross_service_route(path: str) -> bool:
        return (
            path == "/eao_snapshot.svg"
            or path.startswith("/api/public/")
            or path.startswith("/api/objects/")
            or path.startswith("/api/map-tiles/")
            or path.startswith("/api/demo-photo/")
            or path.startswith("/npm/")
        )

    def cors_origin_for_request() -> str | None:
        origin = str(request.headers.get("Origin", "") or "").strip().rstrip("/")
        if not origin:
            return None
        if origin in frontend_origins:
            return origin
        if any(fnmatch.fnmatch(origin, pattern) for pattern in frontend_origin_patterns):
            return origin
        return None

    @app.before_request
    def handle_public_cors_preflight() -> object | None:
        if request.method != "OPTIONS" or not is_public_cross_service_route(request.path):
            return None
        response = Response(status=204)
        origin = cors_origin_for_request()
        if origin:
            response.headers["Access-Control-Allow-Origin"] = origin
            if allow_cors_credentials:
                response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Access-Control-Allow-Headers"] = "Accept, Content-Type"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Vary"] = "Origin"
        return response

    @app.before_request
    def guard_disabled_feature_routes() -> object | None:
        if not feature_enabled("admin", True) and (
            request.path.startswith("/admin") or request.path.startswith("/api/admin/")
        ):
            return Response(status=404)
        return None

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
            "database_path": runtime_database_label(),
            "public_frontend_url": public_site_url(),
            "update_query": update_query,
            "translate_audit_action": translate_audit_action,
            "translate_audit_entity_type": translate_audit_entity_type,
            "translate_audit_actor": translate_audit_actor,
            "translate_audit_details": translate_audit_detail_value,
            "format_audit_details": format_audit_details,
        }

    @app.after_request
    def disable_cache_in_dev(response):
        if is_public_cross_service_route(request.path):
            origin = cors_origin_for_request()
            if origin:
                response.headers["Access-Control-Allow-Origin"] = origin
                if allow_cors_credentials:
                    response.headers["Access-Control-Allow-Credentials"] = "true"
                response.headers["Access-Control-Allow-Headers"] = "Accept, Content-Type"
                response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
                response.headers["Vary"] = "Origin"
        if (
            not dev_mode
            or request.method != "GET"
            or request.endpoint in {
                "osm_tile_proxy",
                "npm_asset_proxy",
                "demo_photo_asset",
                "public_objects",
                "public_map_bundle",
            }
        ):
            return response
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.get("/")
    def index() -> object:
        return render_template(
            "public/index.html",
            api_base_url="",
            asset_base_url="",
        )

    @app.get("/favicon.ico")
    def favicon() -> object:
        return Response(status=204)

    @app.get("/health")
    def health() -> object:
        return jsonify({
            "status": "ok",
            "service": "backend",
            "database": runtime_database_label(),
            "frontend": public_site_url(),
        })

    @app.get("/npm/<path:resource>")
    def npm_asset_proxy(resource: str) -> object:
        if not feature_enabled("npm_proxy", True):
            return Response(status=404)
        if not is_allowed_npm_proxy_resource(resource):
            return Response(status=404)

        cache_path = npm_proxy_cache_path(resource)
        if cache_path is None:
            return Response(status=404)

        if cache_path.exists():
            response = Response(cache_path.read_bytes())
            response.headers["Content-Type"] = npm_proxy_content_type(resource)
            response.headers["Cache-Control"] = f"public, max-age={NPM_PROXY_CACHE_MAX_AGE}, immutable"
            return response

        upstream_url = f"{NPM_PROXY_BASE_URL}{resource.lstrip('/')}"
        upstream_request = urllib.request.Request(
            upstream_url,
            headers={
                "User-Agent": f"EAOMapAssetProxy/1.0 (+{request.host_url.rstrip('/')})",
                "Accept": "text/css,application/javascript,text/javascript,*/*;q=0.8",
                "Connection": "close",
            },
        )

        for attempt in range(1, NPM_PROXY_RETRY_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(upstream_request, timeout=NPM_PROXY_TIMEOUT) as upstream_response:
                    payload = upstream_response.read()
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_bytes(payload)
                    response = Response(payload)
                    response.headers["Content-Type"] = npm_proxy_content_type(
                        resource,
                        upstream_response.headers.get("Content-Type"),
                    )
                    response.headers["Cache-Control"] = upstream_response.headers.get(
                        "Cache-Control",
                        f"public, max-age={NPM_PROXY_CACHE_MAX_AGE}, immutable",
                    )
                    return response
            except urllib.error.HTTPError as exc:
                return Response(status=exc.code if exc.code == 404 else 502)
            except (
                urllib.error.URLError,
                TimeoutError,
                ConnectionResetError,
                http.client.HTTPException,
            ) as exc:
                if attempt < NPM_PROXY_RETRY_ATTEMPTS:
                    time.sleep(NPM_PROXY_RETRY_DELAY * attempt)
                    continue
                current_app.logger.warning(
                    "NPM asset proxy failed for %s after %s attempts: %s",
                    upstream_url,
                    attempt,
                    exc,
                )
                return Response(status=502)

    @app.get("/api/map-tiles/osm/<int:z>/<int:x>/<int:y>.png")
    def osm_tile_proxy(z: int, x: int, y: int) -> object:
        if not feature_enabled("tile_proxy", True):
            return Response(status=404)
        if z < 0 or z > OSM_TILE_PROXY_MAX_Z:
            return Response(status=404)

        tile_count = 1 << z
        if y < 0 or y >= tile_count:
            return Response(status=404)

        x = x % tile_count
        upstream_url = OSM_TILE_PROXY_TEMPLATE.format(z=z, x=x, y=y)
        upstream_request = urllib.request.Request(
            upstream_url,
            headers={
                "User-Agent": f"EAOMapTileProxy/1.0 (+{request.host_url.rstrip('/')})",
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                "Connection": "close",
            },
        )

        transient_errors = (
            urllib.error.URLError,
            TimeoutError,
            ConnectionResetError,
            http.client.HTTPException,
        )

        for attempt in range(1, OSM_TILE_PROXY_RETRY_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(upstream_request, timeout=OSM_TILE_PROXY_TIMEOUT) as upstream_response:
                    response = Response(
                        upstream_response.read(),
                        mimetype=upstream_response.headers.get_content_type() or "image/png",
                    )
                    response.headers["Cache-Control"] = upstream_response.headers.get(
                        "Cache-Control",
                        f"public, max-age={OSM_TILE_CACHE_MAX_AGE}",
                    )
                    for header_name in ("ETag", "Last-Modified", "Expires"):
                        header_value = upstream_response.headers.get(header_name)
                        if header_value:
                            response.headers[header_name] = header_value
                    return response
            except urllib.error.HTTPError as exc:
                return Response(status=exc.code if exc.code == 404 else 502)
            except transient_errors as exc:
                if attempt < OSM_TILE_PROXY_RETRY_ATTEMPTS:
                    time.sleep(OSM_TILE_PROXY_RETRY_DELAY * attempt)
                    continue
                current_app.logger.warning(
                    "OSM tile proxy failed for %s after %s attempts: %s",
                    upstream_url,
                    attempt,
                    exc,
                )
                return Response(status=502)

    @app.get("/eao_snapshot.svg")
    def map_snapshot() -> object:
        if not feature_enabled("map_snapshot", True):
            return Response(status=404)
        ensure_map_snapshot()
        return send_file(SVG_PATH, mimetype="image/svg+xml", max_age=0)

    @app.get("/api/demo-photo/<path:photo_key>.svg")
    def demo_photo_asset(photo_key: str) -> object:
        if not feature_enabled("demo_photo_proxy", True):
            return Response(status=404)
        normalized_key = str(photo_key or "").strip().replace("\\", "/").strip("/")
        if not normalized_key:
            return Response(status=404)

        digest = hashlib.sha1(normalized_key.encode("utf-8")).hexdigest()
        accent = f"#{digest[:6]}"
        accent_soft = f"#{digest[6:12]}"
        accent_warm = f"#{digest[12:18]}"
        safe_label = html.escape(normalized_key.replace("-", " ").upper()[:48])
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 860" role="img" aria-label="Демо-фото объекта">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{accent}"/>
      <stop offset="55%" stop-color="{accent_soft}"/>
      <stop offset="100%" stop-color="{accent_warm}"/>
    </linearGradient>
    <pattern id="grid" width="72" height="72" patternUnits="userSpaceOnUse">
      <path d="M72 0H0V72" fill="none" stroke="rgba(255,255,255,0.12)" stroke-width="1"/>
    </pattern>
  </defs>
  <rect width="1280" height="860" fill="url(#bg)"/>
  <rect width="1280" height="860" fill="url(#grid)"/>
  <circle cx="214" cy="180" r="140" fill="rgba(255,255,255,0.10)"/>
  <circle cx="1080" cy="148" r="168" fill="rgba(255,255,255,0.08)"/>
  <circle cx="1120" cy="700" r="216" fill="rgba(255,255,255,0.10)"/>
  <path d="M0 640C160 560 280 574 420 628C560 682 690 726 850 680C1010 634 1120 560 1280 590V860H0Z" fill="rgba(255,255,255,0.16)"/>
  <rect x="68" y="68" width="1144" height="724" rx="34" fill="rgba(9,18,27,0.18)" stroke="rgba(255,255,255,0.28)"/>
  <text x="104" y="160" fill="white" font-size="42" font-weight="700" font-family="'Segoe UI', Tahoma, sans-serif">EAO MAP</text>
  <text x="104" y="220" fill="rgba(255,255,255,0.92)" font-size="76" font-weight="800" font-family="'Segoe UI', Tahoma, sans-serif">Демо-фото объекта</text>
  <text x="104" y="288" fill="rgba(255,255,255,0.82)" font-size="28" font-weight="500" font-family="'Segoe UI', Tahoma, sans-serif">Локальная заглушка без внешних CDN и фотосервисов</text>
  <text x="104" y="740" fill="rgba(255,255,255,0.74)" font-size="24" font-weight="600" font-family="'Segoe UI', Tahoma, sans-serif">{safe_label}</text>
</svg>"""
        response = Response(svg, mimetype="image/svg+xml")
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    @app.get("/api/public/objects")
    def public_objects() -> object:
        response = jsonify({
            "objects": list_public_object_summaries(),
            "categories": list_categories(),
        })
        response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=120"
        return response

    @app.get("/api/public/map")
    def public_map_bundle() -> object:
        response = Response(get_map_bundle_json(), mimetype="application/json")
        response.headers["Cache-Control"] = "public, max-age=3600, stale-while-revalidate=86400"
        return response

    @app.get("/api/public/objects/<int:object_id>")
    def public_object_detail(object_id: int) -> object:
        feedback_client_token, created_client_token = ensure_feedback_client_token()
        detail = get_object(object_id, with_frontend_id=True)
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

    @app.post("/api/admin/object-location/approximate")
    def admin_object_location_approximate() -> object:
        if not current_admin():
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

    @app.post("/api/admin/object-location/search")
    def admin_object_location_search() -> object:
        if not current_admin():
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
    dependency_paths = [*SVG_SOURCE_FILES]
    if not uses_remote_service():
        dependency_paths.insert(0, DATABASE_PATH)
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
            "approximate_address": item.get("approximate_address", ""),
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
    approximate_address = field_value("approximate_address")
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
        "approximate_address": approximate_address,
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
        "approximate_address": "",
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
    if item.get("latitude") is None or item.get("longitude") is None:
        item = resolve_single_object_coordinates(item) or item
    state = blank_object_form_state()
    state.update(
        {
            "db_id": item.get("db_id"),
            "name": item.get("name", ""),
            "category": item.get("category", state["category"]),
            "district": item.get("district", DISTRICTS[0]),
            "locality": item.get("locality", ""),
            "approximate_address": item.get("approximate_address", ""),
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
            "approximate_address": str(form.get("approximate_address", "")).strip(),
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
    port = int(os.environ.get("PORT", str(service_port("backend"))))
    dev_mode = is_dev_mode()
    app.run(
        host=service_host("backend"),
        port=port,
        debug=dev_mode,
        use_reloader=dev_mode,
    )


if __name__ == "__main__":
    main()
