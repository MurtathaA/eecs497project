"""Organization validation, atomic provisioning, and conditional updates."""

from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import AvailabilityDay, Event, Organization, OrganizationMembership
from ..models.common import timezone_name
from .validation import text_field
from ..security import APIError

FIELD_LIMITS = {"name": 200, "description": 5000, "email": 320, "phone": 40, "location": 300, "timezone": 100}
REQUIRED = {"name", "timezone"}


def validate_organization(payload, *, updating=False):
    errors, values = {}, {}
    if not isinstance(payload, dict):
        raise APIError(422, "validation_error", "Check the organization fields.", {"body": "Expected a JSON object."})
    for key in payload.keys() - FIELD_LIMITS.keys() - ({"revision"} if updating else set()):
        errors[key] = "This field is not permitted."
    for key, limit in FIELD_LIMITS.items():
        if key not in payload:
            if not updating and key in REQUIRED:
                errors[key] = "This field is required."
            continue
        try:
            value = text_field(key, payload[key], limit, required=key in REQUIRED)
            values[key] = timezone_name(value) if key == "timezone" else value
        except ValueError as error:
            errors[key] = str(error)
    if updating:
        revision = payload.get("revision")
        if type(revision) is not int or revision < 1 or revision > 2147483646:
            errors["revision"] = "Provide the positive integer revision from the latest organization response."
        if not values and not errors:
            errors["body"] = "Provide at least one editable field."
    if errors:
        raise APIError(422, "validation_error", "Check the organization fields.", errors)
    return values


def create_organization(payload, user_id):
    values = validate_organization(payload)
    try:
        organization = Organization(owner_user_id=user_id, **values)
        db.session.add(organization)
        db.session.flush()
        membership = OrganizationMembership(organization_id=organization.id, user_id=user_id,
                                            role="coordinator", status="active")
        db.session.add(membership)
        db.session.commit()
        return organization, membership
    except IntegrityError:
        db.session.rollback()
        raise APIError(409, "organization_conflict", "Organization creation failed; no records were saved.") from None
    except Exception:
        db.session.rollback()
        raise


def edit_organization(organization_id, payload):
    values = validate_organization(payload, updating=True)
    expected = payload["revision"]
    try:
        # PostgreSQL locks this parent against concurrent writes/FK insertions.
        organization = db.session.scalar(db.select(Organization).where(
            Organization.id == organization_id).with_for_update())
        if organization is None:
            raise APIError(404, "not_found", "Resource not found.")
        result = db.session.execute(db.update(Organization).where(
            Organization.id == organization_id, Organization.revision == expected,
        ).values(**values, revision=expected + 1).execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise APIError(409, "stale_revision", "Another coordinator updated this organization. Reload the latest version before saving.")
        # UPDATE obtains SQLite's write lock before this query; rejected edits roll back.
        if "timezone" in values and values["timezone"] != organization.timezone:
            has_events = db.session.scalar(db.select(Event.id).where(Event.organization_id == organization_id).limit(1))
            has_availability = db.session.scalar(db.select(AvailabilityDay.id).where(AvailabilityDay.organization_id == organization_id).limit(1))
            if has_availability is not None:
                raise APIError(422, "validation_error", "Timezone changes are blocked while availability definitions exist.",
                               {"timezone": "This organization has availability definitions. Its timezone cannot be changed."})
            if has_events is not None:
                raise APIError(422, "validation_error", "Timezone changes are blocked while events exist.",
                               {"timezone": "This organization has events. Its timezone cannot be changed."})
        db.session.commit()
        return db.session.get(Organization, organization_id)
    except Exception:
        db.session.rollback()
        raise


def delete_organization(identity, actor, payload):
    from .scheduling_inputs import lock_inputs
    from .authentication import verify_credentials
    from ..models import User
    if not isinstance(payload,dict) or set(payload)!={'name','password','revision','confirm'}:
        raise APIError(422,'validation_error','Type the organization name and confirm your password and permanent deletion.')
    try:
        org=lock_inputs(identity)
        if org is None: raise APIError(404,'not_found','Resource not found.')
        if org.owner_user_id!=actor: raise APIError(403,'forbidden','Only the organization owner can delete it.')
        if payload['confirm'] is not True or payload['name']!=org.name or type(payload['revision']) is not int or payload['revision']!=org.revision:
            raise APIError(409,'confirmation_required','Reload settings and type the exact current organization name.')
        user=db.session.get(User,actor)
        password=payload['password']
        if not isinstance(password,str) or len(password)>128 or verify_credentials(user.email,password) is None:
            raise APIError(403,'reauthentication_failed','Your current password was not accepted.')
        # Reverse FK order covers every scoped child table; global identities and
        # their credentials/sessions/recovery codes have no organization column.
        for table in reversed(db.metadata.sorted_tables):
            if table.name!='organizations' and 'organization_id' in table.c:
                db.session.execute(table.delete().where(table.c.organization_id==identity))
        db.session.execute(Organization.__table__.delete().where(Organization.id==identity))
        db.session.commit()
    except IntegrityError:
        db.session.rollback();raise APIError(409,'deletion_conflict','The organization changed during deletion. No data was deleted; reload and try again.') from None
    except Exception: db.session.rollback();raise
