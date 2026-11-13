"""Explicit delegation, private volunteer views, requests, and scheduling regression."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import pytest
from sqlalchemy import text,insert
from sqlalchemy.exc import IntegrityError
from test_workflow import auth_app, foundation_app, base_auth_app, app, generate
from test_auth import auth_client, password_hash, csrf, login
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (ProfileAccess, ProfileAccessDecision, VolunteerRequest, VolunteerProfile,
    PublishedAssignment, Event, EventRole, ScheduleDraft, OrganizationMembership, User)
from volunteer_scheduler.services.workflow import publish,adjust,draft_data
from volunteer_scheduler.services.scheduling import draft_is_stale,validate_assignments

BASE='/api/organizations/org-a'

def path(profile='p1',suffix=''):
    return BASE+'/portal/profiles/'+profile+suffix


def mutate(client,method,url,body,key=None):
    return getattr(client,method)(url,json=body,headers={'X-CSRFToken':csrf(client),**({'Idempotency-Key':key or str(uuid4())} if method=='post' else {})})


def request(client,profile='p1',key=None,event='ea',role='ra'):
    return mutate(client,'post',path(profile,'/requests'),{'event_id':event,'role_id':role},key)


def test_dashboard_profiles_private_assignments_and_revocation(auth_client,auth_app):
    with auth_app.app_context():
        draft=generate();publish('org-a',draft.id,'alice',{'revision':1,'approve':True})
    login(auth_client,'bob@example.org')
    assert [p['id'] for p in auth_client.get(BASE+'/portal/profiles').json['profiles']]==['p1']
    data=auth_client.get(path()).json
    assert data['profile']['name']=='p1' and data['assignments'] and data['assignments'][0]['status']=='confirmed'
    assert not any(field in str(data) for field in ['creation_key','phone_number','password_hash','input_snapshot'])
    assert auth_client.get(path('p2')).status_code==404
    assert auth_client.get(path('pb')).status_code==404
    assert auth_client.get(BASE+'/scheduling/published').status_code==403
    coordinator=auth_app.test_client();login(coordinator)
    revision=coordinator.get(BASE+'/volunteers/p2/access').json['revision']
    response=mutate(coordinator,'patch',BASE+'/volunteers/p2/access',{'revision':revision,'action':'grant','user_id':'bob'})
    assert response.status_code==200
    assert len(auth_client.get(BASE+'/portal/profiles').json['profiles'])==2
    assert mutate(coordinator,'patch',BASE+'/volunteers/p2/access',{'revision':revision,'action':'revoke','user_id':'bob'}).status_code==409
    assert mutate(coordinator,'patch',BASE+'/volunteers/p2/access',{'revision':response.json['revision'],'action':'revoke','user_id':'bob'}).status_code==200
    assert auth_client.get(path('p2')).status_code==404
    assert mutate(auth_client,'patch',path('p2','/availability'),{'revision':1,'weekly':[]}).status_code==404
    with auth_app.app_context():
        assert [a.action for a in db.session.scalars(db.select(ProfileAccessDecision).order_by(ProfileAccessDecision.created_at))]==['grant','revoke']
        assert db.session.scalar(db.select(ProfileAccessDecision)).actor_id=='alice'
        db.session.add(ProfileAccess(organization_id='org-a',user_id='bob',volunteer_profile_id='p3'));db.session.commit()
    assert request(auth_client,profile='p3').json['error']=='role_filled'


def test_request_retry_duplicate_withdraw_history_and_confirmed_survives(auth_client,auth_app):
    login(auth_client,'bob@example.org');key=str(uuid4())
    original=request(auth_client,key=key);assert original.status_code==201,original.json
    row=original.json['request'];assert request(auth_client,key=key).json['request']['id']==row['id']
    assert request(auth_client).status_code==409
    assert request(auth_client,key=key,event='ea2',role='ra2').status_code==409
    bad=mutate(auth_client,'patch',path(suffix='/requests/'+row['id']),{'revision':1,'confirm':False});assert bad.status_code==422
    with auth_app.app_context():
        draft=generate();publish('org-a',draft.id,'alice',{'revision':1,'approve':True})
        before=[a.id for a in db.session.scalars(db.select(PublishedAssignment))]
    withdrawal=mutate(auth_client,'patch',path(suffix='/requests/'+row['id']),{'revision':1,'confirm':True})
    assert withdrawal.status_code==200 and withdrawal.json['request']['status']=='withdrawn'
    again=mutate(auth_client,'patch',path(suffix='/requests/'+row['id']),{'revision':1,'confirm':True})
    assert again.json==withdrawal.json
    assert request(auth_client,key=key).json['request']['status']=='withdrawn'
    assert request(auth_client).status_code==409  # already confirmed, not an implicit new assignment
    with auth_app.app_context():assert [a.id for a in db.session.scalars(db.select(PublishedAssignment))]==before
    history=auth_client.get(path(suffix='/requests')).json['requests'];assert history[0]['status']=='withdrawn'
    coordinator=auth_app.test_client();login(coordinator)
    listed=coordinator.get(BASE+'/events/ea/requests').json['requests'];assert listed[0]['volunteer_name']=='p1'


def test_request_eligibility_scope_csrf_and_no_self_grants(auth_client,auth_app):
    assert auth_client.get(BASE+'/portal/profiles').status_code==401
    login(auth_client,'bob@example.org')
    assert auth_client.post(path(suffix='/requests'),json={'event_id':'ea','role_id':'ra'}).status_code==403
    assert request(auth_client,profile='p2').status_code==404
    assert request(auth_client,event='eb',role='rb').status_code==422
    assert request(auth_client,role='ra2').status_code==404
    for suffix in ['/volunteers/p1/access','/volunteers/p1/qualifications','/volunteers/p2/availability','/scheduling/drafts/no/publish','']:
        assert mutate(auth_client,'patch' if suffix!='/scheduling/drafts/no/publish' else 'post',BASE+suffix,{'revision':1}).status_code==403
    assert auth_client.get(BASE+'/scheduling/drafts/no').status_code==403
    assert mutate(auth_client,'patch',path(suffix='/availability'),{'revision':1,'qualification_ids':[]}).status_code==422
    assert mutate(auth_client,'patch',path(suffix='/availability'),{'revision':1,'weekly':[]}).status_code==200
    assert request(auth_client).status_code==422
    with auth_app.app_context():
        db.session.get(Event,'ea').status='cancelled';db.session.commit()
    assert auth_client.get(path(suffix='/opportunities')).json['events'][0]['id']=='ea2'
    assert request(auth_client).status_code==422
    coordinator=auth_app.test_client();login(coordinator)
    for user in ['outsider','disabled']:
        rev=coordinator.get(BASE+'/volunteers/p2/access').json['revision']
        assert mutate(coordinator,'patch',BASE+'/volunteers/p2/access',{'revision':rev,'action':'grant','user_id':user}).status_code==422


def test_self_availability_stales_draft_and_warns_without_unassignment(auth_client,auth_app):
    login(auth_client,'bob@example.org')
    with auth_app.app_context():
        published=generate();publish('org-a',published.id,'alice',{'revision':1,'approve':True})
        draft_id=generate().id
    current=auth_client.get(path(suffix='/availability')).json
    assert mutate(auth_client,'patch',path(suffix='/availability'),{'revision':current['revision'],'exceptions':[{'date':auth_client.get(path()).json['assignments'][0]['event']['date'],'intervals':[]}]}).status_code==200
    data=auth_client.get(path()).json
    assert data['assignments'][0]['needs_attention'] and data['assignments'][0]['status']=='confirmed'
    with auth_app.app_context():assert draft_is_stale(db.session.get(ScheduleDraft,draft_id))
    assert mutate(auth_client,'patch',path(suffix='/availability'),{'revision':current['revision'],'weekly':[]}).status_code==409


def test_requests_soft_preference_and_manual_constraints(auth_client,auth_app):
    coordinator=auth_app.test_client();login(coordinator)
    rev=coordinator.get(BASE+'/volunteers/p3/access').json['revision']
    assert mutate(coordinator,'patch',BASE+'/volunteers/p3/access',{'revision':rev,'action':'grant','user_id':'bob'}).status_code==200
    login(auth_client,'bob@example.org')
    with auth_app.app_context():draft_id=generate().id
    assert request(auth_client,profile='p3').status_code==201
    with auth_app.app_context():
        assert draft_is_stale(db.session.get(ScheduleDraft,draft_id))
        draft=generate();data=draft_data(draft)
        assert any(a['volunteer_id']=='p3' for a in data['assignments'])
        values=[{'event_id':'ea','role_id':'ra','volunteer_id':v} for v in ['p1','p2','p3']]
        from volunteer_scheduler.security import APIError
        with pytest.raises(APIError):adjust('org-a',draft.id,'alice',{'revision':1,'assignments':values})
        assert db.session.get(ScheduleDraft,draft.id).revision==1
        # Same volunteer in touching events is allowed; overlapping events are rejected.
        db.session.get(Event,'ea2').start_time=db.session.get(Event,'ea').start_time;db.session.commit()
        issues=validate_assignments('org-a',[{'event_id':'ea','role_id':'ra','volunteer_id':'p3'},{'event_id':'ea2','role_id':'ra2','volunteer_id':'p3'}],['ea','ea2'])
        assert any(i['code']=='overlap' for i in issues)


def test_concurrent_request_writers_are_single_active(auth_app):
    clients=[auth_app.test_client(),auth_app.test_client()]
    for client in clients:login(client,'bob@example.org')
    tokens=[csrf(c) for c in clients];barrier=Barrier(2);key=str(uuid4())
    def send(index):
        barrier.wait()
        return clients[index].post(path(suffix='/requests'),json={'event_id':'ea','role_id':'ra'},headers={'X-CSRFToken':tokens[index],'Idempotency-Key':key}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(send,range(2)))==[200,201]
    with auth_app.app_context():
        row=db.session.scalar(db.select(VolunteerRequest))
        assert db.session.scalar(db.select(db.func.count()).select_from(VolunteerRequest))==1
        with pytest.raises(IntegrityError),db.session.begin_nested():
            db.session.execute(insert(VolunteerRequest.__table__).values(organization_id='org-a',event_id='ea',role_id='ra2',volunteer_id='p2',requested_by_user_id='bob',creation_key='bad',creation_fingerprint='bad',status='requested'))


def test_populated_0008_migration_preserves_explicit_grants(tmp_path):
    from volunteer_scheduler import create_app
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f'sqlite:///{tmp_path / "legacy-grants.sqlite3"}'})
    runner=app.test_cli_runner();assert runner.invoke(args=['db','upgrade','0008_workflow']).exit_code==0
    with app.app_context():
        for sql in ["INSERT INTO organizations(id,name,timezone) VALUES('o','Org','UTC')",
            "INSERT INTO users(id,email,display_name) VALUES('u','u@example.org','User')",
            "INSERT INTO organization_memberships(id,organization_id,user_id,role) VALUES('m','o','u','volunteer')",
            "INSERT INTO volunteer_profiles(id,organization_id,name) VALUES('v','o','Volunteer')",
            "INSERT INTO profile_access(id,organization_id,user_id,volunteer_profile_id) VALUES('grant','o','u','v')"]:
            db.session.execute(text(sql))
        db.session.commit()
    result=runner.invoke(args=['db','upgrade']);assert result.exit_code==0,result.output
    with app.app_context():
        assert db.session.get(ProfileAccess,'grant').volunteer_profile_id=='v'
        assert db.session.scalar(db.select(db.func.count()).select_from(ProfileAccessDecision))==0
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]
        assert runner.invoke(args=['db','check']).exit_code==0
        db.session.remove();db.engine.dispose()


def test_operator_volunteer_membership_does_not_imply_profile_grant(auth_app):
    result=auth_app.test_cli_runner().invoke(args=['auth','grant-volunteer','--email','outsider@example.org','--organization-id','org-a'])
    assert result.exit_code==0,result.output
    client=auth_app.test_client();login(client,'outsider@example.org')
    assert client.get(BASE+'/portal/profiles').json['profiles']==[]
    assert client.get(path()).status_code==404
    duplicate=auth_app.test_cli_runner().invoke(args=['auth','grant-volunteer','--email','outsider@example.org','--organization-id','org-a'])
    assert duplicate.exit_code!=0
