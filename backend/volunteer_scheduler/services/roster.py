"""Coordinator roster persistence: validation, bounded queries, and conditional writes."""


from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import ContactAccount, VolunteerProfile
from ..security import APIError
from .validation import text_field
from .idempotency import creation_identity
from .scheduling_inputs import lock_inputs, guard_published_lifecycle

MODELS = {"contacts": ContactAccount, "volunteers": VolunteerProfile}


def invalid(fields):
    raise APIError(422, "validation_error", "Check the roster fields.", fields)


def validate_record(kind, payload, updating=False):
    if not isinstance(payload, dict):
        invalid({"body": "Expected a JSON object."})
    allowed = {"name", "email", "phone"} | ({"status", "contact_account_id", "email_notifications", "sms_notifications", "notes", "preferred_roles"} if kind == "volunteers" else set())
    errors = {key: "This field is not permitted." for key in payload.keys() - allowed - ({"revision"} if updating else set())}
    if errors:
        invalid(errors)
    values = {}
    for key, limit in {"name": 200, "email": 320, "phone": 40}.items():
        if key not in payload:
            if not updating and key == "name":
                errors[key] = "This field is required."
            elif not updating:
                values[key] = None
            continue
        try:
            values[key] = text_field(key, payload[key], limit, required=key == "name")
        except ValueError as error:
            errors[key] = str(error)
    if kind == "volunteers":
        if 'notes' in payload:
            try: values['notes']=text_field('notes',payload['notes'],5000)
            except ValueError as error: errors['notes']=str(error)
        if 'preferred_roles' in payload:
            roles=payload['preferred_roles']
            if not isinstance(roles,list) or len(roles)>30 or any(not isinstance(r,str) or not r.strip() or len(r)>200 for r in roles):
                errors['preferred_roles']='Use up to 30 nonempty role names, at most 200 characters each.'
            else: values['preferred_roles']=list(dict.fromkeys(r.strip() for r in roles))
        for key in ['email_notifications', 'sms_notifications']:
            if key in payload:
                if type(payload[key]) is not bool:
                    errors[key] = 'Choose true or false.'
                else:
                    values[key] = payload[key]
        if "status" in payload:
            if payload["status"] not in ("active", "inactive"):
                errors["status"] = "Choose active or inactive."
            else:
                values["status"] = payload["status"]
        elif not updating:
            values["status"] = "active"
        if "contact_account_id" in payload:
            contact_id = payload["contact_account_id"]
            if contact_id is not None and (not isinstance(contact_id, str) or not 1 <= len(contact_id) <= 36):
                errors["contact_account_id"] = "Choose a contact in this organization or null."
            else:
                values["contact_account_id"] = contact_id
        elif not updating:
            values["contact_account_id"] = None
    if updating:
        revision = payload.get("revision")
        if type(revision) is not int or not 1 <= revision <= 2147483646:
            errors["revision"] = "Provide the current positive integer revision."
        if not values:
            errors["body"] = "Provide at least one editable field."
    if errors:
        invalid(errors)
    return values


def scoped_record(kind, organization_id, record_id):
    model = MODELS[kind]
    record = db.session.scalar(db.select(model).where(model.organization_id == organization_id, model.id == record_id))
    if record is None:
        raise APIError(404, "not_found", "Resource not found.")
    return record


def check_contact(organization_id, values):
    contact_id = values.get("contact_account_id")
    if contact_id is not None:
        found = db.session.scalar(db.select(ContactAccount.id).where(
            ContactAccount.organization_id == organization_id, ContactAccount.id == contact_id))
        if found is None:
            invalid({"contact_account_id": "Choose an existing contact in this organization."})


def create_record(kind, organization_id, payload, key):
    values = validate_record(kind, payload)
    key, fingerprint = creation_identity(values, key)
    model = MODELS[kind]

    def replay():
        row = db.session.scalar(db.select(model).where(model.organization_id == organization_id, model.creation_key == key))
        if row is not None and row.creation_fingerprint != fingerprint:
            raise APIError(409, "idempotency_conflict", "This creation request already saved different values. Start a new request only if you intend to create another record.")
        return row

    existing = replay()
    if existing is not None:
        return existing, False
    try:
        if kind == "volunteers":
            lock_inputs(organization_id)
        check_contact(organization_id, values)
        row = model(organization_id=organization_id, creation_key=key, creation_fingerprint=fingerprint, **values)
        db.session.add(row)
        db.session.commit()
        return row, True
    except IntegrityError:
        db.session.rollback()
        existing = replay()
        if existing is not None:
            return existing, False
        raise APIError(409, "record_conflict", "The record could not be saved. Reload and check its relationships.") from None
    except Exception:
        db.session.rollback()
        raise


def edit_record(kind, organization_id, record_id, payload):
    values = validate_record(kind, payload, updating=True)
    model = MODELS[kind]
    scoped_record(kind, organization_id, record_id)
    try:
        if kind == "volunteers":
            lock_inputs(organization_id)
        check_contact(organization_id, values)
        result = db.session.execute(db.update(model).where(
            model.id == record_id, model.organization_id == organization_id,
            model.revision == payload["revision"],
        ).values(**values, revision=payload["revision"] + 1).execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise APIError(409, "stale_revision", "Another coordinator changed this record. Reload the latest version before saving.")
        if kind == "volunteers" and values.get("status") == "inactive":
            guard_published_lifecycle(organization_id, volunteer_id=record_id)
        db.session.commit()
        return db.session.get(model, record_id)
    except IntegrityError:
        db.session.rollback()
        raise APIError(409, "record_conflict", "The record could not be saved. Reload and check its relationships.") from None
    except Exception:
        db.session.rollback()
        raise


def page_records(kind, organization_id, args):
    model = MODELS[kind]
    try:
        limit, offset = int(args.get("limit", 50)), int(args.get("offset", 0))
        if not 1 <= limit <= 100 or not 0 <= offset <= 1000000:
            raise ValueError
    except (TypeError, ValueError):
        invalid({"page": "Use limit 1–100 and offset 0–1000000."})
    query = db.select(model).where(model.organization_id == organization_id)
    search = args.get("q", "").strip()
    if len(search) > 200:
        invalid({"q": "Use at most 200 characters."})
    if search:
        query = query.where(db.func.lower(model.name).contains(search.lower(), autoescape=True))
    if kind == "volunteers":
        status = args.get("status", "all")
        if status not in {"all", "active", "inactive"}:
            invalid({"status": "Choose active, inactive, or all."})
        if status != "all":
            query = query.where(model.status == status)
        contact = args.get("contact_account_id")
        if contact is not None:
            scoped_record("contacts", organization_id, contact)
            query = query.where(model.contact_account_id == contact)
    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    rows = db.session.scalars(query.order_by(db.func.lower(model.name), model.id).offset(offset).limit(limit)).all()
    return rows, {"limit": limit, "offset": offset, "total": total, "has_more": offset + len(rows) < total}
