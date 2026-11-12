"""Real credential/session/CSRF/permission checks on migrated isolated databases."""

from datetime import timedelta
import time

import pytest
from flask import jsonify
from itsdangerous import TimestampSigner, URLSafeTimedSerializer
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash

from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (
    AuthSession, ContactAccount, Event, Organization, OrganizationMembership,
    ProfileAccess, User, VolunteerProfile,
)
from volunteer_scheduler.models.common import utc_now
from volunteer_scheduler.models.user import PASSWORD_HASH_METHOD
from volunteer_scheduler.services.authorization import (
    authorized_profile, require_authenticated, require_coordinator, scoped_resource,
)

PASSWORD = "A long test-only passphrase!"


@pytest.fixture(scope="session")
def password_hash():
    return generate_password_hash(PASSWORD, method=PASSWORD_HASH_METHOD)


@pytest.fixture
def auth_app(app, password_hash):
    # These harness routes exercise production guards, never authentication bypasses.
    @app.route("/api/guard/<organization_id>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    @require_coordinator
    def guarded(organization_id):
        return jsonify(status="ok")

    @app.get("/api/profile/<organization_id>/<profile_id>")
    @require_authenticated
    def profile_guard(organization_id, profile_id):
        profile = authorized_profile(organization_id, profile_id)
        return jsonify(id=profile.id)

    @app.get("/api/event/<organization_id>/<event_id>")
    @require_authenticated
    def event_guard(organization_id, event_id):
        event = scoped_resource(Event, event_id, organization_id)
        return jsonify(id=event.id)

    result = app.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert db.session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        for org_id in ["org-a", "org-b", "org-c"]:
            db.session.add(Organization(id=org_id, name=org_id, timezone="America/New_York"))
        for user_id in ["alice", "bob", "outsider", "disabled", "legacy"]:
            db.session.add(User(
                id=user_id, email=f"{user_id}@example.org", display_name=user_id,
                status="inactive" if user_id == "disabled" else "active",
                password_hash=None if user_id == "legacy" else password_hash,
            ))
        db.session.flush()
        for user_id, org_id, role, status in [
            ("alice", "org-a", "coordinator", "active"),
            ("alice", "org-b", "volunteer", "active"),
            ("bob", "org-a", "volunteer", "active"),
            ("bob", "org-b", "coordinator", "inactive"),
            ("disabled", "org-a", "coordinator", "active"),
        ]:
            db.session.add(OrganizationMembership(
                id=f"{user_id}-{org_id}", user_id=user_id, organization_id=org_id, role=role, status=status,
            ))
        db.session.add(ContactAccount(id="household", name="Household", organization_id="org-a", email="bob@example.org"))
        db.session.flush()
        for profile_id, org_id in [("p1", "org-a"), ("p2", "org-a"), ("pb", "org-b")]:
            db.session.add(VolunteerProfile(
                id=profile_id, organization_id=org_id, name=profile_id,
                contact_account_id="household" if org_id == "org-a" else None,
            ))
        from datetime import date, time as local_time
        for event_id, org_id in [("ea", "org-a"), ("eb", "org-b")]:
            db.session.add(Event(id=event_id, organization_id=org_id, name=event_id,
                                 date=date(2026, 7, 15), start_time=local_time(9), end_time=local_time(12)))
        db.session.flush()
        db.session.add(ProfileAccess(id="grant", organization_id="org-a", user_id="bob", volunteer_profile_id="p1"))
        db.session.commit()
    return app


@pytest.fixture
def auth_client(auth_app):
    return auth_app.test_client()


def csrf(client, **kwargs):
    response = client.get("/api/auth/csrf", **kwargs)
    assert response.status_code == 200
    return response.json["csrf_token"]


def login(client, email="alice@example.org", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password},
                       headers={"X-CSRFToken": csrf(client)})


def change_membership(app, user="alice", org="org-a", **values):
    with app.app_context():
        member = db.session.get(OrganizationMembership, f"{user}-{org}")
        for key, value in values.items():
            setattr(member, key, value)
        db.session.commit()


