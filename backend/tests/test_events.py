"""Event aggregates, local-time policy, role scope, privacy, and transaction integrity."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import pytest
from sqlalchemy import text
from test_auth import auth_app as base_auth_app, auth_client, password_hash, login, csrf
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import Event, EventRole, Organization, OrganizationMembership, User


@pytest.fixture
def auth_app(base_auth_app):
    with base_auth_app.app_context():
        db.session.add(EventRole(id='role-a', organization_id='org-a', event_id='ea', name='Existing A', required_count=1))
        db.session.add(EventRole(id='role-b', organization_id='org-b', event_id='eb', name='Existing B', required_count=1))
        db.session.commit()
    return base_auth_app


def body(**changes):
    return {'name':'Community Dinner', 'date':'2027-07-15', 'start_time':'09:00', 'end_time':'12:00', 'location':'Community Hall',
            'roles':[{'name':'Preparation','required_count':3}, {'name':'Serving','required_count':4}], **changes}


def path(event=None, org='org-a'):
    return f'/api/organizations/{org}/events' + (f'/{event}' if event else '')


def write(client, payload, event=None, org='org-a', key=None):
    return client.open(path(event,org), method='PATCH' if event else 'POST', json=payload,
                       headers={'X-CSRFToken':csrf(client), 'Idempotency-Key':key or str(uuid4())})


def test_create_roles_and_normalized_actor_scoped_replay(auth_client, auth_app):
    login(auth_client)
    key = str(uuid4())
    response = write(auth_client, body(), key=key)
    assert response.status_code == 201
    event = response.json['event']
    assert event['revision'] == 1 and event['required_volunteers'] == 7
    assert event['timezone'] == 'America/New_York'
    assert event['date'] == '2027-07-15' and event['start_time'] == '09:00:00'
    assert event['created_at'].endswith('+00:00')
    assert len(event['roles']) == 2
    assert not {'creation_key','creation_fingerprint'} & event.keys()
    replay = write(auth_client, body(start_time='09:00:00',roles=list(reversed(body()['roles']))), key=key)
    assert replay.status_code == 200 and replay.json['event']['id'] == event['id']
    assert write(auth_client, body(name='Different'), key=key).status_code == 409
    assert auth_client.get(path(event['id'])).json['event']['id'] == event['id']
    with auth_app.app_context():
        db.session.add(OrganizationMembership(organization_id='org-a', user_id='outsider', role='coordinator'))
        db.session.commit()
    peer = auth_app.test_client()
    assert login(peer,'outsider@example.org').status_code == 200
    assert write(peer, body(), key=key).status_code == 201
    assert write(peer, body(), key=key).json['event']['id'] != event['id']


@pytest.mark.parametrize('changes,field', [
    ({'name':' '},'name'), ({'name':None},'name'), ({'name':'x'*201},'name'),
    ({'date':'2027-02-30'},'date'), ({'date':'2027-2-03'},'date'), ({'date':None},'date'),
    ({'start_time':'24:01'},'start_time'), ({'start_time':'09:00Z'},'start_time'), ({'end_time':'09:00'},'end_time'),
    ({'end_time':'08:00'},'end_time'), ({'start_time':'23:00','end_time':'01:00'},'end_time'),
    ({'date':'2027-03-14','start_time':'02:30','end_time':'04:00'},'start_time'),
    ({'date':'2027-11-07','start_time':'01:30','end_time':'03:00'},'start_time'),
    ({'status':'completed'},'status'), ({'status':None},'status'), ({'priority':'urgent'},'priority'),
    ({'organization_id':'org-b'},'organization_id'), ({'id':'eb'},'id'), ({'created_at':'now'},'created_at'),
    ({'revision':1},'revision'), ({'roles':[]},'roles'), ({'roles':None},'roles'),
    ({'roles':[{'name':'Role','required_count':0}]},'roles.0.required_count'),
    ({'roles':[{'name':'Role','required_count':1.5}]},'roles.0.required_count'),
    ({'roles':[{'name':'Role','required_count':True}]},'roles.0.required_count'),
    ({'roles':[{'name':' ','required_count':1}]},'roles.0.name'),
    ({'roles':[{'id':'role-a','name':'Role','required_count':1}]},'roles.0.id'),
    ({'roles':[{'name':'Role','required_count':1,'event_id':'eb'}]},'roles.0.event_id'),
    ({'roles':[{'name':'Role','required_count':1},{'name':'role','required_count':2}]},'roles'),
])
def test_invalid_event_or_roles_leave_no_partial_records(auth_client, auth_app, changes, field):
    login(auth_client)
    response = write(auth_client, body(**changes))
    assert response.status_code == 422 and field in response.json['fields']
    with auth_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(Event)) == 2
        assert db.session.scalar(db.select(db.func.count()).select_from(EventRole)) == 2


def test_atomic_role_delta_stable_identity_and_revision(auth_client):
    login(auth_client)
    original = write(auth_client, body()).json['event']
    kept, removed = original['roles']
    response = write(auth_client, {'revision':1,'name':'Updated Dinner','roles':[
        {'id':kept['id'],'name':'Renamed Preparation','description':'Bring apron','required_count':5},
        {'name':'Cleanup','required_count':2}], 'remove_role_ids':[removed['id']]}, event=original['id'])
    assert response.status_code == 200
    updated = response.json['event']
    assert updated['revision'] == 2 and updated['date'] == original['date']
    assert {role['id'] for role in updated['roles']} & {role['id'] for role in original['roles']} == {kept['id']}
    assert any(role['id'] == kept['id'] and role['required_count'] == 5 for role in updated['roles'])
    # Omitted roles remain, and role-only changes still increment exactly once.
    result = write(auth_client, {'revision':2,'roles':[{'id':kept['id'],'name':'Renamed Preparation','required_count':6}]}, event=original['id'])
    assert result.status_code == 200 and len(result.json['event']['roles']) == 2 and result.json['event']['revision'] == 3
    stale = write(auth_client, {'revision':1,'remove_role_ids':[removed['id']]}, event=original['id'])
    assert stale.status_code == 409 and stale.json['error'] == 'stale_revision'


@pytest.mark.parametrize('patch', [
    {'roles':[{'id':'role-b','name':'Foreign','required_count':1}]},
    {'remove_role_ids':['role-b']}, {'remove_role_ids':['role-a','role-a']},
    {'roles':[{'id':'role-a','name':'A','required_count':1},{'id':'role-a','name':'Again','required_count':2}]},
    {'roles':[{'name':'Invalid','required_count':-1}]},
    {'remove_role_ids':['role-a']},
])
def test_bad_role_update_rolls_back_every_field(auth_client, patch):
    login(auth_client)
    original = auth_client.get(path('ea')).json['event']
    response = write(auth_client, {'revision':1,'name':'Must Roll Back', **patch}, event='ea')
    assert response.status_code == 422
    assert auth_client.get(path('ea')).json['event'] == original


def test_database_role_failure_rolls_back_entire_aggregate(auth_client, auth_app):
    login(auth_client)
    with auth_app.app_context():
        db.session.execute(text("CREATE TRIGGER reject_role BEFORE INSERT ON event_roles WHEN NEW.name = 'Rejected' BEGIN SELECT RAISE(ABORT,'no role'); END"))
        db.session.commit()
    response = write(auth_client, body(roles=[{'name':'Valid','required_count':1},{'name':'Rejected','required_count':1}]))
    assert response.status_code == 409
    original = auth_client.get(path('ea')).json['event']
    response = write(auth_client, {'revision':1,'name':'Must Roll Back','roles':[{'name':'Rejected','required_count':1}]}, event='ea')
    assert response.status_code == 409
    assert auth_client.get(path('ea')).json['event'] == original
    with auth_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(Event)) == 2
        assert db.session.scalar(db.select(db.func.count()).select_from(EventRole)) == 2


def test_cancellation_is_explicit_retains_roles_and_can_reopen(auth_client):
    login(auth_client)
    original = auth_client.get(path('ea')).json['event']
    assert write(auth_client, {'revision':1,'status':'cancelled'}, event='ea').status_code == 422
    cancelled = write(auth_client, {'revision':1,'status':'cancelled','confirm_cancel':True}, event='ea').json['event']
    assert cancelled['roles'] == original['roles'] and cancelled['status'] == 'cancelled'
    assert write(auth_client, {'revision':2,'description':'Historical note'}, event='ea').json['event']['status'] == 'cancelled'
    assert write(auth_client, {'revision':3,'status':'open'}, event='ea').json['event']['status'] == 'open'
    assert write(auth_client, body(status='cancelled')).status_code == 422
    assert write(auth_client, body(status='cancelled',confirm_cancel=True)).status_code == 201


@pytest.mark.parametrize('email,org,status', [('bob@example.org','org-a',403),('alice@example.org','org-b',403),('bob@example.org','org-b',404),('alice@example.org','org-c',404)])
def test_read_write_privacy(auth_client, email, org, status):
    login(auth_client,email)
    assert auth_client.get(path(org=org)).status_code == status
    assert auth_client.get(path('ea',org)).status_code == status
    assert write(auth_client,body(),org=org).status_code == status
    assert write(auth_client,{'revision':1,'name':'No'},event='ea',org=org).status_code == status


def test_cross_event_org_scope_and_csrf(auth_client):
    assert auth_client.get(path()).status_code == 401
    assert write(auth_client,body()).status_code == 401
    login(auth_client)
    assert auth_client.get(path('eb')).status_code == 404
    assert write(auth_client,{'revision':1,'name':'No'},event='eb').status_code == 404
    assert auth_client.post(path(),json=body()).status_code == 403
    assert auth_client.patch(path('ea'),json={'revision':1,'name':'No'}).status_code == 403
    assert auth_client.delete(path('ea')).status_code == 405


def test_filters_pagination_ranges_and_cancelled_exclusion(auth_client):
    login(auth_client)
    write(auth_client,body(name='Future Dinner',date='2099-01-01',status='open',priority='high'))
    write(auth_client,body(name='Future Cancelled',date='2099-01-02',status='cancelled',confirm_cancel=True))
    write(auth_client,body(name='Past Dinner',date='2000-01-01',priority='low'))
    response = auth_client.get(path()+'?q=dinner&status=open&priority=high&period=upcoming&date_from=2099-01-01&date_to=2099-12-31&limit=1')
    assert response.status_code == 200 and response.json['page']['total'] == 1
    assert response.json['events'][0]['name'] == 'Future Dinner'
    assert 'roles' not in response.json['events'][0]
    assert auth_client.get(path()+'?period=upcoming&status=cancelled').json['events'] == []
    assert any(row['name']=='Past Dinner' for row in auth_client.get(path()+'?period=past').json['events'])
    response = auth_client.get(path()+'?limit=1')
    assert response.json['page']['has_more']
    for query in ['limit=101','offset=-1','status=completed','priority=urgent','date_from=2027-02-30','date_from=2027-03-01&date_to=2027-02-01']:
        assert auth_client.get(path()+'?'+query).status_code == 422


def test_role_changes_and_event_edits_have_one_atomic_winner(tmp_path, password_hash):
    app=create_app({'TESTING':True,'SECRET_KEY':'test-only','SQLALCHEMY_DATABASE_URI':f"sqlite:///{tmp_path/'events.sqlite3'}"})
    assert app.test_cli_runner().invoke(args=['db','upgrade']).exit_code == 0
    with app.app_context():
        db.session.add(User(id='alice',email='alice@example.org',display_name='Alice',password_hash=password_hash))
        db.session.add(Organization(id='org-a',name='Org',timezone='UTC'));db.session.flush()
        db.session.add(OrganizationMembership(organization_id='org-a',user_id='alice',role='coordinator'));db.session.commit()
    clients=[app.test_client(),app.test_client()]
    for client in clients: assert login(client).status_code==200
    tokens=[csrf(client) for client in clients];barrier=Barrier(2)
    key=str(uuid4())
    def create(index):
        barrier.wait(timeout=5)
        return clients[index].post(path(),json=body(),headers={'X-CSRFToken':tokens[index],'Idempotency-Key':key})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(create,range(2)))
    assert sorted(response.status_code for response in responses)==[200,201]
    assert responses[0].json['event']['id']==responses[1].json['event']['id']
    row=responses[0].json['event']
    barrier=Barrier(2)
    def edit(index):
        barrier.wait(timeout=5)
        return clients[index].patch(path(row['id']),json={'revision':1,'name':f'Winner {index}','roles':[{'id':row['roles'][0]['id'],'name':'Preparation','required_count':index+10}]},headers={'X-CSRFToken':tokens[index]}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool: assert sorted(pool.map(edit,range(2)))==[200,409]
    saved=clients[0].get(path(row['id'])).json['event']
    assert saved['revision']==2
    winner=int(saved['name'][-1])
    assert next(role for role in saved['roles'] if role['name']=='Preparation')['required_count']==winner+10


def test_event_migration_preserves_populated_roles(tmp_path):
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f"sqlite:///{tmp_path/'upgrade.sqlite3'}"})
    runner=app.test_cli_runner();assert runner.invoke(args=['db','upgrade','0004_roster']).exit_code==0
    with app.app_context():
        db.session.execute(text("INSERT INTO organizations(id,name,timezone) VALUES('o','Org','UTC')"))
        db.session.execute(text("INSERT INTO events(id,organization_id,name,date,start_time,end_time) VALUES('e','o','Event','2027-07-15','09:00','12:00')"))
        db.session.execute(text("INSERT INTO event_roles(id,organization_id,event_id,name,required_count) VALUES('r','o','e','Role',2)"));db.session.commit()
    result=runner.invoke(args=['db','upgrade']);assert result.exit_code==0,result.output
    with app.app_context():
        assert db.session.get(Event,'e').revision==1
        assert db.session.get(EventRole,'r').required_count==2
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]


def test_new_events_lock_organization_timezone_policy(auth_client):
    login(auth_client)
    headers={'X-CSRFToken':csrf(auth_client)}
    organization=auth_client.post('/api/organizations',json={'name':'New Event Org','timezone':'America/New_York'},headers=headers).json['organization']
    created=write(auth_client,body(),org=organization['id'])
    assert created.status_code==201 and created.json['event']['timezone']=='America/New_York'
    response=auth_client.patch(f"/api/organizations/{organization['id']}",json={'revision':1,'timezone':'UTC'},headers=headers)
    assert response.status_code==422
    assert auth_client.get(f"/api/organizations/{organization['id']}").json['organization']['timezone']=='America/New_York'


def test_stale_cancelled_form_is_conflict_after_another_editor_reopens(auth_client):
    login(auth_client)
    assert write(auth_client,{'revision':1,'status':'cancelled','confirm_cancel':True},event='ea').status_code==200
    assert write(auth_client,{'revision':2,'status':'open'},event='ea').status_code==200
    response=write(auth_client,{'revision':2,'status':'cancelled','description':'Old editor'},event='ea')
    assert response.status_code==409
    assert auth_client.get(path('ea')).json['event']['status']=='open'
