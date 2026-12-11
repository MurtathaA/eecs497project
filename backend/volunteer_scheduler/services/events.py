"""Atomic event aggregates: local-time validation, explicit role deltas, and revisions."""
from datetime import date, datetime, time, timezone
import re
from zoneinfo import ZoneInfo
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import Event, EventRole, Organization
from ..models.event import local_to_utc
from ..security import APIError
from .idempotency import creation_identity
from .validation import text_field
from .scheduling_inputs import lock_inputs, guard_published_lifecycle

STATUS = ("draft", "open", "cancelled")
PRIORITY = ("low", "medium", "high")
EVENT_FIELDS = {"name", "description", "location", "date", "start_time", "end_time", "status", "priority"}


def invalid(fields):
    raise APIError(422, "validation_error", "Check the event and staffing fields.", fields)


def calendar_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Use a valid YYYY-MM-DD calendar date.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Use a valid YYYY-MM-DD calendar date.") from None


def clock_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?", value):
        raise ValueError("Use a valid local clock time without a timezone offset.")
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise ValueError("Use a valid local clock time without a timezone offset.") from None


def validate_event(payload, zone, existing=None):
    if not isinstance(payload, dict):
        invalid({"body": "Expected a JSON object."})
    updating = existing is not None
    allowed = EVENT_FIELDS | {"roles", "confirm_cancel"} | ({"revision", "remove_role_ids"} if updating else set())
    errors = {key: "This field is not permitted." for key in payload.keys() - allowed}
    values = {}
    for key in EVENT_FIELDS:
        if key not in payload:
            if not updating:
                if key in {"name", "location", "date", "start_time", "end_time"}:
                    errors[key] = "This field is required."
                else:
                    values[key] = {"status": "draft", "priority": "medium"}.get(key)
            continue
        try:
            value = payload[key]
            if key in {"name", "description", "location"}:
                value = text_field(key, value, {"name": 200, "location": 300, "description": 5000}[key], required=key != "description")
            elif key == "date":
                value = calendar_date(value)
            elif key in {"start_time", "end_time"}:
                value = clock_time(value)
            elif value not in (STATUS if key == "status" else PRIORITY):
                raise ValueError("Choose a supported " + key + ".")
            values[key] = value
        except ValueError as error:
            errors[key] = str(error)
    effective = {key: values.get(key, getattr(existing, key, None)) for key in EVENT_FIELDS}
    if effective["date"] and effective["start_time"] and effective["end_time"]:
        if effective["end_time"] <= effective["start_time"]:
            errors["end_time"] = "End must follow start on the same local date. Overnight events are unsupported."
        for key in ("start_time", "end_time"):
            try:
                local_to_utc(datetime.combine(effective["date"], effective[key]), zone)
            except ValueError as error:
                errors[key] = str(error)
    if "confirm_cancel" in payload and type(payload["confirm_cancel"]) is not bool:
        errors["confirm_cancel"] = "Use an explicit confirmation."
    if effective["status"] == "cancelled" and (not updating or existing.status != "cancelled") and payload.get("confirm_cancel") is not True:
        errors["confirm_cancel"] = "Explicitly confirm event cancellation."
    if updating:
        revision = payload.get("revision")
        if type(revision) is not int or not 1 <= revision <= 2147483646:
            errors["revision"] = "Provide the current positive integer revision."
        if not values and not payload.get("roles") and not payload.get("remove_role_ids"):
            errors["body"] = "Provide event changes or explicit role changes."
    if errors:
        invalid(errors)
    return values


