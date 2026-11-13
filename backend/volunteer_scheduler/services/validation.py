"""Shared text/contact policies for authenticated organization and roster forms."""

from ..models.common import normalized_email


def text_field(key, value, limit, *, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise ValueError("This field cannot be null." if value is None else "Expected text.")
    value = value.strip()
    if not value:
        if required:
            raise ValueError("This field is required.")
        return None
    if len(value) > limit:
        raise ValueError(f"Use at most {limit} characters.")
    if key == "email":
        value = normalized_email(value)
    if key == "phone" and (not any(c.isdigit() for c in value) or any(c not in '+0123456789 ().-xX' for c in value)):
        raise ValueError("Use a phone number with digits and standard punctuation.")
    return value