def test_successful_login_normalization_persistence_and_me(auth_client, auth_app):
    response = login(auth_client, " ALICE@EXAMPLE.ORG ")
    assert response.status_code == 200
    expected = {"id": "alice", "email": "alice@example.org", "display_name": "alice", "status": "active"}
    assert response.json == {"user": expected}
    for _ in range(2):
        assert auth_client.get("/api/auth/me").json == {"user": expected}
    assert "no-store" in response.headers["Cache-Control"]
    assert PASSWORD.encode() not in response.data
    assert b"password_hash" not in response.data
    assert b"scrypt" not in response.data
    with auth_app.app_context():
        row = db.session.scalar(db.select(AuthSession))
        assert row.user_id == "alice"
        assert row.expires_at - row.created_at == timedelta(hours=8)
        with auth_client.session_transaction() as session:
            assert row.token_hash != session["_auth_token"]
            assert "email" not in session and "password" not in session and "role" not in session


@pytest.mark.parametrize("email,password", [
    ("alice@example.org", "wrong password"), ("unknown@example.org", PASSWORD),
    ("disabled@example.org", PASSWORD), ("legacy@example.org", PASSWORD),
    ("not-an-email", PASSWORD), ("alice@example.org", "x" * 129),
])
def test_invalid_credentials_are_generic(auth_client, email, password):
    response = login(auth_client, email, password)
    assert response.status_code == 401
    assert response.json == {"error": "invalid_credentials", "message": "Invalid email or password."}
    assert auth_client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("body", [None, [], {}, {"email": [], "password": PASSWORD}, {"email": "a@example.org", "password": 3}])
def test_login_input_validation(auth_client, body):
    response = auth_client.post("/api/auth/login", json=body, headers={"X-CSRFToken": csrf(auth_client)})
    assert response.status_code == 400
    assert response.json["error"] == "bad_request"


@pytest.mark.parametrize("path", ["/api/auth/me", "/api/organizations", "/api/organizations/org-a", "/api/organizations/org-a/memberships/me"])
def test_unauthenticated_get_rejected(auth_client, path):
    response = auth_client.get(path)
    assert response.status_code == 401
    assert response.json["error"] == "authentication_required"
    assert "Location" not in response.headers


def test_login_rotates_session_and_csrf(auth_client):
    old_token = csrf(auth_client)
    with auth_client.session_transaction() as session:
        session["untrusted_prelogin_state"] = "remove-me"
    response = auth_client.post("/api/auth/login", json={"email": "alice@example.org", "password": PASSWORD},
                                headers={"X-CSRFToken": old_token})
    assert response.status_code == 200
    with auth_client.session_transaction() as session:
        assert "untrusted_prelogin_state" not in session
    assert csrf(auth_client) != old_token
    assert auth_client.post("/api/auth/logout", headers={"X-CSRFToken": old_token}).status_code == 403
    assert auth_client.get("/api/auth/me").status_code == 200


def test_logout_revokes_cookie_replay_and_clears_session(auth_client, auth_app):
    assert login(auth_client).status_code == 200
    stolen_cookie = auth_client.get_cookie(auth_app.config["SESSION_COOKIE_NAME"]).value
    response = auth_client.post("/api/auth/logout", headers={"X-CSRFToken": csrf(auth_client)})
    assert response.status_code == 200
    with auth_client.session_transaction() as session:
        assert not session
    assert auth_client.get("/api/auth/me").status_code == 401
    auth_client.set_cookie(auth_app.config["SESSION_COOKIE_NAME"], stolen_cookie)
    assert auth_client.get("/api/auth/me").status_code == 401
    with auth_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(AuthSession)) == 0


def test_logout_keeps_other_browser_session(auth_app):
    first, second = auth_app.test_client(), auth_app.test_client()
    assert login(first).status_code == login(second).status_code == 200
    assert first.post("/api/auth/logout", headers={"X-CSRFToken": csrf(first)}).status_code == 200
    assert second.get("/api/auth/me").status_code == 200


def test_relogin_revokes_previous_browser_token(auth_client, auth_app):
    assert login(auth_client).status_code == 200
    old_cookie = auth_client.get_cookie(auth_app.config["SESSION_COOKIE_NAME"]).value
    assert login(auth_client, "bob@example.org").status_code == 200
    assert auth_client.get("/api/auth/me").json["user"]["id"] == "bob"
    replay = auth_app.test_client()
    replay.set_cookie(auth_app.config["SESSION_COOKIE_NAME"], old_cookie)
    assert replay.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("operation", ["disable", "password"])
