"""Authenticated organization mutations on real migrated databases."""

import pytest
from sqlalchemy import text

from test_auth import auth_app, auth_client, password_hash, login, csrf
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import Event, Organization, OrganizationMembership


def mutate(client, path='/api/organizations', body=None, method='POST'):
    return client.open(path, method=method, json=body,
                       headers={'X-CSRFToken': csrf(client)})


def test_create_and_list_with_active_coordinator_membership(auth_client, auth_app):
    assert login(auth_client).status_code == 200
    response = mutate(auth_client, body={'name': '  New Organization  ', 'timezone': 'America/Chicago', 'email': ' Contact@Example.org '})
    assert response.status_code == 201
    row, membership = response.json['organization'], response.json['membership']
    assert row['name'] == 'New Organization' and row['email'] == 'contact@example.org'
    assert row['revision'] == 1
    assert membership['role'] == 'coordinator' and membership['status'] == 'active'
    assert membership['organization_id'] == row['id'] and membership['user_id'] == 'alice'
    assert response.headers['Location'] == f"/api/organizations/{row['id']}"
    assert row['id'] in {org['id'] for org in auth_client.get('/api/organizations').json['organizations']}
    assert auth_client.get(f"/api/organizations/{row['id']}/memberships/me").json['membership'] == membership


def test_membership_failure_rolls_back_organization(auth_client, auth_app):
    login(auth_client)
    with auth_app.app_context():
        count = db.session.scalar(db.select(db.func.count()).select_from(Organization))
        db.session.execute(text("""CREATE TRIGGER reject_new_membership BEFORE INSERT ON organization_memberships
            WHEN NEW.organization_id NOT IN ('org-a','org-b','org-c') BEGIN SELECT RAISE(ABORT, 'membership rejected'); END"""))
        db.session.commit()
    response = mutate(auth_client, body={'name': 'Must Roll Back', 'timezone': 'UTC'})
    assert response.status_code == 409
    with auth_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(Organization)) == count
        assert db.session.scalar(db.select(Organization).where(Organization.name == 'Must Roll Back')) is None
        assert db.session.scalar(db.select(db.func.count()).select_from(OrganizationMembership)) == 5


@pytest.mark.parametrize('data,field', [
    ({}, 'name'), ({'name': '  ', 'timezone': 'UTC'}, 'name'),
    ({'name': None, 'timezone': 'UTC'}, 'name'), ({'name': 'x' * 201, 'timezone': 'UTC'}, 'name'),
    ({'name': 'Org', 'timezone': 'Invalid/Zone'}, 'timezone'),
    ({'name': 'Org', 'timezone': None}, 'timezone'),
    ({'name': 'Org', 'timezone': 'UTC', 'email': 'not-email'}, 'email'),
    ({'name': 'Org', 'timezone': 'UTC', 'phone': 'invalid'}, 'phone'),
    ({'name': 'Org', 'timezone': 'UTC', 'phone': 123}, 'phone'),
    ({'name': 'Org', 'timezone': 'UTC', 'location': 'x' * 301}, 'location'),
    ({'name': 'Org', 'timezone': 'UTC', 'description': 'x' * 5001}, 'description'),
    ({'name': 'Org', 'timezone': 'UTC', 'owner_id': 'bob'}, 'owner_id'),
    ({'name': 'Org', 'timezone': 'UTC', 'role': 'coordinator'}, 'role'),
    ({'name': 'Org', 'timezone': 'UTC', 'id': 'org-a'}, 'id'),
    ({'name': 'Org', 'timezone': 'UTC', 'revision': 999}, 'revision'),
])
def test_validation_is_structured_and_does_not_persist(auth_client, auth_app, data, field):
    login(auth_client)
    response = mutate(auth_client, body=data)
    assert response.status_code == 422
    assert field in response.json['fields']
    with auth_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(Organization)) == 3


