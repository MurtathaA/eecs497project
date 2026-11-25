"""Organization API routes."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Blueprint, jsonify, request, url_for

from ..extensions import db
from ..models import Organization
from ..errors import NotFoundError, ValidationError

# Groups the organizations routes; registered in __init__.py
bp = Blueprint("organizations", __name__, url_prefix="/api/organizations")

# TODO: Add GET /<id>/memberships/me once auth exists.
# TODO: Add archive (soft delete) route.
# TODO: Add revision field to detect conflicting edits.
# TODO: Add contact email, and location fields to the model.


@bp.route("/", methods=["GET"])
def list_organizations():
    """Return all organizations (GET /api/organizations/).
    
    Returns:
        200 with {"organizations": [{...}, {...}]}.
        
    """
    organizations = db.session.scalars(
        db.select(Organization).order_by(Organization.name)
    ).all()

    # TODO: Support ?search=<text> to filter organizations by name.

    organizations_json = [org.to_dict() for org in organizations]

    return jsonify({"organizations": organizations_json}), 200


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
    data = validate_data(request.get_json(silent=True))
    name = validate_name(data.get("name"))
    description = validate_description(data.get("description"))
    time_zone = validate_time_zone(data.get("time_zone"))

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
def get_organization(org_id):
    """Return one organization (GET /api/organizations/<id>).
    
    Args:
        org_id (int): ID of the organization, from the URL path.
        
    Returns:
        200 with {"organization": {...}}.

    Raises:
        NotFoundError: If no organization exists with this ID (404).
    """
    organization = get_organization_or_404(org_id)

    return jsonify({"organization": organization.to_dict()}), 200


@bp.route("/<int:org_id>", methods=["PATCH"])
def update_organization(org_id):
    """Update an organization (PATCH /api/organizations/<id>).

    Args:
        org_id (int): ID of the organization, from the URL path.

    Request JSON (all optional; only fields sent are updated):
        name (str): Required, at most 150 characters.
        description (str or null): null clears it.
        time_zone (str): Required IANA name, e.g. "America/Detroit".

    Returns:
        200 with {"organization": {...}}.

    Raises:
        ValidationError: If the body or any field is invalid (400).
        NotFoundError: If no organization exists with this ID (404).
    """
    # TODO: Only allow coordinators to update the organization.
    organization = get_organization_or_404(org_id)
    data = validate_data(request.get_json(silent=True))

    # Only read the fields below; unrecognized fields are ignored
    # so frontend and backend can be deployed independently
    updates = {}
    if "name" in data:
        updates["name"] = validate_name(data["name"])
    if "description" in data:
        updates["description"] = validate_description(
            data["description"]
        )
    if "time_zone" in data:
        updates["time_zone"] = validate_time_zone(data["time_zone"])
    if not updates:
        raise ValidationError("No fields to update")

    for field, value in updates.items():
        setattr(organization, field, value)
    db.session.commit()

    return jsonify({"organization": organization.to_dict()}), 200


# TODO: Add GET /api/time-zones returning available_timezones() for the
# frontend dropdown.


def validate_data(value):
    """Return the parsed body if it's a dict, or raise ValidationError."""
    if not isinstance(value, dict):
        raise ValidationError("Request body must be a JSON object")
    return value


def validate_name(value):
    """Return a cleaned name, or raise ValidationError."""
    if value is None:
        raise ValidationError("Name is required")
    if not isinstance(value, str):
        raise ValidationError("Name must be a string")
    name = value.strip()
    if not name:
        raise ValidationError("Name is required")
    if len(name) > 150:
        raise ValidationError("Name must be 150 characters or less")
    return name


def validate_time_zone(value):
    """Return a valid IANA time zone name, or raise ValidationError."""
    # Time zone must be a valid IANA name (e.g., "America/Detroit").
    # The frontend should offer a dropdown so users never type this,
    # but we still validate here since clients can't be trusted.
    if value is None:
        raise ValidationError("Time zone is required")
    if not isinstance(value, str):
        raise ValidationError("Time zone must be a string")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError("Time zone is not valid") from None
    return value


def validate_description(value):
    """Return string, or raise ValidationError if value is not string."""
    if value is not None and not isinstance(value, str):
        raise ValidationError("Description must be a string")
    return value


def get_organization_or_404(organization_id):
    """Return the organization with this ID, or raise NotFoundError."""
    organization = db.session.get(Organization, organization_id)
    if organization is None:
        raise NotFoundError("No organization exists with this id")
    return organization
