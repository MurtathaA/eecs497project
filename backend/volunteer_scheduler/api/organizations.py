"""Authenticated organization discovery, creation, and coordinator editing."""

from flask import Blueprint, g, jsonify, request
from flask_login import current_user

from ..extensions import db, limiter
from ..models import Organization, OrganizationMembership
from ..services.authorization import require_authenticated, require_coordinator, require_membership
from ..services.organizations import create_organization, edit_organization

bp = Blueprint("organizations", __name__, url_prefix="/organizations")


def public_organization(organization):
    return {"id": organization.id, "name": organization.name,
            "description": organization.description, "timezone": organization.timezone,
            "location": organization.location, "email": organization.email, "phone": organization.phone,
            "revision": organization.revision, "fairness_enabled": organization.fairness_enabled, "owner_user_id": organization.owner_user_id}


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


@bp.post("")
@require_authenticated
def create():
    row, member = create_organization(request.get_json(silent=True), current_user.id)
    response = jsonify(organization=public_organization(row), membership={
        "id": member.id, "organization_id": member.organization_id,
        "user_id": member.user_id, "role": member.role, "status": member.status,
    })
    response.status_code = 201
    response.headers["Location"] = f"/api/organizations/{row.id}"
    return response


@bp.patch("/<organization_id>")
@require_coordinator
def edit(organization_id):
    row = edit_organization(organization_id, request.get_json(silent=True))
    return jsonify(organization=public_organization(row))


@bp.delete('/<organization_id>')
@require_coordinator
@limiter.limit('5 per minute;20 per hour')
def remove(organization_id):
    from ..services.organizations import delete_organization
    delete_organization(organization_id,current_user.id,request.get_json(silent=True))
    return '',204