def test_account_changes_revoke_sessions(auth_client, auth_app, operation):
    assert login(auth_client).status_code == 200
    with auth_app.app_context():
        user = db.session.get(User, "alice")
        if operation == "disable":
            user.status = "inactive"
        else:
            user.set_password("A changed test-only passphrase!")
        db.session.commit()
    assert auth_client.get("/api/auth/me").status_code == 401
    assert auth_client.get("/api/organizations").status_code == 401


def test_inactive_user_is_checked_even_after_raw_sql_change(auth_client, auth_app):
    assert login(auth_client).status_code == 200
    with auth_app.app_context():
        db.session.execute(text("UPDATE users SET status = 'inactive' WHERE id = 'alice'"))
        db.session.commit()
    assert auth_client.get("/api/auth/me").status_code == 401


def test_expired_server_session_is_rejected(auth_client, auth_app):
    assert login(auth_client).status_code == 200
    with auth_app.app_context():
        row = db.session.scalar(db.select(AuthSession))
        row.created_at = utc_now() - timedelta(hours=10)
        row.expires_at = utc_now() - timedelta(hours=1)
        db.session.commit()
    assert auth_client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/logout"])
@pytest.mark.parametrize("token", [None, "invalid"])
def test_login_and_logout_require_csrf(auth_client, path, token):
    if path.endswith("logout"):
        assert login(auth_client).status_code == 200
    headers = {} if token is None else {"X-CSRFToken": token}
    response = auth_client.post(path, json={"email": "alice@example.org", "password": PASSWORD}, headers=headers)
    assert response.status_code == 403
    assert response.json == {"error": "csrf_failed", "message": "CSRF validation failed."}


def test_tokens_are_session_bound(auth_app):
    first, second = auth_app.test_client(), auth_app.test_client()
    first_token, second_token = csrf(first), csrf(second)
    assert first_token != second_token
    assert second.post("/api/auth/login", json={"email": "alice@example.org", "password": PASSWORD},
                       headers={"X-CSRFToken": first_token}).status_code == 403


def test_expired_csrf_rejected(auth_client, auth_app):
    csrf(auth_client)
    with auth_client.session_transaction() as session:
        raw = session["csrf_token"]

    class OldSigner(TimestampSigner):
        def get_timestamp(self):
            return int(time.time()) - 7200

    old_token = URLSafeTimedSerializer(auth_app.secret_key, salt="wtf-csrf-token", signer=OldSigner).dumps(raw)
    response = auth_client.post("/api/auth/login", json={"email": "alice@example.org", "password": PASSWORD},
                                headers={"X-CSRFToken": old_token})
    assert response.status_code == 403


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_future_unsafe_routes_protected_by_default(auth_client, method):
    assert login(auth_client).status_code == 200
    assert auth_client.open("/api/guard/org-a", method=method).status_code == 403
    assert auth_client.open("/api/guard/org-a", method=method,
                            headers={"X-CSRFToken": csrf(auth_client)}).status_code == 200


@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"}, {"Origin": "null"},
    {"Referer": "http://evil.example/page"}, {"Origin": "http://localhost:9999"},
])
def test_origin_and_referer_reject_cross_origin_requests(auth_client, headers):
    response = auth_client.post("/api/auth/login", json={"email": "alice@example.org", "password": PASSWORD},
                                headers={"X-CSRFToken": csrf(auth_client), **headers})
    assert response.status_code == 403
    assert response.json["error"] == "csrf_failed"


def test_same_origin_header_is_accepted(auth_client):
    response = auth_client.post("/api/auth/login", json={"email": "alice@example.org", "password": PASSWORD},
                                headers={"X-CSRFToken": csrf(auth_client), "Origin": "http://localhost"})
    assert response.status_code == 200


def test_https_requires_same_origin_referrer(auth_client):
    token = csrf(auth_client, base_url="https://localhost")
    response = auth_client.post("/api/auth/login", base_url="https://localhost",
                                json={"email": "alice@example.org", "password": PASSWORD},
                                headers={"X-CSRFToken": token})
    assert response.status_code == 403
    response = auth_client.post("/api/auth/login", base_url="https://localhost",
                                json={"email": "alice@example.org", "password": PASSWORD},
                                headers={"X-CSRFToken": token, "Referer": "https://localhost/login"})
    assert response.status_code == 200


