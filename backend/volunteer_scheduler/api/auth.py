"""Same-origin registration and session authentication."""

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user
from flask_wtf.csrf import generate_csrf

from ..extensions import limiter
from ..security import APIError
from ..services.authentication import end_session, public_user, start_session, verify_credentials
from ..services.authorization import require_authenticated
from ..services.registration import register_account

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.get("/csrf")
def csrf_token():
    return jsonify(csrf_token=generate_csrf())


@bp.post("/register")
@limiter.limit(lambda: current_app.config["REGISTRATION_RATE_LIMIT"])
def register():
    if current_user.is_authenticated:
        raise APIError(409, "already_authenticated", "Sign out before creating another account.")
    user = register_account(request.get_json(silent=True))
    response = jsonify(user=public_user(user))
    response.status_code = 201
    response.headers["Location"] = "/api/auth/me"
    return response


@bp.post("/login")
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"])
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("email"), str) or not isinstance(data.get("password"), str):
        raise APIError(400, "bad_request", "Provide email and password as JSON strings.")
    password = data["password"]
    if not 1 <= len(password) <= 128 or len(data["email"]) > 320:
        raise APIError(401, "invalid_credentials", "Invalid email or password.")
    user = verify_credentials(data["email"], password)
    if user is None:
        raise APIError(401, "invalid_credentials", "Invalid email or password.")
    start_session(user)
    # CSRF was already validated this request. Fetch /csrf for the rotated token.
    return jsonify(user=public_user(user))


@bp.post("/logout")
@require_authenticated
def logout():
    end_session()
    return jsonify(status="ok")


@bp.get("/me")
@require_authenticated
def me():
    return jsonify(user=public_user(current_user))
