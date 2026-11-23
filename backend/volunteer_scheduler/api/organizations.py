"""Organization API routes."""

from flask import Blueprint, jsonify

# Groups the orginizations routes; registerd in __init__.py
bp = Blueprint("organizations", __name__, url_prefix="/api/organizations")

# TODO: Add GET /<id>/memberships/me once auth exists.
# TODO: Add archive (soft delete) route.
# TODO: Add revision field to detect conflicting edits.
# TODO: Add timezone, contact email, and location fields to the model.


@bp.route("/", methods=["GET"])
def list_organizations():
    """Return all organizations (GET /api/organizations/)."""

    # TODO: Query the organizations table once it exists

    return jsonify({"error": "Not implemented"}), 501


@bp.route("/", methods=["POST"])
def create_organization():
    """Create an organization (POST /api/organizations/)."""

    # TODO: Query the organizations table once it exists

    return jsonify({"error": "Not implemented"}), 501


@bp.route("/<int:org_id>", methods=["GET"])
def get_organization():
    """Return one organization (GET /api/organizations/<id>)."""

    # TODO: Query the organizations table once it exists

    return jsonify({"error": "Not implemented"}), 501


@bp.route("/<int:org_id>", methods=["PATCH"])
def update_organization():
    """Update an organization (PATCH /api/organizations/<id>)."""

    # TODO: Query the organizations table once it exists

    return jsonify({"error": "Not implemented"}), 501