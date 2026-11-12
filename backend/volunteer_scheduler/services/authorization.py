"""Authoritative, request-scoped authorization helpers for future domain APIs."""

from functools import wraps

from flask import g
from flask_login import current_user, login_required

from ..extensions import db
from ..models import OrganizationMembership, ProfileAccess, VolunteerProfile
from ..security import APIError

require_authenticated = login_required


def authenticated_user():
    if not current_user.is_authenticated or not current_user.is_active:
        raise APIError(401, "authentication_required", "Authentication required.")
    return current_user


def active_membership(organization_id, roles=None):
    user = authenticated_user()
    membership = db.session.scalar(db.select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == user.id,
        OrganizationMembership.status == "active",
    ))
    if membership is None:
        # Nonexistent and inaccessible organizations have identical responses.
        raise APIError(404, "not_found", "Resource not found.")
    if roles is not None and membership.role not in roles:
        raise APIError(403, "forbidden", "Insufficient permission.")
    return membership


def require_membership(*, roles=None):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            g.membership = active_membership(kwargs["organization_id"], roles)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def require_coordinator(view):
    return require_membership(roles={"coordinator"})(view)


def scoped_resource(model, resource_id, organization_id):
    """Check membership before querying a resource by BOTH ID and organization."""
    active_membership(organization_id)
    return _resource_in_scope(model, resource_id, organization_id)


def _resource_in_scope(model, resource_id, organization_id):
    resource = db.session.scalar(db.select(model).where(
        model.id == resource_id, model.organization_id == organization_id,
    ))
    if resource is None:
        raise APIError(404, "not_found", "Resource not found.")
    return resource


def authorized_profile(organization_id, profile_id):
    """Coordinators manage organization profiles; volunteers require an explicit grant."""
    membership = active_membership(organization_id)
    profile = _resource_in_scope(VolunteerProfile, profile_id, organization_id)
    if membership.role == "coordinator":
        return profile
    grant = db.session.scalar(db.select(ProfileAccess).where(
        ProfileAccess.organization_id == organization_id,
        ProfileAccess.user_id == current_user.id,
        ProfileAccess.volunteer_profile_id == profile_id,
    ))
    if grant is None:
        raise APIError(404, "not_found", "Resource not found.")
    return profile
