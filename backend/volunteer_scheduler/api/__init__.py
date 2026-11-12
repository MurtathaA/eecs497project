"""Public API routes. Feature modules remain reserved for future work."""

from flask import Blueprint, jsonify

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.get("/health")
def health():
    return jsonify(status="ok", service="volunteer-desk-api")
