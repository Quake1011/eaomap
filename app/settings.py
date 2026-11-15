from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any


ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT_DIR / "config" / "application.toml"


def _load_config() -> dict[str, Any]:
    raw_path = str(os.environ.get("EAO_CONFIG_FILE", "") or "").strip()
    config_path = Path(raw_path) if raw_path else DEFAULT_CONFIG_PATH
    if not config_path.is_absolute():
        config_path = ROOT_DIR / config_path
    if not config_path.exists():
        return {}
    with config_path.open("rb") as file:
        payload = tomllib.load(file)
    return payload if isinstance(payload, dict) else {}


CONFIG = _load_config()


def _get(*keys: str, default: Any = None) -> Any:
    node: Any = CONFIG
    for key in keys:
        if not isinstance(node, dict) or key not in node:
            return default
        node = node[key]
    return node


def _env_str(name: str, default: str) -> str:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip()


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


def _normalize_url(value: Any) -> str:
    return str(value or "").strip().rstrip("/")


def config_file_path() -> Path:
    raw_path = str(os.environ.get("EAO_CONFIG_FILE", "") or "").strip()
    if raw_path:
        path = Path(raw_path)
        return path if path.is_absolute() else ROOT_DIR / path
    return DEFAULT_CONFIG_PATH


def runtime_dev() -> bool:
    default = bool(_get("runtime", "dev", default=True))
    if "EAO_DEV" in os.environ:
        return _env_bool("EAO_DEV", default)
    if "FLASK_DEBUG" in os.environ:
        return _env_bool("FLASK_DEBUG", default)
    return default


def demo_data_enabled() -> bool:
    """Enable seeded and public demo records in development, with an explicit production opt-in."""
    return _env_bool("EAO_DEMO_DATA_ENABLED", runtime_dev())


def service_enabled(name: str) -> bool:
    env_name = f"EAO_{name.upper()}_ENABLED"
    default = bool(_get("services", name, "enabled", default=True))
    return _env_bool(env_name, default)


def service_host(name: str) -> str:
    default = str(_get("services", name, "host", default="127.0.0.1"))
    return _env_str(f"{name.upper()}_HOST", default)


def service_port(name: str) -> int:
    env_map = {
        "frontend": "FRONTEND_PORT",
        "backend": "BACKEND_PORT",
        "db": "DB_PORT",
    }
    default = int(_get("services", name, "port", default=8000))
    return _env_int(env_map.get(name, f"{name.upper()}_PORT"), default)


def service_threads(name: str) -> int:
    default = int(_get("services", name, "threads", default=16 if name != "db" else 8))
    return max(1, min(128, _env_int(f"{name.upper()}_THREADS", default)))


def service_public_url(name: str) -> str:
    env_map = {
        "frontend": "EAO_FRONTEND_PUBLIC_URL",
        "backend": "EAO_BACKEND_PUBLIC_URL",
        "db": "EAO_DB_SERVICE_URL",
    }
    default = _normalize_url(_get("services", name, "public_url", default=""))
    if not default:
        default = _normalize_url(f"http://{service_host(name)}:{service_port(name)}")
    return _normalize_url(_env_str(env_map.get(name, f"EAO_{name.upper()}_PUBLIC_URL"), default))


def admin_secret() -> str:
    default = str(_get("security", "admin_secret", default="eao-admin-dev-secret"))
    return _env_str("EAO_ADMIN_SECRET", default)


def internal_token() -> str:
    default = str(_get("security", "internal_token", default=""))
    return _env_str("EAO_INTERNAL_TOKEN", default)


def database_path() -> Path:
    default = str(_get("paths", "database", default="data/eao_map.db"))
    raw = _env_str("EAO_DATABASE_PATH", default)
    path = Path(raw)
    return path if path.is_absolute() else ROOT_DIR / path


def categories() -> list[str]:
    values = _get("domain", "categories", default=[])
    return [str(item) for item in values] if isinstance(values, list) else []


def statuses() -> list[str]:
    values = _get("domain", "statuses", default=[])
    return [str(item) for item in values] if isinstance(values, list) else []


def districts() -> list[str]:
    values = _get("domain", "districts", default=[])
    return [str(item) for item in values] if isinstance(values, list) else []


def demo_object_target() -> int:
    return _env_int("EAO_DEMO_OBJECT_TARGET", int(_get("domain", "demo_object_target", default=540)))


def default_admin_username() -> str:
    return _env_str("EAO_ADMIN_USERNAME", str(_get("security", "default_admin_username", default="admin")))


def default_admin_password() -> str:
    return _env_str("EAO_ADMIN_PASSWORD", str(_get("security", "default_admin_password", default="admin12345")))


def editor_password() -> str:
    return _env_str("EAO_EDITOR_PASSWORD", str(_get("security", "editor_password", default="editor12345")))


def monitor_password() -> str:
    return _env_str("EAO_MONITOR_PASSWORD", str(_get("security", "monitor_password", default="monitor12345")))


def validate_runtime_security() -> None:
    if runtime_dev():
        return
    issues: list[str] = []
    secret = admin_secret()
    passwords = (default_admin_password(), editor_password(), monitor_password())
    if secret == "eao-admin-dev-secret" or len(secret) < 32:
        issues.append("EAO_ADMIN_SECRET must be a unique secret with at least 32 characters")
    for name, value, development_value in zip(
        ("EAO_ADMIN_PASSWORD", "EAO_EDITOR_PASSWORD", "EAO_MONITOR_PASSWORD"),
        passwords,
        ("admin12345", "editor12345", "monitor12345"),
    ):
        if value == development_value or len(value) < 12:
            issues.append(f"{name} must be replaced with a unique password of at least 12 characters")
    if len(set(passwords)) != len(passwords):
        issues.append("EAO_ADMIN_PASSWORD, EAO_EDITOR_PASSWORD, and EAO_MONITOR_PASSWORD must differ")
    if service_enabled("db") and feature_enabled("db_service", True) and len(internal_token()) < 32:
        issues.append("EAO_INTERNAL_TOKEN must have at least 32 characters when the DB service is enabled")
    if issues:
        raise RuntimeError("production_security_not_configured: " + "; ".join(issues))


