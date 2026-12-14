from __future__ import annotations

import secrets

from flask import Blueprint, Response, current_app, jsonify, request

from app.data_access import (
    add_object_feedback,
    get_object,
    get_object_reviews,
    get_public_data_readiness,
    get_public_object_feedback,
    list_categories,
    list_public_object_summaries,
    log_audit_event,
)
from app.osm_bundle import get_map_bundle_json
from app.settings import demo_data_enabled


map_api = Blueprint("map_api", __name__)
FEEDBACK_CLIENT_COOKIE_NAME = "eao_feedback_client"
FEEDBACK_CLIENT_COOKIE_MAX_AGE = 60 * 60 * 24 * 365 * 2


def _feedback_client_token() -> tuple[str, bool]:
    token = str(request.cookies.get(FEEDBACK_CLIENT_COOKIE_NAME, "")).strip()
    if 24 <= len(token) <= 120 and token.isascii():
        return token, False
    return secrets.token_urlsafe(24), True


def _attach_feedback_cookie(response: Response, token: str, *, refresh: bool = False) -> Response:
    if refresh or not request.cookies.get(FEEDBACK_CLIENT_COOKIE_NAME):
        response.set_cookie(
            FEEDBACK_CLIENT_COOKIE_NAME,
            token,
            max_age=FEEDBACK_CLIENT_COOKIE_MAX_AGE,
            httponly=True,
            samesite="Lax",
            secure=request.is_secure or current_app.config["SESSION_COOKIE_SECURE"],
        )
    return response


def _request_ip_address() -> str:
    forwarded = str(request.headers.get("X-Forwarded-For", "")).strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = str(request.headers.get("X-Real-IP", "")).strip()
    if real_ip:
        return real_ip
    return str(request.remote_addr or "").strip()


def _request_user_agent() -> str:
    return str(request.headers.get("User-Agent", "").strip())


@map_api.get("/api/public/objects")
def public_objects() -> Response:
    response = jsonify({
        "objects": list_public_object_summaries(),
        "categories": list_categories(),
        "dataset": get_public_data_readiness(),
    })
    response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=120"
    return response


@map_api.get("/api/public/map")
def public_map_bundle() -> Response:
    response = Response(get_map_bundle_json(), mimetype="application/json")
    response.headers["Cache-Control"] = "public, max-age=3600, stale-while-revalidate=86400"
    return response


@map_api.get("/api/public/objects/<int:object_id>")
def public_object_detail(object_id: int) -> Response | tuple[Response, int]:
    token, created_token = _feedback_client_token()
    detail = get_object(object_id, with_frontend_id=True)
    if detail and not demo_data_enabled() and (
        detail.get("verification_status") == "demo" or detail.get("coordinate_method") == "demo"
    ):
        detail = None
    if not detail:
        return jsonify({"error": "object_not_found"}), 404
    feedback = get_public_object_feedback(
        object_id,
        _request_ip_address(),
        client_token=token,
    ) or {}
    reviews = get_object_reviews(object_id, client_token=token) or {}
    response = jsonify({**detail, "feedback": feedback, "reviews": reviews})
    response.headers["Cache-Control"] = "no-store"
    return _attach_feedback_cookie(response, token, refresh=created_token)


@map_api.get("/api/objects/<int:object_id>/feedback")
def object_feedback(object_id: int) -> Response | tuple[Response, int]:
    token, created_token = _feedback_client_token()
    feedback = get_public_object_feedback(object_id, _request_ip_address(), client_token=token)
    if not feedback:
        return jsonify({"error": "object_not_found"}), 404
    return _attach_feedback_cookie(jsonify(feedback), token, refresh=created_token)


@map_api.post("/api/objects/<int:object_id>/feedback")
def object_feedback_vote(object_id: int) -> Response | tuple[Response, int]:
    token, created_token = _feedback_client_token()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "invalid_vote"}), 400
    vote = str(payload.get("vote", "")).strip().lower()
    if vote not in {"like", "dislike"}:
        return jsonify({"error": "invalid_vote"}), 400
    detail = get_object(object_id)
    feedback_result = add_object_feedback(
        object_id,
        vote,
        _request_ip_address(),
        client_token=token,
        user_agent=_request_user_agent(),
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
            ip_address=_request_ip_address(),
            user_agent=_request_user_agent(),
            details={"vote": vote, "state": feedback_state},
        )
    response = jsonify(feedback)
    response = _attach_feedback_cookie(response, token, refresh=created_token)
    if feedback_state == "rate_limited":
        response.status_code = 429
        return response
    if feedback_state == "already_voted":
        response = _attach_feedback_cookie(
            jsonify({"error": "already_voted", **feedback}),
            token,
            refresh=created_token,
        )
        response.status_code = 409
    return response
