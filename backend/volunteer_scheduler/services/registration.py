"""Public account creation using the existing credential and session policies."""

import re

from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import User
from ..security import APIError
from .authentication import start_session
from .validation import text_field

FIELDS = {"display_name", "email", "password", "password_confirmation"}
EMAIL = re.compile(r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*")


def validate_registration(payload):
    if not isinstance(payload, dict):
        raise APIError(422, "validation_error", "Check the account fields.",
                       {"body": "Expected a JSON object."})
    errors, values = {}, {}
    for key in payload.keys() - FIELDS:
        errors[key] = "This field is not permitted."
    for key, limit in [("display_name", 200), ("email", 320)]:
        try:
            values[key] = text_field(key, payload.get(key), limit, required=True)
        except ValueError as error:
            errors[key] = str(error)
    if "display_name" in values and any(ord(c) < 32 or ord(c) == 127 for c in values["display_name"]):
        errors["display_name"] = "Use a name without control characters."
    if "email" in values:
        email = values["email"]
        local, domain = email.split("@")
        if (not EMAIL.fullmatch(email) or local.startswith(".") or local.endswith(".")
                or ".." in local or len(local) > 64 or len(domain) > 253
                or any(len(label) > 63 or label.startswith("-") or label.endswith("-")
                       for label in domain.split("."))):
            errors["email"] = "Enter a valid email address."
    password = payload.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        errors["password"] = "Use a password with 12 to 128 characters."
    confirmation = payload.get("password_confirmation")
    if not isinstance(confirmation, str) or not confirmation:
        errors["password_confirmation"] = "Confirm your password."
    elif confirmation != password:
        errors["password_confirmation"] = "Passwords do not match."
    if errors:
        raise APIError(422, "validation_error", "Check the account fields.", errors)
    return {**values, "password": password}


def _duplicate_email():
    return APIError(409, "registration_unavailable", "Unable to create an account with these details. Try signing in or use a recovery code.",
                    {"email": "Unable to create an account with these details. Try signing in or use a recovery code."})


def register_account(payload):
    values = validate_registration(payload)
    email = values["email"]
    if db.session.scalar(db.select(User.id).where(User.email == email)) is not None:
        raise _duplicate_email()
    try:
        user = User(email=email, display_name=values["display_name"], status="active")
        user.set_password(values["password"])
        db.session.add(user)
        # The unique email constraint also catches concurrent registrations.
        db.session.flush()
        # Commits the user and revocable session together; no memberships or grants.
        start_session(user)
        return user
    except IntegrityError:
        db.session.rollback()
        if db.session.scalar(db.select(User.id).where(User.email == email)) is not None:
            raise _duplicate_email() from None
        raise
    except Exception:
        db.session.rollback()
        raise