def feature_enabled(name: str, default: bool = True) -> bool:
    env_name = f"EAO_FEATURE_{name.upper()}"
    configured = bool(_get("features", name, default=default))
    return _env_bool(env_name, configured)


def cors_allowed_origins() -> tuple[str, ...]:
    values = _get("cors", "allowed_origins", default=[])
    if not isinstance(values, list):
        return ()
    return tuple(_normalize_url(item) for item in values if str(item or "").strip())


def cors_allowed_origin_patterns() -> tuple[str, ...]:
    values = _get("cors", "allowed_origin_patterns", default=[])
    if not isinstance(values, list):
        return ()
    return tuple(str(item).strip() for item in values if str(item or "").strip())


def cors_allow_credentials() -> bool:
    return _env_bool("EAO_CORS_ALLOW_CREDENTIALS", bool(_get("cors", "allow_credentials", default=True)))


def npm_proxy_base_url() -> str:
    return _env_str("EAO_NPM_PROXY_BASE_URL", str(_get("proxies", "npm", "base_url", default="https://cdn.jsdelivr.net/npm/")))


def npm_proxy_allowed_packages() -> tuple[str, ...]:
    values = _get("proxies", "npm", "allowed_packages", default=[])
    if not isinstance(values, list):
        return ()
    return tuple(str(item) for item in values)


def npm_proxy_cache_max_age() -> int:
    return _env_int("EAO_NPM_PROXY_CACHE_MAX_AGE", int(_get("proxies", "npm", "cache_max_age", default=60 * 60 * 24 * 30)))


def npm_proxy_timeout() -> int:
    return _env_int("EAO_NPM_PROXY_TIMEOUT", int(_get("proxies", "npm", "timeout", default=15)))


def npm_proxy_retry_attempts() -> int:
    return _env_int("EAO_NPM_PROXY_RETRY_ATTEMPTS", int(_get("proxies", "npm", "retry_attempts", default=3)))


def npm_proxy_retry_delay() -> float:
    return _env_float("EAO_NPM_PROXY_RETRY_DELAY", float(_get("proxies", "npm", "retry_delay", default=0.35)))


def osm_tile_template() -> str:
    return _env_str("EAO_OSM_TILE_TEMPLATE", str(_get("proxies", "osm_tiles", "template", default="https://tile.openstreetmap.org/{z}/{x}/{y}.png")))


def osm_tile_max_z() -> int:
    return _env_int("EAO_OSM_TILE_MAX_Z", int(_get("proxies", "osm_tiles", "max_z", default=19)))


def osm_tile_cache_max_age() -> int:
    return _env_int("EAO_OSM_TILE_CACHE_MAX_AGE", int(_get("proxies", "osm_tiles", "cache_max_age", default=60 * 60 * 24 * 7)))


def osm_tile_timeout() -> int:
    return _env_int("EAO_OSM_TILE_TIMEOUT", int(_get("proxies", "osm_tiles", "timeout", default=12)))


def osm_tile_retry_attempts() -> int:
    return _env_int("EAO_OSM_TILE_RETRY_ATTEMPTS", int(_get("proxies", "osm_tiles", "retry_attempts", default=3)))


def osm_tile_retry_delay() -> float:
    return _env_float("EAO_OSM_TILE_RETRY_DELAY", float(_get("proxies", "osm_tiles", "retry_delay", default=0.35)))


def osm_search_url() -> str:
    return _env_str("EAO_OSM_SEARCH_URL", str(_get("osm", "search", "url", default="https://nominatim.openstreetmap.org/search")))


def osm_search_cache_max_age() -> int:
    return _env_int("EAO_OSM_SEARCH_CACHE_MAX_AGE", int(_get("osm", "search", "cache_max_age", default=60 * 60 * 24 * 30)))


def osm_search_timeout() -> int:
    return _env_int("EAO_OSM_SEARCH_TIMEOUT", int(_get("osm", "search", "timeout", default=15)))


def osm_search_retry_attempts() -> int:
    return _env_int("EAO_OSM_SEARCH_RETRY_ATTEMPTS", int(_get("osm", "search", "retry_attempts", default=2)))


def osm_search_retry_delay() -> float:
    return _env_float("EAO_OSM_SEARCH_RETRY_DELAY", float(_get("osm", "search", "retry_delay", default=0.4)))


def osm_search_limit() -> int:
    return _env_int("EAO_OSM_SEARCH_LIMIT", int(_get("osm", "search", "limit", default=6)))


def osm_search_min_interval() -> float:
    return _env_float("EAO_OSM_SEARCH_MIN_INTERVAL", float(_get("osm", "search", "min_interval", default=1.05)))


def osm_search_region() -> str:
    return _env_str("EAO_OSM_SEARCH_REGION", str(_get("osm", "search", "region", default="Еврейская автономная область")))


def osm_search_country() -> str:
    return _env_str("EAO_OSM_SEARCH_COUNTRY", str(_get("osm", "search", "country", default="Россия")))


def osm_search_settlement_fuzzy_threshold() -> float:
    return _env_float("EAO_OSM_SETTLEMENT_FUZZY_THRESHOLD", float(_get("osm", "search", "settlement_fuzzy_threshold", default=0.84)))
