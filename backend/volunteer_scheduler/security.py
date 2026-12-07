"""API security defaults shared by authentication and future API routes."""

from urllib.parse import urlsplit

from flask import jsonify, request
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


class APIError(Exception):
    def __init__(self, status, code, message, fields=None):
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields


def _origin(value):
    try:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return None
        return parts.scheme, parts.hostname.lower(), parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return None


def init_security(app):
    @app.before_request
    def enforce_https():
        if app.config["APP_ENV"] == "production" and not request.is_secure:
            raise APIError(400, "https_required", "HTTPS is required.")

    @app.before_request
    def check_request_origin():
        if not request.path.startswith("/api/") or request.method in SAFE_METHODS:
            return
        if request.path == "/api/auth/register":
            # Set this before Flask-WTF can inspect/read the request body.
            request.max_content_length = 16 * 1024
        elif '/notifications' in request.path:
            request.max_content_length = 64 * 1024
        # Browsers cannot forge Origin/Referer. A synchronizer token is still required.
        expected = _origin(request.host_url)
        origin = request.headers.get("Origin")
        referer = request.headers.get("Referer")
        if ((origin is not None and _origin(origin) != expected)
                or (referer is not None and _origin(referer) != expected)):
            raise APIError(403, "csrf_failed", "CSRF validation failed.")

    @app.errorhandler(APIError)
    def handle_api_error(error):
        body = {"error": error.code, "message": error.message}
        if error.fields is not None:
            body["fields"] = error.fields
        return jsonify(body), error.status

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        return jsonify(error="csrf_failed", message="CSRF validation failed."), 403

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        return jsonify(error=error.name.lower().replace(" ", "_"), message=error.name + "."), error.code

    @app.after_request
    def private_api_response(response):
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
        if app.config["APP_ENV"] == "production" and request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
            response.headers["X-Frame-Options"] = "DENY"
        return response
