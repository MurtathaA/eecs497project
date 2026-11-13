"""Organization validation, atomic provisioning, and conditional updates."""

from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Event, Organization, OrganizationMembership
from ..models.common import normalized_email, timezone_name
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
        value = payload[key]
        if value is None and key not in REQUIRED:
            values[key] = None
            continue
        if not isinstance(value, str):
            errors[key] = "Expected text." if value is not None else "This field cannot be null."
            continue
        value = value.strip()
        if key in REQUIRED and not value:
            errors[key] = "This field is required."
        elif len(value) > limit:
            errors[key] = f"Use at most {limit} characters."
        else:
            try:
                if key == "timezone":
                    value = timezone_name(value)
                if key == "email" and value:
                    value = normalized_email(value)
                if key == "phone" and value and (not any(c.isdigit() for c in value) or any(c not in '+0123456789 ().-xX' for c in value)):
                    raise ValueError("Use a phone number with digits and standard punctuation.")
                values[key] = value if value or key in REQUIRED else None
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
        organization = Organization(**values)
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
            if has_events is not None:
                raise APIError(422, "validation_error", "Timezone changes are blocked while events exist.",
                               {"timezone": "This organization has events. Its timezone cannot be changed."})
        db.session.commit()
        return db.session.get(Organization, organization_id)
    except Exception:
        db.session.rollback()
        raise
