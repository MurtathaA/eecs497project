"""Organization API routes."""

from flask import Blueprint, jsonify, request, url_for
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..extensions import db
from ..models import Organization
from ..errors import NotFoundError, ValidationError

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
    """Create an organization (POST /api/organizations/).

    Request JSON:
        name (str): Required, at most 150 characters.
        description (str): Optional.
        time_zone (str): Required IANA name, e.g. "America/Detroit".

    Returns:
        201 with {"organization": {...}} and a Location header.

    Raises:
        ValidationError: If the body or any field is invalid (400).
    """

    # Get client's organization info and validate the data
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object")

    name = data.get("name")
    if name is None:
        raise ValidationError("Name is required")
    if not isinstance(name, str):
        raise ValidationError("Name must be a string")
    name = name.strip()
    if not name:
        raise ValidationError("Name is required")
    if len(name) > 150:
        raise ValidationError("Name must be 150 characters or less")

    description = data.get("description")
    if description is not None and not isinstance(description, str):
        raise ValidationError("Description must be a string")

    # Time zone must be a valid IANA name (e.g., "America/Detroit").
    # The frontend should offer a dropdown so users never type it,
    # but we still validate here since clients can't be trusted.
    time_zone = data.get("time_zone")
    if time_zone is None:
        raise ValidationError("Time zone is required")
    if not isinstance(time_zone, str):
        raise ValidationError("Time zone must be a string")
    try:
        ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError("Time zone is not valid") from None

    org = Organization(
        name=name,
        description=description,
        time_zone=time_zone,
    )
    db.session.add(org)
    db.session.commit()

    response = jsonify({"organization": org.to_dict()})
    response.status_code = 201
    response.headers["Location"] = url_for(
        "organizations.get_organization", org_id=org.id
    )

    return response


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

# TODO: Add GET /api/time-zones returning available_timezones() for the
# frontend dropdown.