def test_authentication_and_csrf_are_required(auth_client):
    assert mutate(auth_client, body={'name': 'Org', 'timezone': 'UTC'}).status_code == 401
    login(auth_client)
    assert auth_client.post('/api/organizations', json={'name': 'Org', 'timezone': 'UTC'}).status_code == 403
    assert auth_client.patch('/api/organizations/org-a', json={'revision': 1, 'name': 'Edit'}).status_code == 403


def test_partial_update_and_revision_conflict(auth_client):
    login(auth_client)
    original = auth_client.get('/api/organizations/org-a').json['organization']
    path = '/api/organizations/org-a'
    response = mutate(auth_client, path, {'revision': original['revision'], 'name': 'Updated'}, 'PATCH')
    assert response.status_code == 200
    updated = response.json['organization']
    assert updated['revision'] == original['revision'] + 1
    assert updated['name'] == 'Updated'
    for field in ['description', 'email', 'phone', 'location', 'timezone', 'id']:
        assert updated[field] == original[field]
    stale = mutate(auth_client, path, {'revision': original['revision'], 'name': 'Lost Update'}, 'PATCH')
    assert stale.status_code == 409 and stale.json['error'] == 'stale_revision'
    assert auth_client.get(path).json['organization'] == updated
    assert mutate(auth_client, path, {'revision': updated['revision'], 'email': None}, 'PATCH').status_code == 200


@pytest.mark.parametrize('email,org,status', [
    ('bob@example.org', 'org-a', 403), ('alice@example.org', 'org-c', 404),
    ('alice@example.org', 'missing', 404), ('bob@example.org', 'org-b', 404),
])
def test_only_active_scoped_coordinators_edit(auth_client, email, org, status):
    login(auth_client, email)
    response = mutate(auth_client, f'/api/organizations/{org}', {'revision': 1, 'name': 'Unauthorized'}, 'PATCH')
    assert response.status_code == status


@pytest.mark.parametrize('changes', [{'role': 'coordinator'}, {'memberships': []}, {'id': 'org-c'}, {'created_at': '2026-01-01'}, {'revision': True, 'name': 'Edit'}, {'revision': 0, 'name': 'Edit'}, {'revision': 1}])
def test_patch_allowlist_and_revision_validation(auth_client, changes):
    login(auth_client)
    assert mutate(auth_client, '/api/organizations/org-a', {'revision': 1, **changes}, 'PATCH').status_code == 422


def test_timezone_changes_never_reinterpret_events(auth_client):
    login(auth_client)
    path = '/api/organizations/org-a'
    original = auth_client.get(path).json['organization']
    response = mutate(auth_client, path, {'revision': original['revision'], 'timezone': 'UTC', 'name': 'Must not change'}, 'PATCH')
    assert response.status_code == 422 and 'timezone' in response.json['fields']
    assert auth_client.get(path).json['organization'] == original
    assert mutate(auth_client, path, {'revision': original['revision'], 'timezone': original['timezone']}, 'PATCH').status_code == 200
    fresh = mutate(auth_client, body={'name': 'No Events', 'timezone': 'UTC'}).json['organization']
    result = mutate(auth_client, f"/api/organizations/{fresh['id']}", {'revision': 1, 'timezone': 'Europe/London'}, 'PATCH')
    assert result.status_code == 200 and result.json['organization']['timezone'] == 'Europe/London'


def test_revision_migration_preserves_populated_parent_and_children(tmp_path):
    app = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': f"sqlite:///{tmp_path / 'migration.sqlite3'}"})
    runner = app.test_cli_runner()
    assert runner.invoke(args=['db', 'upgrade', '0002_auth']).exit_code == 0
    with app.app_context():
        db.session.execute(text("INSERT INTO organizations (id,name,timezone) VALUES ('old','Old','UTC')"))
        db.session.execute(text("INSERT INTO contact_accounts (id,organization_id,name) VALUES ('contact','old','Contact')"))
        db.session.commit()
    result = runner.invoke(args=['db', 'upgrade'])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert db.session.get(Organization, 'old').revision == 1
        assert db.session.execute(text('PRAGMA foreign_key_check')).all() == []
        assert db.session.execute(text('SELECT organization_id FROM contact_accounts')).scalar_one() == 'old'
