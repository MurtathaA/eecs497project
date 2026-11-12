"""Minimal organization discovery, without rosters or CRUD."""

from flask import Blueprint, g, jsonify
from flask_login import current_user

from ..extensions import db
from ..models import Organization, OrganizationMembership
from ..services.authorization import require_authenticated, require_membership

bp = Blueprint("organizations", __name__, url_prefix="/organizations")


def public_organization(organization):
    return {"id": organization.id, "name": organization.name,
            "description": organization.description, "timezone": organization.timezone,
            "location": organization.location}


@bp.get("")
@require_authenticated
def organizations():
    rows = db.session.scalars(db.select(Organization).join(OrganizationMembership).where(
        OrganizationMembership.user_id == current_user.id,
        OrganizationMembership.status == "active",
    ).order_by(Organization.name, Organization.id)).all()
    return jsonify(organizations=[public_organization(row) for row in rows])


@bp.get("/<organization_id>")
@require_membership()
def organization(organization_id):
    return jsonify(organization=public_organization(db.session.get(Organization, organization_id)))


@bp.get("/<organization_id>/memberships/me")
@require_membership()
def membership(organization_id):
    row = g.membership
    return jsonify(membership={"id": row.id, "organization_id": row.organization_id,
                               "user_id": row.user_id, "role": row.role, "status": row.status})