def test_organization_list_and_membership_derive_from_database(auth_client):
    assert login(auth_client).status_code == 200
    response = auth_client.get("/api/organizations")
    assert {row["id"] for row in response.json["organizations"]} == {"org-a", "org-b"}
    assert auth_client.get("/api/organizations/org-a").status_code == 200
    assert auth_client.get("/api/organizations/org-b").status_code == 200
    response = auth_client.get("/api/organizations/org-a/memberships/me")
    assert response.json["membership"] == {
        "id": "alice-org-a", "user_id": "alice", "organization_id": "org-a",
        "role": "coordinator", "status": "active",
    }
    assert "volunteer_profiles" not in auth_client.get("/api/organizations/org-a").json["organization"]


@pytest.mark.parametrize("path", [
    "/api/organizations/org-c", "/api/organizations/missing",
    "/api/organizations/org-c/memberships/me", "/api/guard/org-c",
])
def test_unrelated_and_nonexistent_organizations_are_concealed(auth_client, path):
    assert login(auth_client).status_code == 200
    response = auth_client.get(path)
    assert response.status_code == 404
    assert response.json == {"error": "not_found", "message": "Resource not found."}


def test_volunteer_role_and_inactive_membership(auth_client):
    assert login(auth_client, "bob@example.org").status_code == 200
    assert auth_client.get("/api/organizations/org-a").status_code == 200
    assert auth_client.get("/api/guard/org-a?role=coordinator").status_code == 403
    assert auth_client.get("/api/organizations/org-b").status_code == 404
    assert [row["id"] for row in auth_client.get("/api/organizations").json["organizations"]] == ["org-a"]


def test_multi_organization_roles_stay_scoped(auth_client):
    assert login(auth_client).status_code == 200
    assert auth_client.get("/api/guard/org-a").status_code == 200
    assert auth_client.get("/api/guard/org-b").status_code == 403
    assert auth_client.get("/api/guard/org-c").status_code == 404


def test_role_changes_are_effective_next_request(auth_client, auth_app):
    assert login(auth_client).status_code == 200
    assert auth_client.get("/api/guard/org-a").status_code == 200
    change_membership(auth_app, role="volunteer")
    assert auth_client.get("/api/guard/org-a").status_code == 403
    assert auth_client.get("/api/organizations/org-a/memberships/me").json["membership"]["role"] == "volunteer"


@pytest.mark.parametrize("operation", ["inactive", "remove"])
def test_membership_revocation_is_effective_next_request(auth_client, auth_app, operation):
    assert login(auth_client).status_code == 200
    with auth_app.app_context():
        membership = db.session.get(OrganizationMembership, "alice-org-a")
        if operation == "inactive":
            membership.status = "inactive"
        else:
            db.session.delete(membership)
        db.session.commit()
    assert auth_client.get("/api/organizations/org-a").status_code == 404
    assert [row["id"] for row in auth_client.get("/api/organizations").json["organizations"]] == ["org-b"]


def test_client_supplied_ids_and_roles_do_not_grant_access(auth_client):
    assert login(auth_client, "bob@example.org").status_code == 200
    response = auth_client.get("/api/organizations/org-c?organization_id=org-a&role=coordinator",
                               headers={"X-Organization-ID": "org-a", "X-Role": "coordinator"})
    assert response.status_code == 404


def test_explicit_profile_grant_and_contact_email_separation(auth_client):
    assert login(auth_client, "bob@example.org").status_code == 200
    assert auth_client.get("/api/profile/org-a/p1").json == {"id": "p1"}
    # Same household, same contact email, same organization: still no grant for p2.
    assert auth_client.get("/api/profile/org-a/p2").status_code == 404
    assert auth_client.get("/api/profile/org-a/pb").status_code == 404
    assert auth_client.get("/api/profile/org-b/pb").status_code == 404


def test_profile_grant_needs_active_membership_and_revocation_is_live(auth_client, auth_app):
    assert login(auth_client, "bob@example.org").status_code == 200
    with auth_app.app_context():
        db.session.delete(db.session.get(ProfileAccess, "grant"))
        db.session.commit()
    assert auth_client.get("/api/profile/org-a/p1").status_code == 404


