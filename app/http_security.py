"""Shared browser safeguards for the public UI and API."""
from collections import OrderedDict, deque
from secrets import compare_digest
from threading import Lock
from time import monotonic

from flask import Flask, Response, jsonify, request, session

from app.access_control import csrf_token
from app.public_limits import PublicLimits


def protect_http(app: Flask, *, backend: bool = False, public_origins: tuple[str, ...] = ()) -> None:
    # The largest supported upload is a 30 MiB batch plus multipart headers.
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024
    attempts: OrderedDict[str, deque[float]] = OrderedDict()
    lock = Lock()

    @app.before_request
    def guard_writes():
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return None
        path = request.path
        public_vote = path.startswith("/api/objects/")
        origin = request.headers.get("Origin", "").rstrip("/")
        site = request.headers.get("Sec-Fetch-Site", "")
        if site in {"cross-site", "same-site"} or origin == "null":
            if not (public_vote and origin in public_origins):
                return jsonify(error="origin_not_allowed"), 403
        if not site and origin and origin != request.host_url.rstrip("/"):
            if not (public_vote and origin in public_origins):
                return jsonify(error="origin_not_allowed"), 403
        login = path in {"/api/admin/login", "/admin/login", "/admin/legacy/login"}
        if login:
            request.max_content_length = 32 * 1024
        if not backend or not login:
            return None

        # Both login forms share a bounded per-source window in this backend.
        address = request.remote_addr or ""
        with lock:
            now = monotonic()
            recent = attempts.setdefault(address, deque())
            attempts.move_to_end(address)
            if len(attempts) > 4096:
                attempts.popitem(last=False)
            while recent and recent[0] <= now - 60:
                recent.popleft()
            if len(recent) >= 15:
                return jsonify(error="rate_limited", message="Слишком много попыток входа. Подождите минуту."), 429, {"Retry-After": "60"}
            recent.append(now)
        return None

    # Run before frontend proxy buffering, and before database work on the backend.
    limits = PublicLimits()
    app.before_request(limits.guard)
    app.teardown_request(limits.release)
    if backend:
        app.jinja_env.globals["csrf_token"] = csrf_token

        @app.before_request
        def verify_admin_write():
            path = request.path
            if request.method in {"GET", "HEAD", "OPTIONS"} or not path.startswith(("/admin/", "/api/admin/", "/api/department/")):
                return None
            supplied = request.headers.get("X-CSRF-Token", "")
            if not supplied and path.startswith("/admin/"):
                supplied = request.form.get("_csrf", "")
            expected = session.get("csrf")
            if not expected or not supplied.isascii() or not compare_digest(expected, supplied):
                if path.startswith(("/api/admin/", "/api/department/")):
                    if not session.get("sid") and path != "/api/admin/login":
                        return jsonify(error="unauthorized"), 401
                    return jsonify(error="csrf_invalid"), 403
                return Response("Обновите страницу и повторите действие.", status=403, mimetype="text/plain")
            return None

    @app.after_request
    def protect_response(response: Response) -> Response:
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        headers.setdefault("Content-Security-Policy", "frame-ancestors 'self'; base-uri 'self'; object-src 'none'")
        if request.path.startswith(("/admin", "/api/admin/", "/api/department/")):
            headers["Referrer-Policy"] = "no-referrer"
            headers["X-Frame-Options"] = "DENY"
            headers["X-Robots-Tag"] = "noindex, nofollow"
            headers["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'; script-src 'self'; connect-src 'self'"
        if request.path.startswith(("/admin", "/api/admin/", "/api/department/", "/api/objects/", "/api/public/objects/", "/api/engagement/")):
            headers["Cache-Control"] = "private, no-store"
        return response
