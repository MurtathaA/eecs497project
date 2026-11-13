"""Required-together groups, revisioned membership, and non-destructive removal."""
from sqlalchemy.exc import IntegrityError
from ..extensions import db
from ..models import SchedulingGroup, SchedulingGroupMember, VolunteerProfile, GroupSeparationOverride
from ..models.common import utc_now
from ..security import APIError
from .validation import text_field
from .idempotency import creation_identity
from .readiness import revision_payload
from .scheduling_inputs import lock_inputs


def invalid(fields):
    raise APIError(422, "validation_error", "Check the group fields.", fields)


def get_group(org, identity):
    row = db.session.scalar(db.select(SchedulingGroup).where(SchedulingGroup.organization_id == org, SchedulingGroup.id == identity).execution_options(populate_existing=True))
    if row is None:
        raise APIError(404, "not_found", "Resource not found.")
    return row


def members(org, identity):
    return db.session.scalars(db.select(SchedulingGroupMember).where(SchedulingGroupMember.organization_id == org, SchedulingGroupMember.group_id == identity)).all()


def serialize_group(row):
    ids = sorted(item.volunteer_id for item in members(row.organization_id, row.id))
    profiles = db.session.scalars(db.select(VolunteerProfile).where(VolunteerProfile.organization_id == row.organization_id, VolunteerProfile.id.in_(ids))).all() if ids else []
    return {"id": row.id, "name": row.name, "description": row.description, "revision": row.revision,
        "archived": row.archived_at is not None, "member_ids": ids,
        "members": [{"id": item.id, "name": item.name, "status": item.status} for item in sorted(profiles, key=lambda item: (item.name.casefold(), item.id))]}


def validate(org, payload, current=None):
    if not isinstance(payload, dict):
        invalid({"body": "Expected a JSON object."})
    if current:
        revision_payload(payload, {"name", "description", "member_ids"})
        if not ({"name", "description", "member_ids"} & payload.keys()):
            invalid({"body": "Provide group information or membership changes."})
    elif payload.keys() - {"name", "description", "member_ids"}:
        invalid({key: "This field is not permitted." for key in payload.keys() - {"name", "description", "member_ids"}})
    values = {}
    for key, limit in (("name", 200), ("description", 5000)):
        if key not in payload and current:
            continue
        try:
            values[key] = text_field(key, payload.get(key), limit, required=key == "name")
        except ValueError as error:
            invalid({key: str(error)})
    ids = payload.get("member_ids", sorted(item.volunteer_id for item in members(org, current.id)) if current else None)
    if not isinstance(ids, list) or not 2 <= len(ids) <= 100 or any(not isinstance(key, str) for key in ids) or len(set(ids)) != len(ids):
        invalid({"member_ids": "Select 2–100 distinct volunteer profiles."})
    existing = db.session.scalars(db.select(VolunteerProfile.id).where(VolunteerProfile.organization_id == org, VolunteerProfile.id.in_(ids))).all()
    if len(existing) != len(ids):
        invalid({"member_ids": "Every member must belong to this organization."})
    query = db.select(SchedulingGroupMember.id).where(SchedulingGroupMember.organization_id == org, SchedulingGroupMember.volunteer_id.in_(ids))
    if current:
        query = query.where(SchedulingGroupMember.group_id != current.id)
    if db.session.scalar(query.limit(1)):
        invalid({"member_ids": "A volunteer can belong to only one required-together group."})
    return values, sorted(ids)


def revoke_group_decisions(org, group_id):
    db.session.execute(db.update(GroupSeparationOverride).where(GroupSeparationOverride.organization_id == org,
        GroupSeparationOverride.group_id == group_id, GroupSeparationOverride.revoked_at.is_(None)).values(revoked_at=utc_now()))


def save_group(org, actor_id, payload, identity=None, key=None):
    try:
        lock_inputs(org)
        row = get_group(org, identity) if identity else None
        if row and row.archived_at:
            raise APIError(409, "group_archived", "This group has been removed; create a new group instead.")
        if row:
            expected = revision_payload(payload, {"name", "description", "member_ids"})
            if row.revision != expected:
                raise APIError(409, "stale_revision", "This group changed. Reload before saving.")
        # Replay before uniqueness validation: original members may have since moved.
        if not identity:
            if not isinstance(payload, dict): invalid({"body": "Expected a JSON object."})
            raw_ids = payload.get("member_ids")
            canonical = {"name": text_field("name", payload.get("name"), 200, required=True), "description": text_field("description", payload.get("description"), 5000), "member_ids": sorted(raw_ids) if isinstance(raw_ids, list) and all(isinstance(key, str) for key in raw_ids) else raw_ids}
            key, fingerprint = creation_identity(canonical, key, actor_id)
            previous = db.session.scalar(db.select(SchedulingGroup).where(SchedulingGroup.organization_id == org, SchedulingGroup.creation_key == key))
            if previous:
                if previous.creation_fingerprint != fingerprint:
                    raise APIError(409, "idempotency_conflict", "This group request already saved different values.")
                if payload.keys() - {"name", "description", "member_ids"}: invalid({"body": "Only group fields are accepted."})
                db.session.commit()
                return previous, False
        values, ids = validate(org, payload, row)
        if row:
            expected = payload["revision"]
            result = db.session.execute(db.update(SchedulingGroup).where(SchedulingGroup.id == identity, SchedulingGroup.organization_id == org,
                SchedulingGroup.revision == expected, SchedulingGroup.archived_at.is_(None)).values(**values, revision=expected + 1).execution_options(synchronize_session=False))
            if result.rowcount != 1:
                raise APIError(409, "stale_revision", "This group changed. Reload before saving.")
            old = {item.volunteer_id: item for item in members(org, identity)}
            if sorted(old) != ids:
                revoke_group_decisions(org, identity)
        else:
            row = SchedulingGroup(organization_id=org, creation_key=key, creation_fingerprint=fingerprint, **values)
            db.session.add(row); db.session.flush()
            old = {}
        for volunteer_id, item in old.items():
            if volunteer_id not in ids: db.session.delete(item)
        for volunteer_id in ids:
            if volunteer_id not in old: db.session.add(SchedulingGroupMember(organization_id=org, group_id=row.id, volunteer_id=volunteer_id))
        db.session.commit()
        return db.session.get(SchedulingGroup, row.id), not bool(identity)
    except ValueError as error:
        db.session.rollback(); invalid({"name": str(error)})
    except IntegrityError:
        db.session.rollback()
        raise APIError(409, "group_membership_conflict", "A member's group changed. Reload and review the group.") from None
    except Exception:
        db.session.rollback(); raise


def archive_group(org, identity, payload):
    expected = revision_payload(payload, set())
    try:
        lock_inputs(org)
        row = get_group(org, identity)
        ids = sorted(item.volunteer_id for item in members(org, identity))
        result = db.session.execute(db.update(SchedulingGroup).where(SchedulingGroup.organization_id == org, SchedulingGroup.id == identity,
            SchedulingGroup.revision == expected, SchedulingGroup.archived_at.is_(None)).values(archived_at=utc_now(), archived_member_ids=ids, revision=expected + 1).execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise APIError(409, "stale_revision", "This group changed or was already removed. Reload before removing it.")
        revoke_group_decisions(org, identity)
        db.session.execute(db.delete(SchedulingGroupMember).where(SchedulingGroupMember.organization_id == org, SchedulingGroupMember.group_id == identity))
        db.session.commit()
    except Exception:
        db.session.rollback(); raise