def test_inactive_membership_denies_existing_profile_grant(auth_client, auth_app):
    assert login(auth_client, "bob@example.org").status_code == 200
    change_membership(auth_app, user="bob", status="inactive")
    assert auth_client.get("/api/profile/org-a/p1").status_code == 404


def test_coordinators_manage_only_their_organization_profiles(auth_client):
    assert login(auth_client).status_code == 200
    assert auth_client.get("/api/profile/org-a/p2").status_code == 200
    assert auth_client.get("/api/profile/org-a/pb").status_code == 404
    # Alice is a volunteer in B and needs an explicit grant there.
    assert auth_client.get("/api/profile/org-b/pb").status_code == 404


def test_resource_ownership_uses_organization_and_resource_id(auth_client):
    assert login(auth_client).status_code == 200
    assert auth_client.get("/api/event/org-a/ea").status_code == 200
    assert auth_client.get("/api/event/org-a/eb").status_code == 404
    assert auth_client.get("/api/event/org-c/ea").status_code == 404


def test_authenticated_user_without_memberships_has_empty_list(auth_client):
    assert login(auth_client, "outsider@example.org").status_code == 200
    assert auth_client.get("/api/organizations").json == {"organizations": []}


def test_cli_provisions_hash_without_echoing_password(auth_app):
    result = auth_app.test_cli_runner().invoke(
        args=["auth", "create-user", "--email", " New@Example.org ", "--display-name", "New User"],
        input=PASSWORD + "\n" + PASSWORD + "\n",
    )
    assert result.exit_code == 0, result.output
    assert PASSWORD not in result.output
    assert "scrypt" not in result.output
    with auth_app.app_context():
        user = db.session.scalar(db.select(User).where(User.email == "new@example.org"))
        assert user.password_hash.startswith("scrypt:32768:8:1$")
        assert user.password_hash != PASSWORD
        assert user.check_password(PASSWORD)
        assert not user.check_password("wrong password")
    client = auth_app.test_client()
    assert login(client, "new@example.org").status_code == 200
    duplicate = auth_app.test_cli_runner().invoke(
        args=["auth", "create-user", "--email", "NEW@example.org", "--display-name", "Duplicate"],
    )
    assert duplicate.exit_code != 0
    assert "already exists" in duplicate.output


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_cli_rejects_invalid_passwords(auth_app, password):
    result = auth_app.test_cli_runner().invoke(
        args=["auth", "create-user", "--email", "new@example.org", "--display-name", "New User"],
        input=password + "\n" + password + "\n",
    )
    assert result.exit_code != 0
    assert password not in result.output
    with auth_app.app_context():
        assert db.session.scalar(db.select(User).where(User.email == "new@example.org")) is None


def test_cli_grants_only_existing_users_and_organizations(auth_app):
    runner = auth_app.test_cli_runner()
    args = ["auth", "grant-coordinator", "--email", "outsider@example.org", "--organization-id", "org-a"]
    assert runner.invoke(args=args).exit_code == 0
    assert runner.invoke(args=args).exit_code != 0
    assert runner.invoke(args=["auth", "grant-coordinator", "--email", "missing@example.org", "--organization-id", "org-a"]).exit_code != 0
    assert runner.invoke(args=["auth", "grant-coordinator", "--email", "outsider@example.org", "--organization-id", "missing"]).exit_code != 0


@pytest.mark.parametrize("secret", [None, "", "dev", "short"])
def test_production_requires_strong_external_secret(monkeypatch, secret):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    if secret is not None:
        monkeypatch.setenv("SECRET_KEY", secret)
    with pytest.raises(ValueError, match="SECRET_KEY"):
        create_app({"TESTING": True})


