"""Roster privacy, idempotency, revisions, and scoped relationships on migrated DBs."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import text

from test_auth import auth_app as base_auth_app, auth_client, password_hash, login, csrf
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import ContactAccount, Organization, OrganizationMembership, ProfileAccess, User, VolunteerProfile


@pytest.fixture
def auth_app(base_auth_app):
    with base_auth_app.app_context():
        db.session.add(ContactAccount(id='foreign-contact', organization_id='org-b', name='Foreign Contact'))
        db.session.commit()
    return base_auth_app


def path(kind, record=None, org='org-a'):
    return f'/api/organizations/{org}/{kind}' + (f'/{record}' if record else '')


def write(client, kind, data, record=None, org='org-a', key=None):
    return client.open(path(kind, record, org), method='PATCH' if record else 'POST', json=data,
                       headers={'X-CSRFToken': csrf(client), 'Idempotency-Key': key or str(uuid4())})


@pytest.mark.parametrize('kind', ['contacts', 'volunteers'])
def test_coordinator_create_read_edit_and_replay(auth_client, auth_app, kind):
    login(auth_client)
    singular = 'contact' if kind == 'contacts' else 'volunteer'
    key = str(uuid4())
    payload = {'name': ' New Person ', 'email': 'PERSON@example.org', 'phone': '+1 555-0100'}
    created = write(auth_client, kind, payload, key=key)
    assert created.status_code == 201
    row = created.json[singular]
    assert row['revision'] == 1 and row['email'] == 'person@example.org'
    assert not {'creation_key', 'creation_fingerprint'} & row.keys()
    assert row['id'] in {item['id'] for item in auth_client.get(path(kind)).json[kind]}
    assert auth_client.get(path(kind, row['id'])).json[singular] == row
    replay = write(auth_client, kind, payload, key=key)
    assert replay.status_code == 200 and replay.json[singular]['id'] == row['id']
    assert write(auth_client, kind, {**payload, 'name': 'Different request'}, key=key).status_code == 409
    edited = write(auth_client, kind, {'revision': 1, 'name': 'Updated'}, record=row['id'])
    assert edited.status_code == 200
    assert edited.json[singular]['email'] == row['email']
    assert edited.json[singular]['phone'] == row['phone']
    assert edited.json[singular]['revision'] == 2
    stale = write(auth_client, kind, {'revision': 1, 'name': 'Lost'}, record=row['id'])
    assert stale.status_code == 409 and stale.json['error'] == 'stale_revision'
    assert auth_client.get(path(kind, row['id'])).json[singular]['name'] == 'Updated'
    # Replaying the ORIGINAL create returns the current record without reverting it.
    assert write(auth_client, kind, payload, key=key).json[singular]['revision'] == 2
    cleared = write(auth_client, kind, {'revision': 2, 'email': None}, record=row['id'])
    assert cleared.json[singular]['email'] is None
    # Identical identity/contact fields with distinct request keys remain distinct records.
    assert write(auth_client, kind, payload).json[singular]['id'] != row['id']
    with auth_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(User)) == 5
        assert db.session.scalar(db.select(db.func.count()).select_from(ProfileAccess)) == 1


@pytest.mark.parametrize('kind', ['contacts', 'volunteers'])
@pytest.mark.parametrize('changes', [
    {'name': ''}, {'name': '   '}, {'name': None}, {'name': 'x' * 201},
    {'email': 'invalid'}, {'email': []}, {'phone': 'not-phone'}, {'phone': 123},
    {'organization_id': 'org-b'}, {'id': 'pb'}, {'user_id': 'alice'},
    {'created_at': 'now'}, {'profile_access': []}, {'role': 'coordinator'}, {'revision': 1},
])
def test_invalid_or_prohibited_create_fields(auth_client, kind, changes):
    login(auth_client)
    response = write(auth_client, kind, {'name': 'Valid', **changes})
    assert response.status_code == 422 and response.json['fields']


@pytest.mark.parametrize('kind', ['contacts', 'volunteers'])
def test_creates_require_request_key(auth_client, kind):
    login(auth_client)
    response = auth_client.post(path(kind), json={'name': 'Name'}, headers={'X-CSRFToken': csrf(auth_client)})
    assert response.status_code == 422 and 'idempotency_key' in response.json['fields']


@pytest.mark.parametrize('status', ['deleted', '', None, 1, []])
def test_invalid_volunteer_status(auth_client, status):
    login(auth_client)
    assert write(auth_client, 'volunteers', {'name': 'Name', 'status': status}).status_code == 422


def test_association_lifecycle_never_removes_people_or_grants_access(auth_client, auth_app):
    login(auth_client)
    first = write(auth_client, 'volunteers', {'name': 'One', 'contact_account_id': 'household'}).json['volunteer']
    second = write(auth_client, 'volunteers', {'name': 'Two', 'contact_account_id': 'household'}).json['volunteer']
    response = auth_client.get(path('volunteers') + '?contact_account_id=household')
    assert {first['id'], second['id'], 'p1', 'p2'} == {row['id'] for row in response.json['volunteers']}
    new_contact = write(auth_client, 'contacts', {'name': 'Second Household'}).json['contact']
    moved = write(auth_client, 'volunteers', {'revision': 1, 'contact_account_id': new_contact['id'], 'status': 'inactive'}, record=first['id'])
    assert moved.status_code == 200 and moved.json['volunteer']['status'] == 'inactive'
    removed = write(auth_client, 'volunteers', {'revision': 2, 'contact_account_id': None, 'status': 'active'}, record=first['id'])
    assert removed.status_code == 200 and removed.json['volunteer']['contact_account_id'] is None
    assert auth_client.get(path('volunteers', second['id'])).json['volunteer']['contact_account_id'] == 'household'
    with auth_app.app_context():
        assert db.session.get(VolunteerProfile, first['id']) is not None
        assert db.session.scalar(db.select(db.func.count()).select_from(ProfileAccess)) == 1


@pytest.mark.parametrize('contact', ['foreign-contact', 'missing'])
def test_foreign_contact_rejected_on_create_and_edit(auth_client, contact):
    login(auth_client)
    assert write(auth_client, 'volunteers', {'name': 'Wrong', 'contact_account_id': contact}).status_code == 422
    assert write(auth_client, 'volunteers', {'revision': 1, 'contact_account_id': contact}, record='p1').status_code == 422
    assert auth_client.get(path('volunteers', 'p1')).json['volunteer']['revision'] == 1


@pytest.mark.parametrize('kind,record,foreign', [('contacts', 'household', 'foreign-contact'), ('volunteers', 'p1', 'pb')])
def test_cross_org_resource_concealment(auth_client, kind, record, foreign):
    login(auth_client)
    assert auth_client.get(path(kind, foreign)).status_code == 404
    assert auth_client.get(path(kind, record, 'org-c')).status_code == 404
    assert write(auth_client, kind, {'revision': 1, 'name': 'Wrong'}, record=foreign).status_code == 404
    assert write(auth_client, kind, {'name': 'Wrong'}, org='org-c').status_code == 404


@pytest.mark.parametrize('kind,record', [('contacts', 'household'), ('volunteers', 'p1')])
@pytest.mark.parametrize('email,org,expected', [('bob@example.org','org-a',403), ('alice@example.org','org-b',403), ('bob@example.org','org-b',404)])
def test_volunteer_grants_and_matching_email_never_authorize_roster(auth_client, kind, record, email, org, expected):
    # Bob has both a profile grant AND matching household contact email; neither is coordinator authority.
    login(auth_client, email)
    assert auth_client.get(path(kind, org=org)).status_code == expected
    assert auth_client.get(path(kind, record, org)).status_code == expected
    assert write(auth_client, kind, {'name': 'Wrong'}, org=org).status_code == expected
    assert write(auth_client, kind, {'revision': 1, 'name': 'Wrong'}, record=record, org=org).status_code == expected


@pytest.mark.parametrize('kind,record', [('contacts', 'household'), ('volunteers', 'p1')])
def test_unauthenticated_and_csrf_rejected(auth_client, kind, record):
    assert auth_client.get(path(kind)).status_code == 401
    assert write(auth_client, kind, {'name': 'Wrong'}).status_code == 401
    login(auth_client)
    assert auth_client.post(path(kind), json={'name': 'Wrong'}).status_code == 403
    assert auth_client.patch(path(kind, record), json={'revision': 1, 'name': 'Wrong'}).status_code == 403


@pytest.mark.parametrize('kind,record', [('contacts', 'household'), ('volunteers', 'p1')])
def test_inactive_membership_and_revision_validation(auth_client, auth_app, kind, record):
    login(auth_client)
    for revision in [None, True, 0, '1']:
        assert write(auth_client, kind, {'revision': revision, 'name': 'Wrong'}, record=record).status_code == 422
    with auth_app.app_context():
        db.session.get(OrganizationMembership, 'alice-org-a').status = 'inactive'
        db.session.commit()
    assert auth_client.get(path(kind)).status_code == 404
    assert write(auth_client, kind, {'revision': 1, 'name': 'Wrong'}, record=record).status_code == 404


def test_bounded_search_filters_and_contact_scope(auth_client):
    login(auth_client)
    assert write(auth_client, 'volunteers', {'name': 'Zebra', 'status': 'inactive'}).status_code == 201
    assert write(auth_client, 'volunteers', {'name': 'Zebra Active'}).status_code == 201
    response = auth_client.get(path('volunteers') + '?q=zEbRa&status=inactive&limit=1')
    assert len(response.json['volunteers']) == 1
    assert response.json['volunteers'][0]['name'] == 'Zebra'
    response = auth_client.get(path('volunteers') + '?limit=1')
    assert response.json['page']['has_more'] and len(response.json['volunteers']) == 1
    assert auth_client.get(path('volunteers') + '?q=%25').json['volunteers'] == []
    assert auth_client.get(path('volunteers') + '?contact_account_id=foreign-contact').status_code == 404
    for query in ['limit=101', 'offset=-1', 'status=deleted', 'limit=invalid']:
        assert auth_client.get(path('volunteers') + '?' + query).status_code == 422


@pytest.mark.parametrize('kind,model', [('contacts', ContactAccount), ('volunteers', VolunteerProfile)])
def test_simultaneous_conditional_updates_have_one_winner(tmp_path, password_hash, kind, model):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'test-only', 'SQLALCHEMY_DATABASE_URI': f"sqlite:///{tmp_path / 'race.sqlite3'}"})
    assert app.test_cli_runner().invoke(args=['db','upgrade']).exit_code == 0
    with app.app_context():
        db.session.add(User(id='alice', email='alice@example.org', display_name='Alice', password_hash=password_hash))
        db.session.add(Organization(id='org-a', name='Org', timezone='UTC'))
        db.session.flush()
        db.session.add(OrganizationMembership(organization_id='org-a', user_id='alice', role='coordinator'))
        db.session.add(model(id='target', organization_id='org-a', name='Original'))
        db.session.commit()
    clients = [app.test_client(), app.test_client()]
    for client in clients:
        assert login(client).status_code == 200
    tokens = [csrf(client) for client in clients]
    barrier = Barrier(2)
    def update(index):
        barrier.wait(timeout=5)
        return clients[index].patch(path(kind, 'target'), json={'revision': 1, 'name': f'Writer {index}'}, headers={'X-CSRFToken': tokens[index]}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(update, range(2))) == [200, 409]
    assert clients[0].get(path(kind, 'target')).json['contact' if kind == 'contacts' else 'volunteer']['revision'] == 2


def test_populated_roster_upgrade_preserves_links_and_grants(tmp_path):
    app = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': f"sqlite:///{tmp_path / 'upgrade.sqlite3'}"})
    runner = app.test_cli_runner()
    assert runner.invoke(args=['db','upgrade','0003_org_revision']).exit_code == 0
    with app.app_context():
        for sql in ["INSERT INTO organizations (id,name,timezone) VALUES ('o','Org','UTC')",
                    "INSERT INTO users (id,email,display_name) VALUES ('u','u@example.org','User')",
                    "INSERT INTO organization_memberships (id,organization_id,user_id,role) VALUES ('m','o','u','volunteer')",
                    "INSERT INTO contact_accounts (id,organization_id,name) VALUES ('c','o','Contact')",
                    "INSERT INTO volunteer_profiles (id,organization_id,contact_account_id,name) VALUES ('v','o','c','Volunteer')",
                    "INSERT INTO profile_access (id,organization_id,user_id,volunteer_profile_id) VALUES ('a','o','u','v')"]:
            db.session.execute(text(sql))
        db.session.commit()
    result = runner.invoke(args=['db','upgrade'])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert db.session.get(ContactAccount,'c').revision == 1
        assert db.session.get(VolunteerProfile,'v').contact_account_id == 'c'
        assert db.session.get(VolunteerProfile,'v').revision == 1
        assert db.session.get(ProfileAccess,'a').user_id == 'u'
        assert db.session.execute(text('PRAGMA foreign_key_check')).all() == []


@pytest.mark.parametrize('kind,model', [('contacts', ContactAccount), ('volunteers', VolunteerProfile)])
def test_simultaneous_create_retries_save_one_record(tmp_path, password_hash, kind, model):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'test-only', 'SQLALCHEMY_DATABASE_URI': f"sqlite:///{tmp_path / 'dedup.sqlite3'}"})
    assert app.test_cli_runner().invoke(args=['db','upgrade']).exit_code == 0
    with app.app_context():
        db.session.add(User(id='alice', email='alice@example.org', display_name='Alice', password_hash=password_hash))
        db.session.add(Organization(id='org-a', name='Org', timezone='UTC'))
        db.session.flush()
        db.session.add(OrganizationMembership(organization_id='org-a', user_id='alice', role='coordinator'))
        db.session.commit()
    clients = [app.test_client(), app.test_client()]
    for client in clients:
        assert login(client).status_code == 200
    tokens = [csrf(client) for client in clients]
    key, barrier = str(uuid4()), Barrier(2)
    def create(index):
        barrier.wait(timeout=5)
        return clients[index].post(path(kind), json={'name':'Same Submission'}, headers={'X-CSRFToken':tokens[index], 'Idempotency-Key':key})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(create, range(2)))
    assert sorted(response.status_code for response in responses) == [200,201]
    singular = 'contact' if kind == 'contacts' else 'volunteer'
    assert len({response.json[singular]['id'] for response in responses}) == 1
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(model)) == 1
