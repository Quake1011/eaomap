from __future__ import annotations

import http.client
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, Response, render_template, request

from app.settings import runtime_dev, service_host, service_port, service_public_url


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
    "user-agent",
}
RESPONSE_HEADER_BLOCKLIST = {
    "connection",
    "content-length",
    "date",
    "server",
    "transfer-encoding",
}


def copy_request_headers() -> dict[str, str]:
    forwarded: dict[str, str] = {}
    for header_name, header_value in request.headers.items():
        if header_name.lower() in REQUEST_HEADER_ALLOWLIST:
            forwarded[header_name] = header_value
    return forwarded


def is_backend_public_path(path: str) -> bool:
    normalized = str(path or "").strip()
    return (
        normalized == "/eao_snapshot.svg"
        or normalized.startswith("/npm/")
        or normalized.startswith("/api/")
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
        with LOCAL_HTTP_OPENER.open(backend_request, timeout=45) as upstream_response:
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
    app.config.update(
        TEMPLATES_AUTO_RELOAD=dev_mode,
        SEND_FILE_MAX_AGE_DEFAULT=0 if dev_mode else None,
    )
    app.jinja_env.auto_reload = dev_mode

    @app.after_request
    def disable_cache_in_dev(response):
        if not dev_mode or request.method != "GET":
            return response
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.get("/")
    def index() -> object:
        return render_template(
            "public/index.html",
            categories=[],
            api_base_url="",
            asset_base_url="",
        )

    @app.get("/favicon.ico")
    def favicon() -> object:
        return Response(status=204)

    @app.get("/health")
    def health() -> object:
        return {"status": "ok", "backend_public_url": backend_public_url}

    @app.route("/eao_snapshot.svg", methods=["GET", "OPTIONS"])
    def proxy_snapshot() -> Response:
        return proxy_to_backend(backend_public_url, "/eao_snapshot.svg")

    @app.route("/npm/<path:resource>", methods=["GET", "OPTIONS"])
    def proxy_npm_resource(resource: str) -> Response:
        return proxy_to_backend(backend_public_url, f"/npm/{resource}")

    @app.route("/api/<path:resource>", methods=["GET", "POST", "OPTIONS"])
    def proxy_api_resource(resource: str) -> Response:
        return proxy_to_backend(backend_public_url, f"/api/{resource}")

    @app.errorhandler(404)
    def proxy_public_404(error) -> Response | tuple[str, int]:
        if is_backend_public_path(request.path):
            return proxy_to_backend(backend_public_url, request.path)
        return "not_found", 404

    return app

app = create_app()


def main() -> None:
    port = service_port("frontend")
    debug = runtime_dev()
    app.run(
        host=service_host("frontend"),
        port=port,
        debug=debug,
        use_reloader=False,
    )


if __name__ == "__main__":
    main()
