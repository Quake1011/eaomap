"""Shared browser safeguards for the public UI and API."""
from collections import OrderedDict, deque
from threading import Lock
from time import monotonic

from flask import Flask, Response, jsonify, request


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
        if login or (public_vote and path.endswith(("/feedback", "/reviews"))):
            request.max_content_length = 32 * 1024
        if not backend or not login:
            return None

        # Both login forms share a bounded per-source window in this backend.
        address = request.remote_addr or ""
        if address in {"127.0.0.1", "::1"}:
            address = request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or address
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

    @app.after_request
    def protect_response(response: Response) -> Response:
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        headers.setdefault("Content-Security-Policy", "frame-ancestors 'self'; base-uri 'self'; object-src 'none'")
        if request.path.startswith(("/admin", "/api/admin/", "/api/objects/")):
            headers["Cache-Control"] = "private, no-store"
        return response