def test_production_cookie_and_security_defaults(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "test-only-production-key-of-at-least-32-characters")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    monkeypatch.setenv("RATELIMIT_STORAGE_URI", "redis://localhost:6379/0")
    app = create_app({"TESTING": True})
    response = app.test_client().get("/api/auth/csrf", base_url="https://localhost")
    cookie = response.headers["Set-Cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert cookie.startswith("__Host-")
    assert "Domain=" not in cookie
    assert app.config["SESSION_REFRESH_EACH_REQUEST"] is False
    assert app.config["WTF_CSRF_ENABLED"] is True
    assert "Access-Control-Allow-Origin" not in response.headers


@pytest.mark.parametrize("override", [{"SESSION_COOKIE_SECURE": False}, {"WTF_CSRF_ENABLED": False}, {"DEBUG": True}])
def test_production_rejects_insecure_overrides(override):
    with pytest.raises(ValueError):
        create_app({"TESTING": True, "APP_ENV": "production", "SECRET_KEY": "x" * 40, **override})


def test_auth_migration_preserves_existing_users(tmp_path):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'upgrade.sqlite3'}"})
    runner = app.test_cli_runner()
    assert runner.invoke(args=["db", "upgrade", "0001_core"]).exit_code == 0
    with app.app_context():
        db.session.execute(text("INSERT INTO users (id, email, display_name) VALUES ('existing', 'existing@example.org', 'Existing')"))
        db.session.commit()
    result = runner.invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        user = db.session.get(User, "existing")
        assert user.email == "existing@example.org" and user.password_hash is None
        assert "auth_sessions" in inspect(db.engine).get_table_names()
    assert login(app.test_client(), "existing@example.org").status_code == 401


def test_cli_sets_password_for_legacy_users_and_revokes_active_sessions(auth_app, auth_client):
    result = auth_app.test_cli_runner().invoke(
        args=["auth", "set-password", "--email", "legacy@example.org"],
        input=PASSWORD + "\n" + PASSWORD + "\n",
    )
    assert result.exit_code == 0 and PASSWORD not in result.output
    assert login(auth_client, "legacy@example.org").status_code == 200
    replacement = "A replacement test-only passphrase!"
    result = auth_app.test_cli_runner().invoke(
        args=["auth", "set-password", "--email", "legacy@example.org"],
        input=replacement + "\n" + replacement + "\n",
    )
    assert result.exit_code == 0 and replacement not in result.output
    assert auth_client.get("/api/auth/me").status_code == 401
    assert login(auth_client, "legacy@example.org", PASSWORD).status_code == 401
    assert login(auth_client, "legacy@example.org", replacement).status_code == 200


def test_login_never_logs_password_or_hash(auth_app, auth_client, caplog, password_hash):
    assert login(auth_client).status_code == 200
    assert PASSWORD not in caplog.text
    assert password_hash not in caplog.text


def test_tampered_cookie_is_rejected(auth_app, auth_client):
    assert login(auth_client).status_code == 200
    cookie_name = auth_app.config["SESSION_COOKIE_NAME"]
    cookie = auth_client.get_cookie(cookie_name).value
    auth_client.set_cookie(cookie_name, cookie + "tampered")
    assert auth_client.get("/api/auth/me").status_code == 401


def test_csrf_expiry_can_be_recovered_without_losing_login(auth_client):
    assert login(auth_client).status_code == 200
    assert auth_client.post("/api/auth/logout", headers={"X-CSRFToken": "expired-or-invalid"}).status_code == 403
    assert auth_client.get("/api/auth/me").status_code == 200
    assert auth_client.post("/api/auth/logout", headers={"X-CSRFToken": csrf(auth_client)}).status_code == 200


def test_prune_command_only_removes_expired_auth_sessions(auth_app, auth_client):
    assert login(auth_client).status_code == 200
    with auth_app.app_context():
        db.session.add(AuthSession(token_hash="e" * 64, user_id="alice",
                                   created_at=utc_now() - timedelta(hours=10),
                                   expires_at=utc_now() - timedelta(hours=1)))
        db.session.commit()
    result = auth_app.test_cli_runner().invoke(args=["auth", "prune-sessions"])
    assert result.exit_code == 0
    assert "Removed 1" in result.output
    assert auth_client.get("/api/auth/me").status_code == 200
    with auth_app.app_context():
        assert db.session.get(Organization, "org-a") is not None
        assert db.session.get(User, "alice") is not None


def test_unsupported_legacy_password_hash_returns_generic_failure(auth_client, auth_app):
    with auth_app.app_context():
        db.session.get(User, "legacy").password_hash = "unsupported$salt$hash"
        db.session.commit()
    response = login(auth_client, "legacy@example.org")
    assert response.status_code == 401
    assert response.json == {"error": "invalid_credentials", "message": "Invalid email or password."}
