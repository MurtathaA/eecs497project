"""Exercise actual migrated tables, including writes that bypass ORM validators."""

from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import delete, inspect, insert, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (
    ContactAccount, Event, EventRole, Organization, OrganizationMembership,
    ProfileAccess, User, VolunteerProfile,
)


@pytest.fixture
def schema(app):
    result = app.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert db.session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        yield app
        db.session.rollback()


@pytest.fixture
def records(schema):
    items = {}

    def save(key, model, **values):
        record = model(id=key, **values)
        db.session.add(record)
        db.session.flush()
        items[key] = record
        return record

    save("org-a", Organization, name="Organization A", timezone="America/New_York")
    save("org-b", Organization, name="Organization B", timezone="Europe/London")
    save("user-a", User, email=" Person@Example.org ", display_name="Person")
    save("user-b", User, email="other@example.org", display_name="Other")
    save("member-a", OrganizationMembership, organization_id="org-a", user_id="user-a", role="coordinator")
    save("contact-a", ContactAccount, organization_id="org-a", name="Household", email="person@example.org")
    save("contact-b", ContactAccount, organization_id="org-b", name="Other household")
    save("profile-a", VolunteerProfile, organization_id="org-a", contact_account_id="contact-a", name="Volunteer")
    save("profile-b", VolunteerProfile, organization_id="org-b", name="Other volunteer")
    save("event-a", Event, organization_id="org-a", name="Food Drive", date=date(2026, 7, 15),
         start_time=time(9), end_time=time(12), status="open", priority="high")
    save("role-a", EventRole, organization_id="org-a", event_id="event-a", name="Packing", required_count=2)
    db.session.commit()
    return items


def defaults(model):
    return {
        Organization: dict(name="New organization", timezone="UTC"),
        User: dict(email="new@example.org", display_name="New person"),
        OrganizationMembership: dict(organization_id="org-a", user_id="user-b", role="volunteer"),
        ContactAccount: dict(organization_id="org-a", name="New household"),
        VolunteerProfile: dict(organization_id="org-a", name="New volunteer"),
        ProfileAccess: dict(organization_id="org-a", user_id="user-a", volunteer_profile_id="profile-a"),
        Event: dict(organization_id="org-a", name="New event", date=date(2026, 7, 15),
                    start_time=time(9), end_time=time(12)),
        EventRole: dict(organization_id="org-a", event_id="event-a", name="New role", required_count=1),
    }[model]


def assert_database_rejects(model, changes):
    values = {**defaults(model), "id": "invalid-record", **changes}
    with pytest.raises(IntegrityError):
        with db.session.begin_nested():
            db.session.execute(insert(model.__table__).values(**values))


def test_organization_and_user_creation(schema):
    organization = Organization(name="  Community Desk  ", timezone="America/New_York",
                                email="contact@example.org", phone="555-0100")
    user = User(email="  Person@EXAMPLE.ORG ", display_name="  Person  ")
    db.session.add_all([organization, user])
    db.session.commit()
    db.session.expire_all()
    assert organization.name == "Community Desk"
    assert organization.timezone == "America/New_York"
    assert user.email == "person@example.org"
    assert user.display_name == "Person"
    assert UUID(user.id).version == UUID(organization.id).version == 4
    assert user.get_id() == user.id
    assert user.is_active
    user.status = "inactive"
    assert not user.is_active


@pytest.mark.parametrize("email", ["PERSON@example.org", " person@EXAMPLE.org "])
def test_normalized_email_uniqueness(records, email):
    with pytest.raises(IntegrityError):
        with db.session.begin_nested():
            db.session.add(User(email=email, display_name="Duplicate"))
            db.session.flush()


@pytest.mark.parametrize("email", ["", "   ", "missing-at", "@example.org", "a@", "é@example.org", "a b@example.org"])
def test_email_validation(email):
    with pytest.raises(ValueError):
        User(email=email, display_name="Invalid email")


def test_database_email_normalization(records):
    assert_database_rejects(User, {"email": "Mixed@Example.org"})
    assert_database_rejects(User, {"email": " person@example.org "})
    assert_database_rejects(User, {"email": "person@example.org"})


def test_memberships_and_contacts_are_separate(records):
    member = records["member-a"]
    profile = records["profile-a"]
    assert member.user is records["user-a"]
    assert member.organization is records["org-a"]
    assert profile.contact_account is records["contact-a"]
    assert records["contact-a"].volunteer_profiles == [profile]
    assert records["user-a"].profile_access == []
    assert profile.profile_access == []  # A matching contact email grants nothing.
    assert_database_rejects(OrganizationMembership, {"user_id": "user-a"})


def test_optional_contact_and_shared_contact(records):
    assert records["profile-b"].contact_account is None
    additional = VolunteerProfile(organization_id="org-a", contact_account_id="contact-a", name="Another person")
    db.session.add(additional)
    db.session.commit()
    assert len(records["contact-a"].volunteer_profiles) == 2


