"""Transactional availability collections and stable qualification relationships."""
from datetime import datetime
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from ..extensions import db
from ..models import AvailabilityDay, AvailabilityInterval, Qualification, VolunteerQualification, RoleQualification, VolunteerProfile, Organization, EventRole
from ..models.event import local_to_utc
from ..security import APIError
from .events import calendar_date, clock_time, get_event
from .scheduling_inputs import lock_inputs
from .roster import scoped_record
from .validation import text_field
from .idempotency import creation_identity
from .evaluation import availability_for, qualifications_for


def invalid(fields):
    raise APIError(422, "validation_error", "Check the availability or qualification fields.", fields)


def revision_payload(payload, allowed):
    if not isinstance(payload, dict):
        invalid({"body": "Expected a JSON object."})
    unknown = payload.keys() - allowed - {"revision"}
    if unknown:
        invalid({key: "This field is not permitted." for key in unknown})
    revision = payload.get("revision")
    if type(revision) is not int or not 1 <= revision <= 2147483646:
        invalid({"revision": "Provide the latest positive integer revision."})
    return revision


def bump_volunteer(org, volunteer_id, revision):
    result = db.session.execute(db.update(VolunteerProfile).where(VolunteerProfile.id == volunteer_id,
        VolunteerProfile.organization_id == org, VolunteerProfile.revision == revision).values(revision=revision + 1).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        raise APIError(409, "stale_revision", "This volunteer changed. Reload the latest version before saving.")


def availability_days(org, volunteer_id):
    return db.session.scalars(db.select(AvailabilityDay).where(AvailabilityDay.organization_id == org,
        AvailabilityDay.volunteer_id == volunteer_id).options(selectinload(AvailabilityDay.intervals)).execution_options(populate_existing=True)).all()


def availability_snapshot(org, volunteer_id):
    volunteer = scoped_record("volunteers", org, volunteer_id)
    result = {"revision": volunteer.revision, "timezone": db.session.get(Organization, org).timezone, "weekly": [], "exceptions": []}
    for day in availability_days(org, volunteer_id):
        item = {"id": day.id, "intervals": [{"start_time": interval.start_time.isoformat(), "end_time": interval.end_time.isoformat()} for interval in sorted(day.intervals, key=lambda value: value.start_time)]}
        if day.weekday is not None:
            result["weekly"].append({**item, "weekday": day.weekday})
        else:
            result["exceptions"].append({**item, "date": day.date.isoformat()})
    result["weekly"].sort(key=lambda day: day["weekday"])
    result["exceptions"].sort(key=lambda day: day["date"])
    return result


def validate_days(section, rows, zone):
    if not isinstance(rows, list) or len(rows) > (7 if section == "weekly" else 366):
        invalid({section: "Use at most 7 weekly days or 366 date exceptions."})
    definitions = {}
    key_name = "weekday" if section == "weekly" else "date"
    for index, row in enumerate(rows):
        prefix = f"{section}.{index}"
        if not isinstance(row, dict) or row.keys() - {key_name, "intervals"}:
            invalid({prefix: "Provide only the day and its intervals."})
        key = row.get(key_name)
        if key_name == "weekday":
            if type(key) is not int or not 0 <= key <= 6:
                invalid({prefix: "Weekday must be 0 (Sunday) through 6 (Saturday)."})
        else:
            try:
                key = calendar_date(key)
            except ValueError as error:
                invalid({prefix: str(error)})
        if key in definitions:
            invalid({prefix: "Define each day/date only once."})
        intervals = row.get("intervals")
        if not isinstance(intervals, list) or len(intervals) > 24:
            invalid({prefix: "Provide at most 24 intervals; an empty list means unavailable."})
        normalized = []
        for interval in intervals:
            if not isinstance(interval, dict) or set(interval) != {"start_time", "end_time"}:
                invalid({prefix: "Each interval needs start_time and end_time only."})
            try:
                start, end = clock_time(interval["start_time"]), clock_time(interval["end_time"])
                if end <= start:
                    raise ValueError("End must follow start on the same day.")
                if key_name == "date":
                    for value in (start, end):
                        local_to_utc(datetime.combine(key, value), zone)
            except ValueError as error:
                invalid({prefix: str(error)})
            normalized.append((start, end))
        normalized.sort()
        if any(normalized[i][0] < normalized[i-1][1] for i in range(1, len(normalized))):
            invalid({prefix: "Intervals cannot overlap. Adjacent intervals remain separate."})
        definitions[key] = normalized
    return definitions


def initialize_full_availability(org, volunteer_id):
    """Initialize a new profile inside the caller's transaction, without committing.

    time.max covers every supported same-day event end, including fractional
    seconds; midnight starts are included. Overnight events remain unsupported.
    """
    scoped_record("volunteers", org, volunteer_id)
    definitions=validate_days('weekly',[
        {'weekday':weekday,'intervals':[{'start_time':'00:00','end_time':'23:59:59.999999'}]}
        for weekday in range(7)
    ],db.session.get(Organization,org).timezone)
    for weekday,intervals in definitions.items():
        day=AvailabilityDay(organization_id=org,volunteer_id=volunteer_id,weekday=weekday)
        db.session.add(day);db.session.flush()
        for start,end in intervals:
            db.session.add(AvailabilityInterval(organization_id=org,day_id=day.id,start_time=start,end_time=end))


def update_availability(org, volunteer_id, payload):
    scoped_record("volunteers", org, volunteer_id)
    expected = revision_payload(payload, {"weekly", "exceptions"})
    if not ({"weekly", "exceptions"} & payload.keys()):
        invalid({"body": "Provide weekly availability and/or exceptions."})
    zone = db.session.get(Organization, org).timezone
    changes = {section: validate_days(section, payload[section], zone) for section in ("weekly", "exceptions") if section in payload}
    try:
        organization = lock_inputs(org)
        bump_volunteer(org, volunteer_id, expected)
        changes = {section: validate_days(section, payload[section], organization.timezone) for section in changes}
        for section, definitions in changes.items():
            existing = {day.weekday if section == "weekly" else day.date: day for day in availability_days(org, volunteer_id)
                        if (day.weekday is not None) == (section == "weekly")}
            for key, day in existing.items():
                if key not in definitions:
                    db.session.execute(db.delete(AvailabilityInterval).where(AvailabilityInterval.organization_id == org, AvailabilityInterval.day_id == day.id))
                    db.session.delete(day)
            for key, intervals in definitions.items():
                day = existing.get(key)
                if day is None:
                    day = AvailabilityDay(organization_id=org, volunteer_id=volunteer_id, **{"weekday" if section == "weekly" else "date": key})
                    db.session.add(day); db.session.flush()
                old = {(item.start_time, item.end_time): item for item in day.intervals}
                for times, item in old.items():
                    if times not in intervals:
                        db.session.delete(item)
                for start, end in intervals:
                    if (start, end) not in old:
                        db.session.add(AvailabilityInterval(organization_id=org, day_id=day.id, start_time=start, end_time=end))
        db.session.commit()
        return availability_snapshot(org, volunteer_id)
    except Exception:
        db.session.rollback(); raise


def qualification_data(row):
    return {key: getattr(row, key) for key in ("id", "name", "description", "revision")}


def qualification_ids(org, ids):
    if not isinstance(ids, list) or len(ids) > 100 or any(not isinstance(key, str) for key in ids) or len(ids) != len(set(ids)):
        invalid({"qualification_ids": "Provide up to 100 distinct qualification IDs."})
    rows = db.session.scalars(db.select(Qualification).where(Qualification.organization_id == org, Qualification.id.in_(ids))).all() if ids else []
    if len(rows) != len(ids):
        invalid({"qualification_ids": "All qualifications must belong to this organization."})
    return rows


def replace_links(model, org, owner_field, owner_id, ids):
    existing = {item.qualification_id: item for item in db.session.scalars(db.select(model).where(model.organization_id == org, getattr(model, owner_field) == owner_id))}
    for key, item in existing.items():
        if key not in ids:
            db.session.delete(item)
    for key in ids:
        if key not in existing:
            db.session.add(model(organization_id=org, qualification_id=key, **{owner_field: owner_id}))


def volunteer_qualifications(org, volunteer_id):
    volunteer = scoped_record("volunteers", org, volunteer_id)
    rows = db.session.scalars(db.select(Qualification).join(VolunteerQualification,
        (VolunteerQualification.qualification_id == Qualification.id) & (VolunteerQualification.organization_id == Qualification.organization_id)).where(
        VolunteerQualification.organization_id == org, VolunteerQualification.volunteer_id == volunteer_id).order_by(Qualification.normalized_name)).all()
    return {"revision": volunteer.revision, "qualification_ids": [item.id for item in rows], "qualifications": [qualification_data(item) for item in rows]}


def update_volunteer_qualifications(org, volunteer_id, payload):
    scoped_record("volunteers", org, volunteer_id)
    expected = revision_payload(payload, {"qualification_ids"})
    rows = qualification_ids(org, payload.get("qualification_ids"))
    try:
        lock_inputs(org)
        bump_volunteer(org, volunteer_id, expected)
        replace_links(VolunteerQualification, org, "volunteer_id", volunteer_id, [item.id for item in rows])
        db.session.commit()
        return volunteer_qualifications(org, volunteer_id)
    except Exception:
        db.session.rollback(); raise


def save_qualification(org, actor, payload, key=None, record_id=None):
    if not isinstance(payload, dict):
        invalid({"body": "Expected a JSON object."})
    if record_id:
        expected = revision_payload(payload, {"name", "description"})
        current = db.session.scalar(db.select(Qualification).where(Qualification.organization_id == org, Qualification.id == record_id))
        if current is None:
            raise APIError(404, "not_found", "Resource not found.")
    elif payload.keys() - {"name", "description"}:
        invalid({key: "This field is not permitted." for key in payload.keys() - {"name", "description"}})
    values = {}
    for field, limit in (("name", 200), ("description", 5000)):
        if field not in payload and record_id:
            continue
        try:
            values[field] = text_field(field, payload.get(field), limit, required=field == "name")
            if field == "name":
                values[field] = " ".join(values[field].split())
                values["normalized_name"] = values[field].casefold()
        except ValueError as error:
            invalid({field: str(error)})
    if not values:
        invalid({"body": "Provide a name or description."})
    if not record_id:
        key, fingerprint = creation_identity(values, key, actor)
        existing = db.session.scalar(db.select(Qualification).where(Qualification.organization_id == org, Qualification.creation_key == key))
        if existing:
            if existing.creation_fingerprint != fingerprint:
                raise APIError(409, "idempotency_conflict", "This request already saved different values.")
            return existing, False
    try:
        lock_inputs(org)
        if record_id:
            result = db.session.execute(db.update(Qualification).where(Qualification.id == record_id, Qualification.organization_id == org,
                Qualification.revision == expected).values(**values, revision=expected + 1).execution_options(synchronize_session=False))
            if result.rowcount != 1:
                raise APIError(409, "stale_revision", "This qualification changed. Reload before saving.")
        else:
            current = Qualification(organization_id=org, creation_key=key, creation_fingerprint=fingerprint, **values)
            db.session.add(current)
        db.session.commit()
        return db.session.get(Qualification, record_id) if record_id else current, not bool(record_id)
    except IntegrityError:
        db.session.rollback()
        if not record_id:
            existing = db.session.scalar(db.select(Qualification).where(Qualification.organization_id == org, Qualification.creation_key == key))
            if existing:
                if existing.creation_fingerprint == fingerprint:
                    return existing, False
                raise APIError(409, "idempotency_conflict", "This request already saved different values.") from None
        raise APIError(409, "duplicate_qualification", "A qualification with this normalized name already exists.", {"name": "Choose a distinct qualification name."}) from None
    except Exception:
        db.session.rollback(); raise


def eligibility_preview(org, volunteer_id, event_id, role_id):
    volunteer = scoped_record("volunteers", org, volunteer_id)
    event = get_event(org, event_id)
    role = next((item for item in event.roles if item.id == role_id), None)
    if role is None:
        raise APIError(404, "not_found", "Resource not found.")
    days = availability_days(org, volunteer_id)
    held = set(volunteer_qualifications(org, volunteer_id)["qualification_ids"])
    required = db.session.scalars(db.select(Qualification).join(RoleQualification,
        (RoleQualification.qualification_id == Qualification.id) & (RoleQualification.organization_id == Qualification.organization_id)).where(
        RoleQualification.organization_id == org, RoleQualification.role_id == role.id)).all()
    availability = availability_for(volunteer, event, days)
    qualifications = qualifications_for(volunteer, role, held, required)
    return {"availability": availability, "qualifications": qualifications, "eligible": availability["available"] and qualifications["qualified"],
            "disclaimer": "Checks availability and qualifications only, not assignments, conflicts, signup, or selection."}