def role_changes(payload, existing_roles=(), creating=False, organization_id=None):
    known = {role.id: role for role in existing_roles}
    errors, upserts, seen, removals = {}, [], set(), payload.get("remove_role_ids", [])
    if not isinstance(removals, list) or any(not isinstance(item, str) for item in removals):
        invalid({"remove_role_ids": "Provide a list of role IDs."})
    if len(removals) != len(set(removals)) or any(item not in known for item in removals):
        invalid({"remove_role_ids": "Every removal must identify a distinct role of this event."})
    roles = payload.get("roles", [])
    if not isinstance(roles, list) or len(roles) > 100:
        invalid({"roles": "Provide at most 100 role changes."})
    for index, item in enumerate(roles):
        prefix = f"roles.{index}"
        if not isinstance(item, dict):
            errors[prefix] = "Expected a role object."
            continue
        for key in item.keys() - {"id", "name", "description", "required_count", "required_qualification_ids", "eligibility_description", "eligibility_reviewed"}:
            errors[f"{prefix}.{key}"] = "This field is not permitted."
        identity = item.get("id")
        if "id" in item and (creating or not isinstance(identity, str) or identity not in known or identity in seen or identity in removals):
            errors[f"{prefix}.id"] = "Use a distinct existing role ID belonging to this event; omit ID for a new role."
        if isinstance(identity, str):
            seen.add(identity)
        values = {}
        for key, limit in [("name", 200), ("description", 5000)]:
            try:
                values[key] = text_field(key, item.get(key), limit, required=key == "name")
            except ValueError as error:
                errors[f"{prefix}.{key}"] = str(error)
        count = item.get("required_count")
        if type(count) is not int or not 1 <= count <= 1000000:
            errors[f"{prefix}.required_count"] = "Use a positive whole number, at most 1000000."
        values["required_count"] = count
        previous = known.get(identity) if isinstance(identity, str) else None
        try:
            values["eligibility_description"] = text_field("eligibility_description", item.get("eligibility_description", previous.eligibility_description if previous else None), 5000)
        except ValueError as error:
            errors[f"{prefix}.eligibility_description"] = str(error)
        values["eligibility_reviewed"] = item.get("eligibility_reviewed", previous.eligibility_reviewed if previous else False)
        if type(values["eligibility_reviewed"]) is not bool:
            errors[f"{prefix}.eligibility_reviewed"] = "Use true or false."
        ids = item.get("required_qualification_ids", [] if creating or not previous else None)
        if ids is not None:
            from .readiness import qualification_ids
            try:
                qualification_ids(organization_id, ids)
                ids = sorted(ids)
            except APIError as error:
                errors[f"{prefix}.required_qualification_ids"] = error.message
                ids = None
        elif "required_qualification_ids" in item:
            errors[f"{prefix}.required_qualification_ids"] = "Provide a qualification ID list, not null."
        if previous and "eligibility_reviewed" not in item:
            notes_changed = values.get("eligibility_description") != previous.eligibility_description
            requirements_changed = False
            if ids is not None:
                from ..models import RoleQualification
                old_ids = set(db.session.scalars(db.select(RoleQualification.qualification_id).where(RoleQualification.organization_id == organization_id, RoleQualification.role_id == identity)))
                requirements_changed = old_ids != set(ids)
            if notes_changed or requirements_changed:
                values["eligibility_reviewed"] = False
        values["required_qualification_ids"] = ids
        upserts.append((identity, values))
    if errors:
        invalid(errors)
    names = [role.name.casefold() for key, role in known.items() if key not in seen and key not in removals]
    names += [values["name"].casefold() for _, values in upserts]
    if not 1 <= len(names) <= 100:
        invalid({"roles": "An event must have 1–100 staffing roles."})
    if len(names) != len(set(names)):
        invalid({"roles": "Role names must be distinct within this event."})
    return upserts, removals


def persist_role(org, event_id, identity, values):
    from ..models import RoleQualification
    from .readiness import replace_links
    values = dict(values)
    ids = values.pop("required_qualification_ids")
    if identity:
        db.session.execute(db.update(EventRole).where(EventRole.organization_id == org, EventRole.event_id == event_id, EventRole.id == identity).values(**values))
    else:
        row = EventRole(organization_id=org, event_id=event_id, **values)
        db.session.add(row); db.session.flush()
        identity = row.id
    if ids is not None:
        replace_links(RoleQualification, org, "role_id", identity, ids)


def get_event(organization_id, event_id):
    row = db.session.scalar(db.select(Event).where(Event.organization_id == organization_id, Event.id == event_id).options(selectinload(Event.roles)))
    if row is None:
        raise APIError(404, "not_found", "Resource not found.")
    return row


def create_event(organization_id, actor_id, payload, key):
    organization = lock_inputs(organization_id)
    values = validate_event(payload, organization.timezone)
    roles, _ = role_changes(payload, creating=True, organization_id=organization_id)
    key, fingerprint = creation_identity({**values, "roles": sorted([item for _, item in roles], key=lambda item: item["name"].casefold())}, key, actor_id)
    def replay():
        row = db.session.scalar(db.select(Event).where(Event.organization_id == organization_id, Event.creation_key == key))
        if row and row.creation_fingerprint != fingerprint:
            raise APIError(409, "idempotency_conflict", "This request already saved different values. Review the directory before starting a new request.")
        return row
    existing = replay()
    if existing:
        return existing, False
    try:
        row = Event(organization_id=organization_id, creation_key=key, creation_fingerprint=fingerprint, **values)
        db.session.add(row)
        db.session.flush()
        for _, role in roles:
            persist_role(organization_id, row.id, None, role)
        db.session.commit()
        return row, True
    except IntegrityError:
        db.session.rollback()
        existing = replay()
        if existing:
            return existing, False
        raise APIError(409, "event_conflict", "Event and roles were not saved; reload and review the event.") from None
    except Exception:
        db.session.rollback()
        raise