@pytest.mark.parametrize("changes", [
    {"organization_id": "org-b", "contact_account_id": "contact-a"},
    {"organization_id": "org-a", "contact_account_id": "contact-b"},
    {"contact_account_id": "missing"},
])
def test_scoped_contact_foreign_key(records, changes):
    assert_database_rejects(VolunteerProfile, changes)


def test_profile_contact_update_cannot_cross_organizations(records):
    with pytest.raises(IntegrityError):
        with db.session.begin_nested():
            db.session.execute(update(VolunteerProfile).where(VolunteerProfile.id == "profile-a")
                               .values(contact_account_id="contact-b"))


def test_explicit_profile_access(records):
    access = ProfileAccess(organization_id="org-a", user_id="user-a", volunteer_profile_id="profile-a")
    db.session.add(access)
    db.session.commit()
    assert access.membership is records["member-a"]
    assert access.user is records["user-a"]
    assert access.volunteer_profile is records["profile-a"]
    assert records["user-a"].profile_access == [access]
    assert_database_rejects(ProfileAccess, {})


@pytest.mark.parametrize("changes", [
    {"volunteer_profile_id": "profile-b"},
    {"organization_id": "org-b"},
    {"user_id": "user-b"},  # Existing user, but no membership in this organization.
    {"user_id": "missing"},
    {"volunteer_profile_id": "missing"},
])
def test_profile_access_requires_matching_scope_and_membership(records, changes):
    assert_database_rejects(ProfileAccess, changes)


def test_membership_in_another_organization_does_not_grant_access(records):
    db.session.add(OrganizationMembership(organization_id="org-b", user_id="user-a", role="volunteer"))
    db.session.commit()
    assert_database_rejects(ProfileAccess, {"organization_id": "org-b", "volunteer_profile_id": "profile-a"})
    access = ProfileAccess(organization_id="org-b", user_id="user-a", volunteer_profile_id="profile-b")
    db.session.add(access)
    db.session.commit()
    assert access.volunteer_profile.organization_id == access.membership.organization_id == "org-b"


def test_event_roles_and_timezone_resolution(records):
    event = records["event-a"]
    assert event.roles == [records["role-a"]]
    assert records["role-a"].event is event
    assert records["role-a"].required_count == 2
    start, end = event.utc_interval()
    assert start == datetime(2026, 7, 15, 13, tzinfo=timezone.utc)
    assert end == datetime(2026, 7, 15, 16, tzinfo=timezone.utc)


@pytest.mark.parametrize("count", [0, -1, -100, 1.5])
def test_positive_integer_capacity_is_database_enforced(records, count):
    assert_database_rejects(EventRole, {"required_count": count})


@pytest.mark.parametrize("start,end", [(time(12), time(12)), (time(13), time(12)), (time(23), time(1))])
def test_event_order_is_database_enforced(records, start, end):
    assert_database_rejects(Event, {"start_time": start, "end_time": end})


@pytest.mark.parametrize("field,value", [
    ("date", "2026-02-30"), ("date", datetime(2026, 1, 1)), ("date", None),
    ("start_time", "09:00"), ("end_time", time(12, tzinfo=timezone.utc)),
])
def test_event_date_and_time_types(field, value):
    with pytest.raises(ValueError):
        Event(**{**defaults(Event), field: value})


@pytest.mark.parametrize("day,start,end", [
    (date(2026, 3, 8), time(2, 30), time(4)),  # DST gap.
    (date(2026, 11, 1), time(1, 30), time(3)),  # DST overlap.
])
def test_orm_rejects_nonexistent_or_ambiguous_local_time(records, day, start, end):
    with pytest.raises(ValueError, match="nonexistent or ambiguous"):
        with db.session.begin_nested():
            db.session.add(Event(**{**defaults(Event), "date": day, "start_time": start, "end_time": end}))
            db.session.flush()


@pytest.mark.parametrize("zone", ["Invalid/Zone", "", "../UTC", None, "localtime", "posix/UTC"])
def test_iana_timezone_validation(zone):
    with pytest.raises(ValueError):
        Organization(name="Timezone test", timezone=zone)


@pytest.mark.parametrize("model,changes", [
    (User, {"status": "pending"}),
    (OrganizationMembership, {"role": "admin"}),
    (OrganizationMembership, {"role": "Coordinator"}),
    (OrganizationMembership, {"status": "invited"}),
    (VolunteerProfile, {"status": "deleted"}),
    (Event, {"status": "published"}),
    (Event, {"priority": "urgent"}),
    (User, {"display_name": "   "}),
    (Organization, {"name": "   "}),
    (ContactAccount, {"name": ""}),
    (VolunteerProfile, {"name": " "}),
    (Event, {"name": " "}),
    (EventRole, {"name": " "}),
])
def test_database_checks_bypass_orm_validation(records, model, changes):
    assert_database_rejects(model, changes)


@pytest.mark.parametrize("model,changes", [
    (OrganizationMembership, {"organization_id": "missing"}),
    (OrganizationMembership, {"user_id": "missing"}),
    (ContactAccount, {"organization_id": "missing"}),
    (VolunteerProfile, {"organization_id": "missing"}),
    (Event, {"organization_id": "missing"}),
    (EventRole, {"event_id": "missing"}),
    (EventRole, {"organization_id": "org-b"}),
])
def test_foreign_keys_are_enforced(records, model, changes):
    assert_database_rejects(model, changes)


