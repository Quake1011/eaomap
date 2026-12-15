from __future__ import annotations

import fnmatch
import secrets
import os
import urllib.parse

from flask import (
    Flask,
    Response,
    jsonify,
    render_template,
    request,
    send_file,
    url_for,
)

from app import template_loader
from app.http_security import protect_http
from app.admin_rules import DELETE_CONFIRM_WORD
from app.audit_presentation import (
    format_audit_details,
    translate_audit_action,
    translate_audit_actor,
    translate_audit_detail_value,
    translate_audit_entity_type,
)
from app.data_access import (
    initialize_database,
    list_categories,
    runtime_database_label,
    STATUSES,
    DISTRICTS,
)
from app.legacy_admin import current_admin, register_legacy_admin_routes
from app.map_snapshot import SVG_PATH, ensure_map_snapshot
from app.proxy_api import proxy_api
from app.settings import (
    admin_secret,
    cors_allow_credentials,
    cors_allowed_origin_patterns,
    cors_allowed_origins,
    feature_enabled,
    runtime_dev,
    service_host,
    service_port,
    service_public_url,
)
from app.service_runner import run_service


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


def create_app() -> Flask:
    dev_mode = is_dev_mode()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    if loader := template_loader():
        app.jinja_env.loader = loader
    app.secret_key = secrets.token_bytes(32) if dev_mode and not os.getenv("EAO_ADMIN_SECRET") else admin_secret()
    app.config.update(
        TEMPLATES_AUTO_RELOAD=dev_mode,
        SEND_FILE_MAX_AGE_DEFAULT=0 if dev_mode else None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=not dev_mode,
    )
    app.jinja_env.auto_reload = dev_mode
    app.json.ensure_ascii = False
    app.json.compact = True
    app.json.sort_keys = False
    initialize_database()

    frontend_origins = configured_frontend_origins()
    protect_http(app, backend=True, public_origins=tuple(frontend_origins))
    frontend_origin_patterns = configured_frontend_origin_patterns() if dev_mode else ()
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
            request.path.startswith(("/admin", "/api/admin/", "/api/department/"))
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
                "proxy_api.osm_tile_proxy",
                "proxy_api.npm_asset_proxy",
                "proxy_api.demo_photo_asset",
                "map_api.public_objects",
                "map_api.public_map_bundle",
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
        return app.send_static_file("modern/favicon.ico")

    @app.get("/health")
    def health() -> object:
        return jsonify({
            "status": "ok",
            "service": "backend",
            "database": runtime_database_label(),
            "frontend": public_site_url(),
        })


    @app.get("/eao_snapshot.svg")
    def map_snapshot() -> object:
        if not feature_enabled("map_snapshot", True):
            return Response(status=404)
        ensure_map_snapshot()
        return send_file(SVG_PATH, mimetype="image/svg+xml", max_age=0)


    register_legacy_admin_routes(app)

    from app.admin_api import admin_api
    from app.civic_api import civic_api
    from app.map_api import map_api

    app.register_blueprint(proxy_api)
    app.register_blueprint(admin_api)
    app.register_blueprint(map_api)
    app.register_blueprint(civic_api)
    return app


app = create_app()


def main() -> None:
    port = int(os.environ.get("PORT", str(service_port("backend"))))
    run_service(app, "backend", port=port)


if __name__ == "__main__":
    main()
