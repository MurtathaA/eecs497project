"""One cooperative lock for scheduling input and proposal transactions."""
from ..extensions import db
from ..models import Organization, PublishedAssignment
from ..security import APIError


def lock_inputs(organization_id):
    # No data/revision change; serialize writers on SQLite and PostgreSQL alike.
    db.session.execute(db.update(Organization).where(Organization.id == organization_id).values(
        revision=Organization.revision, updated_at=Organization.updated_at).execution_options(synchronize_session=False))
    return db.session.scalar(db.select(Organization).where(Organization.id == organization_id).with_for_update().execution_options(populate_existing=True))


def guard_published_lifecycle(organization_id, *, volunteer_id=None, event_id=None, role_id=None, capacity=None):
    query = db.select(db.func.count()).select_from(PublishedAssignment).where(PublishedAssignment.organization_id == organization_id)
    if volunteer_id is not None:
        query = query.where(PublishedAssignment.volunteer_id == volunteer_id)
    if event_id is not None:
        query = query.where(PublishedAssignment.event_id == event_id)
    if role_id is not None:
        query = query.where(PublishedAssignment.role_id == role_id)
    count = db.session.scalar(query)
    if count > (capacity if capacity is not None else 0):
        raise APIError(409, "published_assignment_conflict", "Current published assignments must be reviewed before this lifecycle or capacity change.")
