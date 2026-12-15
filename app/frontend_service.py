from __future__ import annotations

import http.client
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, Response, render_template, request, send_from_directory

from app import template_loader
from app.http_security import protect_http
from app.settings import runtime_dev, service_public_url
from app.service_runner import run_service


def normalize_url(value: str) -> str:
    return str(value or "").strip().rstrip("/")


LOCAL_HTTP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
REQUEST_HEADER_ALLOWLIST = {
    "accept",
    "accept-language",
    "cache-control",
    "content-type",
    "cookie",
    "if-none-match",
    "if-modified-since",
    "pragma",
    "range",
    "referer",
    "user-agent",
    "x-csrf-token",
}
RESPONSE_HEADER_BLOCKLIST = {
    "connection",
    "content-length",
    "date",
    "server",
    "transfer-encoding",
}
LONG_RUNNING_BACKEND_PATHS = {"/admin/regenerate", "/api/admin/regenerate"}


def copy_request_headers() -> dict[str, str]:
    forwarded: dict[str, str] = {}
    for header_name, header_value in request.headers.items():
        if header_name.lower() in REQUEST_HEADER_ALLOWLIST:
            forwarded[header_name] = header_value
    # Mint this at the trusted frontend proxy; never relay a client-supplied value.
    if request.remote_addr:
        forwarded["X-Forwarded-For"] = request.remote_addr
    return forwarded


def is_backend_public_path(path: str) -> bool:
    normalized = str(path or "").strip()
    return (
        normalized == "/eao_snapshot.svg"
        or normalized.startswith("/npm/")
        or normalized.startswith("/api/")
        or normalized == "/admin"
        or normalized.startswith("/admin/")
    )


def build_backend_url(base_url: str, path: str) -> str:
    query_string = request.query_string.decode("utf-8", "ignore")
    target_url = f"{base_url}{path}"
    if query_string:
        target_url = f"{target_url}?{query_string}"
    return target_url


def proxy_to_backend(base_url: str, path: str) -> Response:
    if request.method == "OPTIONS":
        return Response(status=204)

    payload = request.get_data() if request.method not in {"GET", "HEAD"} else None
    backend_request = urllib.request.Request(
        build_backend_url(base_url, path),
        data=payload,
        headers=copy_request_headers(),
        method=request.method,
    )

    try:
        timeout = 900 if path in LONG_RUNNING_BACKEND_PATHS else 45
        with LOCAL_HTTP_OPENER.open(backend_request, timeout=timeout) as upstream_response:
            body = upstream_response.read()
            response = Response(body, status=upstream_response.status)
            for header_name, header_value in upstream_response.headers.items():
                if header_name.lower() not in RESPONSE_HEADER_BLOCKLIST:
                    response.headers[header_name] = header_value
            return response
    except urllib.error.HTTPError as exc:
        body = exc.read()
        response = Response(body, status=exc.code)
        for header_name, header_value in exc.headers.items():
            if header_name.lower() not in RESPONSE_HEADER_BLOCKLIST:
                response.headers[header_name] = header_value
        return response
    except (urllib.error.URLError, TimeoutError, ConnectionResetError, http.client.HTTPException):
        return Response("backend_unavailable", status=502, mimetype="text/plain")


