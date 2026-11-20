"""Organization API routes."""

from flask import Blueprint, jsonify

# Groups the orginizations routes; registerd in __init__.py
bp = Blueprint("organizations", __name__, url_prefix="/api/organizations")


@bp.route("/", methods=["GET"])
def list_organizations():
    """Return all organizations (GET /api/organizations/)."""

    # TODO: Query the organizations table once it exists

    return jsonify([])