def edit_event(organization_id, event_id, payload):
    lock_inputs(organization_id)
    row = get_event(organization_id, event_id)
    organization = db.session.get(Organization, organization_id)
    if (isinstance(payload, dict) and type(payload.get("revision")) is int
            and 1 <= payload["revision"] <= 2147483646 and row.revision != payload["revision"]):
        raise APIError(409, "stale_revision", "Another coordinator changed this event or its roles. Reload the latest version.")
    values = validate_event(payload, organization.timezone, row)
    roles, removals = role_changes(payload, row.roles, organization_id=organization_id)
    try:
        result = db.session.execute(db.update(Event).where(Event.organization_id == organization_id, Event.id == event_id,
            Event.revision == payload["revision"]).values(**values, revision=payload["revision"] + 1).execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise APIError(409, "stale_revision", "Another coordinator changed this event or its roles. Reload the latest version.")
        if values.get("status", row.status) == "cancelled" and row.status != 'cancelled':
            from .notification_sources import cancellation_context
            from ..models import PublishedAssignment, GroupSeparationOverride
            from ..models.common import utc_now
            cancellation_context(organization_id, event_id)
            from .fairness import reconcile
            db.session.flush()
            reconcile(organization_id,"Event cancelled")
            # Cancelled commitments cease to be current. Original published runs and
            # the cancellation snapshot preserve their assignment history.
            db.session.execute(db.delete(PublishedAssignment).where(PublishedAssignment.organization_id == organization_id, PublishedAssignment.event_id == event_id))
            db.session.execute(db.update(GroupSeparationOverride).where(GroupSeparationOverride.organization_id == organization_id,
                GroupSeparationOverride.event_id == event_id, GroupSeparationOverride.stage == 'published',
                GroupSeparationOverride.revoked_at.is_(None)).values(revoked_at=utc_now()))
        elif values.get("status", row.status) != "open":
            guard_published_lifecycle(organization_id, event_id=event_id)
        from ..models import RoleQualification
        for identity in removals:
            from ..models import VolunteerRequest
            if db.session.scalar(db.select(VolunteerRequest.id).where(VolunteerRequest.organization_id == organization_id, VolunteerRequest.role_id == identity).limit(1)):
                raise APIError(409, "role_request_history", "This role has volunteer request history and cannot be removed.")
            db.session.execute(db.delete(RoleQualification).where(RoleQualification.organization_id == organization_id, RoleQualification.role_id == identity))
            db.session.execute(db.delete(EventRole).where(EventRole.organization_id == organization_id, EventRole.event_id == event_id, EventRole.id == identity))
        for identity, role in roles:
            if identity:
                guard_published_lifecycle(organization_id, role_id=identity, capacity=role["required_count"])
            persist_role(organization_id, event_id, identity, role)
        db.session.commit()
        return get_event(organization_id, event_id)
    except IntegrityError:
        db.session.rollback()
        raise APIError(409, "event_conflict", "Event and roles were not saved; reload and review the event.") from None
    except Exception:
        db.session.rollback()
        raise


def list_events(organization_id, args):
    try:
        limit, offset = int(args.get("limit", 50)), int(args.get("offset", 0))
        if not 1 <= limit <= 100 or not 0 <= offset <= 1000000:
            raise ValueError
    except ValueError:
        invalid({"page": "Use limit 1–100 and offset 0–1000000."})
    query = db.select(Event).where(Event.organization_id == organization_id)
    q = args.get("q", "").strip()
    if len(q) > 200:
        invalid({"q": "Use at most 200 characters."})
    if q:
        query = query.where(db.func.lower(Event.name).contains(q.lower(), autoescape=True))
    for key, choices in [("status", STATUS), ("priority", PRIORITY)]:
        value = args.get(key, "all")
        if value != "all":
            if value not in choices:
                invalid({key: "Choose a supported filter."})
            query = query.where(getattr(Event, key) == value)
    period = args.get("period", "all")
    if period not in ("all", "upcoming", "past"):
        invalid({"period": "Choose all, upcoming, or past."})
    organization = db.session.get(Organization, organization_id)
    today = datetime.now(timezone.utc).astimezone(ZoneInfo(organization.timezone)).date()
    if period == "upcoming":
        query = query.where(Event.date >= today, Event.status != "cancelled")
    elif period == "past":
        query = query.where(Event.date < today)
    bounds = {}
    for key in ("date_from", "date_to"):
        if args.get(key):
            try:
                bounds[key] = calendar_date(args[key])
            except ValueError as error:
                invalid({key: str(error)})
    if bounds.get("date_from") and bounds.get("date_to") and bounds["date_from"] > bounds["date_to"]:
        invalid({"date_to": "End date must follow the start date."})
    if "date_from" in bounds:
        query = query.where(Event.date >= bounds["date_from"])
    if "date_to" in bounds:
        query = query.where(Event.date <= bounds["date_to"])
    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    rows = db.session.scalars(query.options(selectinload(Event.roles)).order_by(Event.date, Event.start_time, Event.id).offset(offset).limit(limit)).all()
    return rows, {"limit": limit, "offset": offset, "total": total, "has_more": offset + len(rows) < total}