def create_app() -> Flask:
    dev_mode = runtime_dev()
    backend_public_url = normalize_url(service_public_url("backend"))
    app = Flask(__name__, template_folder="templates", static_folder="static")
    if loader := template_loader():
        app.jinja_env.loader = loader
    app.config.update(
        TEMPLATES_AUTO_RELOAD=dev_mode,
        SEND_FILE_MAX_AGE_DEFAULT=0 if dev_mode else None,
    )
    protect_http(app)
    app.jinja_env.auto_reload = dev_mode
    modern_client_dir = Path(__file__).resolve().parent / "static" / "modern"

    @app.after_request
    def disable_cache_in_dev(response):
        if not dev_mode or request.method != "GET":
            return response
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.get("/")
    @app.get("/modern")
    @app.get("/modern/")
    def modern_client() -> object:
        if not (modern_client_dir / "index.html").is_file():
            return Response("modern_client_not_built", status=503, mimetype="text/plain")
        return send_from_directory(modern_client_dir, "index.html")

    @app.get("/privacy")
    @app.get("/privacy/")
    def privacy_info_client() -> object:
        if not (modern_client_dir / "index.html").is_file():
            return Response("modern_client_not_built", status=503, mimetype="text/plain")
        return send_from_directory(modern_client_dir, "index.html")

    @app.get("/results")
    @app.get("/results/")
    def public_results_client() -> object:
        if not (modern_client_dir / "index.html").is_file():
            return Response("modern_client_not_built", status=503, mimetype="text/plain")
        return send_from_directory(modern_client_dir, "index.html")

    @app.get("/manifest.webmanifest")
    def pwa_manifest() -> object:
        manifest_path = modern_client_dir / "manifest.webmanifest"
        if not manifest_path.is_file():
            return Response("pwa_manifest_not_built", status=503, mimetype="text/plain")
        return send_from_directory(modern_client_dir, "manifest.webmanifest", mimetype="application/manifest+json", max_age=300)

    @app.get("/sw.js")
    def pwa_service_worker() -> Response:
        worker_path = modern_client_dir / "sw.js"
        if not worker_path.is_file():
            return Response("pwa_worker_not_built", status=503, mimetype="text/plain")
        response = send_from_directory(modern_client_dir, "sw.js", mimetype="text/javascript", max_age=0)
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/icons/<path:resource>")
    def pwa_icon(resource: str) -> object:
        icon_directory = modern_client_dir / "icons"
        if not icon_directory.is_dir():
            return Response("pwa_icons_not_built", status=503, mimetype="text/plain")
        return send_from_directory(icon_directory, resource, max_age=31536000)

    @app.get("/legacy")
    @app.get("/legacy/")
    def legacy_client() -> object:
        return render_template(
            "public/index.html",
            categories=[],
            api_base_url="",
            asset_base_url="",
        )

    @app.get("/favicon.ico")
    def favicon() -> object:
        return send_from_directory(modern_client_dir, "favicon.ico", mimetype="image/x-icon", max_age=86400)

    @app.get("/health")
    def health() -> object:
        return {"status": "ok", "backend_public_url": backend_public_url}

    @app.get("/admin/modern")
    @app.get("/admin/modern/")
    def modern_admin_client() -> object:
        if not (modern_client_dir / "index.html").is_file():
            return Response("modern_client_not_built", status=503, mimetype="text/plain")
        return send_from_directory(modern_client_dir, "index.html")

    @app.route("/eao_snapshot.svg", methods=["GET", "OPTIONS"])
    def proxy_snapshot() -> Response:
        return proxy_to_backend(backend_public_url, "/eao_snapshot.svg")

    @app.route("/npm/<path:resource>", methods=["GET", "OPTIONS"])
    def proxy_npm_resource(resource: str) -> Response:
        return proxy_to_backend(backend_public_url, f"/npm/{resource}")

    @app.route("/api/<path:resource>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
    def proxy_api_resource(resource: str) -> Response:
        return proxy_to_backend(backend_public_url, f"/api/{resource}")

    @app.route("/admin", defaults={"resource": ""}, methods=["GET", "POST", "OPTIONS"])
    @app.route("/admin/", defaults={"resource": ""}, methods=["GET", "POST", "OPTIONS"])
    @app.route("/admin/<path:resource>", methods=["GET", "POST", "OPTIONS"])
    def proxy_admin_resource(resource: str) -> Response:
        if not resource and request.method in {"GET", "HEAD"}:
            return modern_admin_client()
        path = "/admin" + (f"/{resource}" if resource else "")
        return proxy_to_backend(backend_public_url, path)

    @app.route("/admin/legacy", defaults={"resource": ""}, methods=["GET", "POST", "OPTIONS"])
    @app.route("/admin/legacy/", defaults={"resource": ""}, methods=["GET", "POST", "OPTIONS"])
    @app.route("/admin/legacy/<path:resource>", methods=["GET", "POST", "OPTIONS"])
    def proxy_legacy_admin_resource(resource: str) -> Response:
        path = "/admin" + (f"/{resource}" if resource else "")
        return proxy_to_backend(backend_public_url, path)

    @app.errorhandler(404)
    def proxy_public_404(error) -> Response | tuple[str, int]:
        if is_backend_public_path(request.path):
            return proxy_to_backend(backend_public_url, request.path)
        if request.method in {"GET", "HEAD"} and request.accept_mimetypes.accept_html:
            index_path = modern_client_dir / "index.html"
            if index_path.is_file():
                response = send_from_directory(modern_client_dir, "index.html")
                response.status_code = 404
                return response
        return "not_found", 404

    return app

app = create_app()


def main() -> None:
    run_service(app, "frontend")


if __name__ == "__main__":
    main()
