"""Credential verification and revocable session lifecycle, without HTTP routes."""

import hashlib
import secrets
from functools import lru_cache

from flask import current_app, session
from flask_login import login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import AuthSession, User
from ..models.common import normalized_email, utc_now
from ..models.user import PASSWORD_HASH_METHOD


def token_digest(token):
    # Random 256-bit tokens need a digest, not an expensive password KDF.
    return hashlib.sha256(token.encode()).hexdigest()


@lru_cache(maxsize=1)
def _dummy_hash():
    return generate_password_hash(secrets.token_urlsafe(32), method=PASSWORD_HASH_METHOD)


def verify_credentials(email, password):
    try:
        email = normalized_email(email)
    except ValueError:
        email = None
    user = db.session.scalar(db.select(User).where(User.email == email)) if email else None
    stored_hash = user.password_hash if user and user.password_hash else _dummy_hash()
    try:
        valid = check_password_hash(stored_hash, password)
    except ValueError:
        # An unsupported legacy hash must not reveal account state or permit login.
        check_password_hash(_dummy_hash(), password)
        valid = False
    return user if user and user.is_active and user.password_hash and valid else None


def load_session_user(user_id):
    token = session.get("_auth_token")
    if not isinstance(token, str) or len(token) > 128:
        return None
    active_session = db.session.get(AuthSession, token_digest(token))
    user = db.session.get(User, user_id) if active_session else None
    if (active_session is None or active_session.user_id != user_id
            or active_session.expires_at <= utc_now() or user is None or not user.is_active):
        if active_session is not None:
            db.session.delete(active_session)
            db.session.commit()
        session.clear()
        return None
    return user


def start_session(user):
    # Reauthentication replaces only this browser's session, including its CSRF secret.
    old_token = session.get("_auth_token")
    if isinstance(old_token, str):
        db.session.execute(db.delete(AuthSession).where(AuthSession.token_hash == token_digest(old_token)))
    token = secrets.token_urlsafe(32)
    now = utc_now()
    db.session.add(AuthSession(
        token_hash=token_digest(token), user_id=user.id, created_at=now,
        expires_at=now + current_app.config["PERMANENT_SESSION_LIFETIME"],
    ))
    db.session.commit()
    session.clear()
    session["_auth_token"] = token
    if not login_user(user, remember=False, fresh=True):
        from ..security import APIError

        end_session()
        raise APIError(401, "invalid_credentials", "Invalid email or password.")
    session.permanent = True


def end_session():
    token = session.get("_auth_token")
    if isinstance(token, str):
        db.session.execute(db.delete(AuthSession).where(AuthSession.token_hash == token_digest(token)))
        db.session.commit()
    logout_user()
    session.clear()


def public_user(user):
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "status": user.status}
