"""Registration, real session lifecycle and tenant isolation on migrated databases."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from test_auth import auth_app, auth_client, password_hash, csrf, login, PASSWORD
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import AuthSession, ContactAccount, OrganizationMembership, ProfileAccess, User, VolunteerProfile


def account(**changes):
    return {"display_name": "New Coordinator", "email": "new@example.org",
            "password": PASSWORD, "password_confirmation": PASSWORD, **changes}


def write(client, path, body=None, method="POST", **kwargs):
    return client.open(path, method=method, json=body,
                       headers={"X-CSRFToken": csrf(client), "Idempotency-Key": str(uuid4())}, **kwargs)


def register(client, **changes):
    return write(client, "/api/auth/register", account(**changes))


def test_register_hashes_persists_and_automatically_logs_in(auth_client, auth_app, caplog):
    old_csrf = csrf(auth_client)
    with auth_client.session_transaction() as session:
        session["untrusted_prelogin_state"] = "discard"
    response = register(auth_client, email=" NEW@Example.org ", display_name="  New Coordinator  ")
    assert response.status_code == 201, response.json
    user = response.json["user"]
    assert user == {"id": user["id"], "email": "new@example.org", "display_name": "New Coordinator", "status": "active"}
    assert response.headers["Location"] == "/api/auth/me"
    assert response.headers["Cache-Control"] == "no-store"
    assert auth_client.get("/api/auth/me").json == {"user": user}
    assert auth_client.get("/api/organizations").json == {"organizations": []}
    assert csrf(auth_client) != old_csrf
    assert auth_client.post("/api/auth/logout", headers={"X-CSRFToken": old_csrf}).status_code == 403
    with auth_client.session_transaction() as session:
        assert "untrusted_prelogin_state" not in session
        assert not {"password", "password_confirmation", "email", "role"} & session.keys()
    with auth_app.app_context():
        saved = db.session.get(User, user["id"])
        assert saved.password_hash.startswith("scrypt:32768:8:1$")
        assert saved.check_password(PASSWORD)
        assert not saved.check_password("wrong password")
        assert db.session.scalar(db.select(AuthSession.user_id)) == saved.id
        assert db.session.scalar(db.select(OrganizationMembership).where(OrganizationMembership.user_id == saved.id)) is None
        assert db.session.scalar(db.select(ProfileAccess).where(ProfileAccess.user_id == saved.id)) is None
        assert saved.password_hash not in caplog.text
    assert PASSWORD not in caplog.text and PASSWORD.encode() not in response.data
    assert b"password_hash" not in response.data


def test_new_user_can_create_manage_logout_and_log_back_in(auth_client, auth_app):
    user_id = register(auth_client).json["user"]["id"]
    created = write(auth_client, "/api/organizations", {"name": "First Community", "timezone": "UTC"})
    assert created.status_code == 201, created.json
    org = created.json["organization"]
    assert created.json["membership"]["user_id"] == user_id
    assert created.json["membership"]["role"] == "coordinator"
    path = f'/api/organizations/{org["id"]}'
    edited = write(auth_client, path, {"revision": org["revision"], "name": "My Community"}, "PATCH")
    assert edited.status_code == 200
    cookie = auth_client.get_cookie(auth_app.config["SESSION_COOKIE_NAME"]).value
    assert write(auth_client, "/api/auth/logout").status_code == 200
    assert auth_client.get("/api/auth/me").status_code == 401
    replay = auth_app.test_client()
    replay.set_cookie(auth_app.config["SESSION_COOKIE_NAME"], cookie)
    assert replay.get("/api/auth/me").status_code == 401
    # A separate browser verifies persisted credentials, without registration state.
    fresh = auth_app.test_client()
    assert login(fresh, "new@example.org", "wrong password").status_code == 401
    assert login(fresh, "NEW@example.org").json["user"]["id"] == user_id
    assert fresh.get(path).json["organization"]["name"] == "My Community"


@pytest.mark.parametrize("email", ["alice@example.org", " ALICE@EXAMPLE.ORG ", "disabled@example.org", "legacy@example.org"])
def test_existing_accounts_cannot_be_claimed_or_changed(auth_client, auth_app, email):
    with auth_app.app_context():
        existing = db.session.scalar(db.select(User).where(User.email == email.strip().lower()))
        before = (existing.id, existing.display_name, existing.password_hash, existing.status)
    response = register(auth_client, email=email)
    assert response.status_code == 409 and response.json["error"] == "registration_unavailable"
    assert "email" in response.json["fields"]
    assert auth_client.get("/api/auth/me").status_code == 401
    with auth_app.app_context():
        existing = db.session.get(User, before[0])
        assert (existing.id, existing.display_name, existing.password_hash, existing.status) == before
        assert db.session.scalar(db.select(db.func.count()).select_from(User)) == 5
        assert db.session.scalar(db.select(db.func.count()).select_from(AuthSession)) == 0


@pytest.mark.parametrize("field,value", [
    ("display_name", None), ("display_name", " "), ("display_name", []),
    ("display_name", "x" * 201), ("display_name", "A\x00B"),
    ("email", None), ("email", ""), ("email", 123), ("email", "not-email"),
    ("email", "one@@example.org"), ("email", "a b@example.org"), ("email", "é@example.org"),
    ("email", "a<@example.org"), ("email", "a..b@example.org"), ("email", "a@-example.org"),
    ("email", "x" * 321 + "@example.org"),
    ("password", None), ("password", []), ("password", "short"), ("password", "x" * 129),
    ("password_confirmation", None), ("password_confirmation", []),
    ("password_confirmation", ""), ("password_confirmation", "A different valid passphrase"),
])
def test_invalid_fields_do_not_create_user_or_session(auth_client, auth_app, field, value):
    response = register(auth_client, **{field: value})
    assert response.status_code == 422, response.json
    assert response.json["error"] == "validation_error" and field in response.json["fields"]
    assert auth_client.get("/api/auth/me").status_code == 401
    with auth_app.app_context():
        assert db.session.scalar(db.select(User).where(User.email == "new@example.org")) is None
        assert db.session.scalar(db.select(AuthSession)) is None


@pytest.mark.parametrize("field", ["display_name", "email", "password", "password_confirmation"])
def test_required_fields_must_be_present(auth_client, field):
    payload = account()
    del payload[field]
    response = write(auth_client, "/api/auth/register", payload)
    assert response.status_code == 422 and field in response.json["fields"]


@pytest.mark.parametrize("payload", [None, [], "text", 7])
def test_registration_requires_a_json_object(auth_client, payload):
    response = write(auth_client, "/api/auth/register", payload)
    assert response.status_code == 422 and "body" in response.json["fields"]


@pytest.mark.parametrize("field,value", [
    ("role", "admin"), ("is_admin", True), ("status", "active"), ("id", "alice"),
    ("organization_id", "org-a"), ("memberships", [{"organization_id": "org-a", "role": "coordinator"}]),
    ("profile_access", ["p1"]), ("password_hash", "chosen hash"),
])
def test_registration_cannot_assign_privileges_or_access(auth_client, field, value):
    response = register(auth_client, **{field: value})
    assert response.status_code == 422 and field in response.json["fields"]
    assert auth_client.get("/api/auth/me").status_code == 401


def test_csrf_origin_request_size_and_existing_sessions(auth_client):
    assert auth_client.post("/api/auth/register", json=account()).status_code == 403
    token = csrf(auth_client)
    for header in ("Origin", "Referer"):
        response = auth_client.post("/api/auth/register", json=account(),
                                    headers={"X-CSRFToken": token, header: "https://other.example.org"})
        assert response.status_code == 403
    response = write(auth_client, "/api/auth/register", account(display_name="x" * 20000))
    assert response.status_code == 413
    assert login(auth_client).status_code == 200
    assert register(auth_client).json["error"] == "already_authenticated"
    assert auth_client.get("/api/auth/me").json["user"]["id"] == "alice"


@pytest.mark.parametrize("password", ["x" * 12, "x" * 128, "  A spaced passphrase  ", "🔑" * 12])
def test_password_policy_boundaries_and_no_trimming(auth_client, password):
    assert register(auth_client, password=password, password_confirmation=password).status_code == 201
    assert write(auth_client, "/api/auth/logout").status_code == 200
    assert login(auth_client, "new@example.org", password).status_code == 200


def test_matching_contact_and_profile_email_never_grants_membership(auth_client, auth_app):
    with auth_app.app_context():
        db.session.get(ContactAccount, "household").email = "new@example.org"
        db.session.get(VolunteerProfile, "p1").email = "new@example.org"
        db.session.commit()
    assert register(auth_client).status_code == 201
    assert auth_client.get("/api/organizations").json == {"organizations": []}
    assert auth_client.get("/api/organizations/org-a/portal/profiles").status_code == 404
    assert auth_client.get("/api/organizations/org-a/volunteers/p1").status_code == 404
    # Existing data and credentials remain usable.
    existing = auth_app.test_client()
    assert login(existing).status_code == 200
    assert existing.get("/api/organizations/org-a/volunteers/p1").status_code == 200


def test_independently_registered_users_have_isolated_organizations_and_data(auth_client, auth_app):
    clients = [auth_client, auth_app.test_client()]
    records = []
    for index, client in enumerate(clients):
        assert register(client, email=f"independent{index}@example.org").status_code == 201
        org = write(client, "/api/organizations", {"name": f"Community {index}", "timezone": "UTC"}).json["organization"]
        base = f'/api/organizations/{org["id"]}'
        volunteer = write(client, base + "/volunteers", {"name": f"Private person {index}"})
        assert volunteer.status_code == 201, volunteer.json
        event = write(client, base + "/events", {
            "name": f"Private event {index}", "date": "2099-07-15", "start_time": "09:00", "end_time": "12:00",
            "status": "open", "location": "Community Hall", "roles": [{"name": "Helper", "required_count": 1}],
        })
        assert event.status_code == 201, event.json
        draft = write(client, base + "/scheduling/drafts", {"event_ids": [event.json["event"]["id"]]})
        assert draft.status_code == 200, draft.json
        records.append((org, volunteer.json["volunteer"], event.json["event"], draft.json["draft"]))
    for index, client in enumerate(clients):
        own, foreign = records[index], records[1 - index]
        assert [o["id"] for o in client.get("/api/organizations").json["organizations"]] == [own[0]["id"]]
        base = f'/api/organizations/{foreign[0]["id"]}'
        for suffix in ["", "/memberships/me", "/volunteers", f'/volunteers/{foreign[1]["id"]}',
                       "/events", f'/events/{foreign[2]["id"]}', "/contacts", "/scheduling",
                       "/scheduling/published", f'/scheduling/drafts/{foreign[3]["id"]}', "/portal/profiles"]:
            assert client.get(base + suffix).status_code == 404, suffix
        assert write(client, base, {"revision": 1, "name": "Takeover"}, "PATCH").status_code == 404
        assert write(client, base + "/volunteers", {"name": "Injected"}).status_code == 404
        own_base = f'/api/organizations/{own[0]["id"]}'
        assert client.get(own_base + f'/volunteers/{foreign[1]["id"]}').status_code == 404
        assert client.get(own_base + f'/events/{foreign[2]["id"]}').status_code == 404
        assert client.get(own_base + f'/scheduling/drafts/{foreign[3]["id"]}').status_code == 404


def test_session_write_failure_rolls_back_new_account(auth_client, auth_app):
    with auth_app.app_context():
        db.session.execute(text("""CREATE TRIGGER reject_registration_session BEFORE INSERT ON auth_sessions
            BEGIN SELECT RAISE(ABORT, 'session rejected'); END"""))
        db.session.commit()
    with pytest.raises(IntegrityError):
        register(auth_client)
    with auth_app.app_context():
        assert db.session.scalar(db.select(User).where(User.email == "new@example.org")) is None
        assert db.session.scalar(db.select(AuthSession)) is None
    assert auth_client.get("/api/auth/me").status_code == 401


def test_success_duplicate_and_invalid_registration_share_the_rate_limit(auth_app):
    auth_app.config["REGISTRATION_RATE_LIMIT"] = "3 per minute"
    assert register(auth_app.test_client()).status_code == 201
    assert register(auth_app.test_client()).status_code == 409
    client = auth_app.test_client()
    assert write(client, "/api/auth/register", {}).status_code == 422
    result = register(client, email="another@example.org")
    assert result.status_code == 429 and "Retry-After" in result.headers
    with auth_app.app_context():
        assert db.session.scalar(db.select(User).where(User.email == "another@example.org")) is None


def test_concurrent_duplicate_registration_is_enforced_by_database(tmp_path, monkeypatch):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'registration.sqlite3'}"})
    result = app.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    barrier = Barrier(2)
    original = User.set_password

    def synchronized_hash(user, password):
        original(user, password)
        # Both requests passed the duplicate precheck before either INSERT occurs.
        barrier.wait(timeout=10)

    monkeypatch.setattr(User, "set_password", synchronized_hash)

    def attempt(email):
        client = app.test_client()
        response = register(client, email=email)
        return response.status_code, client.get("/api/auth/me").status_code

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ["new@example.org", "NEW@example.org"]))
        assert sorted(results) == [(201, 200), (409, 401)]
        with app.app_context():
            assert db.session.scalar(db.select(db.func.count()).select_from(User)) == 1
            assert db.session.scalar(db.select(db.func.count()).select_from(AuthSession)) == 1
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