@pytest.mark.parametrize("model,record_id", [
    (Organization, "org-a"), (User, "user-a"), (ContactAccount, "contact-a"), (Event, "event-a"),
])
def test_parent_deletion_is_restricted(records, model, record_id):
    with pytest.raises(IntegrityError):
        with db.session.begin_nested():
            db.session.execute(delete(model).where(model.id == record_id))
    assert db.session.get(model, record_id) is not None


def test_access_prevents_membership_and_profile_deletion(records):
    db.session.add(ProfileAccess(**defaults(ProfileAccess)))
    db.session.commit()
    for model, record_id in [(OrganizationMembership, "member-a"), (VolunteerProfile, "profile-a")]:
        with pytest.raises(IntegrityError):
            with db.session.begin_nested():
                db.session.execute(delete(model).where(model.id == record_id))


def test_utc_timestamps_and_updates(schema):
    stamp = datetime(2020, 1, 1, 12, tzinfo=timezone(timedelta(hours=2)))
    organization = Organization(name="Timestamp test", timezone="UTC", created_at=stamp, updated_at=stamp)
    db.session.add(organization)
    db.session.commit()
    db.session.expire_all()
    assert organization.created_at == datetime(2020, 1, 1, 10, tzinfo=timezone.utc)
    original_created = organization.created_at
    organization.name = "Updated"
    db.session.commit()
    db.session.expire_all()
    assert organization.created_at == original_created
    assert organization.updated_at > original_created
    assert organization.updated_at.tzinfo == timezone.utc


def test_migration_matches_models(schema):
    result = schema.test_cli_runner().invoke(args=["db", "check"])
    assert result.exit_code == 0, result.output
    assert set(inspect(db.engine).get_table_names()) == {"alembic_version", *db.metadata.tables}
    assert db.session.execute(text("PRAGMA foreign_key_check")).all() == []


def test_postgresql_schema_compiles():
    for table in db.metadata.sorted_tables:
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=postgresql.dialect()))


def test_empty_schema_can_roll_back_and_upgrade(schema):
    result = schema.test_cli_runner().invoke(args=["db", "downgrade", "base"])
    assert result.exit_code == 0, result.output
    assert inspect(db.engine).get_table_names() == ["alembic_version"]
    result = schema.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    assert set(inspect(db.engine).get_table_names()) == {"alembic_version", *db.metadata.tables}


def test_populated_schema_cannot_be_downgraded(records, schema):
    result = schema.test_cli_runner().invoke(args=["db", "downgrade", "base"])
    assert result.exit_code != 0
    assert "Refusing to downgrade" in str(result.exception.__context__)
    assert set(inspect(db.engine).get_table_names()) == {"alembic_version", *db.metadata.tables}
    assert db.session.get(VolunteerProfile, "profile-a").name == "Volunteer"
    assert db.session.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0011_final_features"


def test_migration_refuses_existing_unversioned_tables(app):
    with app.app_context():
        db.session.execute(text("CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT)"))
        db.session.execute(text("INSERT INTO users VALUES ('keep', 'keep@example.org')"))
        db.session.commit()
        result = app.test_cli_runner().invoke(args=["db", "upgrade"])
        assert result.exit_code != 0
        assert "baseline review" in str(result.exception.__context__)
        assert set(inspect(db.engine).get_table_names()) == {"users", "alembic_version"}
        assert db.session.execute(text("SELECT email FROM users")).scalar_one() == "keep@example.org"


def test_repeat_upgrade_preserves_records(records, schema):
    result = schema.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    assert db.session.get(User, "user-a").email == "person@example.org"
    assert db.session.get(EventRole, "role-a").required_count == 2


def test_startup_preserves_migrated_database(tmp_path):
    from volunteer_scheduler import create_app

    database = tmp_path / "preserved.sqlite3"
    config = {"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}"}
    app = create_app(config)
    result = app.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        db.session.add(Organization(id="preserve-org", name="Keep records", timezone="UTC"))
        db.session.commit()
        db.session.remove()
        db.engine.dispose()
    original_bytes = database.read_bytes()
    reopened = create_app(config)
    assert reopened.test_client().get("/api/health").status_code == 200
    assert database.read_bytes() == original_bytes
    with reopened.app_context():
        assert db.session.get(Organization, "preserve-org").name == "Keep records"
        assert db.session.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0011_final_features"
        db.session.remove()
        db.engine.dispose()


@pytest.mark.parametrize("value", [0, -1, 1.5, True, "2"])
def test_role_capacity_orm_validation(value):
    with pytest.raises(ValueError, match="positive integer"):
        EventRole(name="Role", required_count=value)


@pytest.mark.parametrize("changes", [{"date": None}, {"start_time": None}, {"end_time": None}])
def test_event_required_date_time_database_constraints(records, changes):
    assert_database_rejects(Event, changes)
