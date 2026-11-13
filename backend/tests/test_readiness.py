"""Availability, qualification sets, evaluations, scope, and aggregate revisions."""
from uuid import uuid4
import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError
from test_auth import auth_app as base_auth_app, auth_client, password_hash, login, csrf
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (AvailabilityDay, AvailabilityInterval, Qualification, VolunteerQualification, RoleQualification, VolunteerProfile, OrganizationMembership, EventRole)


@pytest.fixture
def auth_app(base_auth_app):
    with base_auth_app.app_context():
        db.session.add(Qualification(id='q-a', organization_id='org-a', name='Food Handler', normalized_name='food handler'))
        db.session.add(Qualification(id='q-b', organization_id='org-b', name='Foreign', normalized_name='foreign'))
        db.session.add(EventRole(id='role-a', organization_id='org-a', event_id='ea', name='Preparation', required_count=2))
        db.session.add(EventRole(id='role-b', organization_id='org-b', event_id='eb', name='Foreign', required_count=1))
        db.session.commit()
    return base_auth_app


def prefix(org='org-a'):
    return f'/api/organizations/{org}'


def endpoint(kind='availability', volunteer='p1', org='org-a'):
    return f'{prefix(org)}/volunteers/{volunteer}/{kind}'


def patch(client, path, body):
    return client.patch(path,json=body,headers={'X-CSRFToken':csrf(client)})


def preview(client, volunteer='p1', event='ea', role='role-a', org='org-a'):
    return client.get(endpoint('eligibility',volunteer,org)+f'?event_id={event}&role_id={role}')


def interval(start='09:00',end='12:00'):
    return {'start_time':start,'end_time':end}


def test_weekly_persistence_order_ids_and_full_coverage(auth_client,auth_app):
    login(auth_client)
    assert preview(auth_client).json['availability']['code']=='unknown'
    response=patch(auth_client,endpoint(),{'revision':1,'weekly':[{'weekday':3,'intervals':[interval('14:00','17:00'),interval()]}]})
    assert response.status_code==200
    saved=response.json
    assert saved['timezone']=='America/New_York' and saved['revision']==2
    assert saved['weekly'][0]['intervals'][0]['start_time']=='09:00:00'
    day_id=saved['weekly'][0]['id']
    assert preview(auth_client).json['eligible'] is True
    assert patch(auth_client,endpoint(),{'revision':2,'weekly':[{'weekday':3,'intervals':[interval(),interval('14:00','17:00')]}]}).json['weekly'][0]['id']==day_id
    with auth_app.app_context():
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]


def test_date_exceptions_replace_weekly_and_removal_restores(auth_client):
    login(auth_client)
    patch(auth_client,endpoint(),{'revision':1,'weekly':[{'weekday':3,'intervals':[interval()]}]})
    assert preview(auth_client).json['eligible']
    result=patch(auth_client,endpoint(),{'revision':2,'exceptions':[{'date':'2026-07-15','intervals':[]}]})
    assert result.status_code==200 and result.json['weekly']
    assert preview(auth_client).json['availability']['code']=='unavailable'
    result=patch(auth_client,endpoint(),{'revision':3,'exceptions':[{'date':'2026-07-15','intervals':[interval('10:00','11:00')]}]})
    assert result.status_code==200 and not preview(auth_client).json['eligible']
    patch(auth_client,endpoint(),{'revision':4,'exceptions':[]})
    assert preview(auth_client).json['eligible']
    patch(auth_client,endpoint(),{'revision':5,'weekly':[],'exceptions':[{'date':'2026-07-15','intervals':[interval()]}]})
    assert preview(auth_client).json['eligible']


def test_adjacent_intervals_do_not_merge_and_explicit_days_are_not_unknown(auth_client):
    login(auth_client)
    patch(auth_client,endpoint(),{'revision':1,'weekly':[{'weekday':3,'intervals':[interval('09:00','10:00'),interval('10:00','12:00')]}]})
    assert preview(auth_client).json['availability']['code']=='unavailable'
    patch(auth_client,endpoint(),{'revision':2,'weekly':[{'weekday':3,'intervals':[]}]})
    assert preview(auth_client).json['availability']['code']=='unavailable'
    patch(auth_client,endpoint(),{'revision':3,'weekly':[]})
    assert preview(auth_client).json['availability']['code']=='unknown'


@pytest.mark.parametrize('change',[
    {'weekly':[{'weekday':7,'intervals':[]}]}, {'weekly':[{'weekday':True,'intervals':[]}]},
    {'weekly':[{'weekday':-1,'intervals':[]}]}, {'weekly':None},
    {'weekly':[{'weekday':3,'intervals':[interval('12:00','09:00')]}]},
    {'weekly':[{'weekday':3,'intervals':[interval('09:00','11:00'),interval('10:00','12:00')]}]},
    {'weekly':[{'weekday':3,'intervals':[interval('24:00','25:00')]}]},
    {'weekly':[{'weekday':3,'intervals':[]},{'weekday':3,'intervals':[]}]},
    {'weekly':[{'weekday':3,'intervals':[],'organization_id':'org-b'}]},
    {'exceptions':[{'date':'2026-02-30','intervals':[]}]},
    {'exceptions':[{'date':'2026-07-15','intervals':[]},{'date':'2026-07-15','intervals':[]}]},
    {'exceptions':[{'date':'2026-03-08','intervals':[interval('02:30','04:00')]}]},
    {'exceptions':[{'date':'2026-11-01','intervals':[interval('01:30','03:00')]}]},
    {'qualification_ids':['q-a']}, {'weekly':[{'weekday':3,'intervals':[{'start_time':'09:00'}]}]},
])
def test_bad_collection_is_atomic(auth_client,change):
    login(auth_client)
    original=auth_client.get(endpoint()).json
    response=patch(auth_client,endpoint(),{'revision':1,**change})
    assert response.status_code==422 and response.json['fields']
    assert auth_client.get(endpoint()).json==original


def test_availability_and_qualification_sets_share_volunteer_revision(auth_client):
    login(auth_client)
    assert patch(auth_client,endpoint(),{'revision':1,'weekly':[]}).status_code==200
    assert patch(auth_client,endpoint('qualifications'),{'revision':1,'qualification_ids':['q-a']}).status_code==409
    assert patch(auth_client,endpoint('qualifications'),{'revision':2,'qualification_ids':['q-a']}).status_code==200
    assert patch(auth_client,endpoint(),{'revision':2,'weekly':[]}).status_code==409
    assert auth_client.get(endpoint('qualifications')).json['qualification_ids']==['q-a']
    assert patch(auth_client,endpoint('qualifications'),{'revision':3,'qualification_ids':[]}).json['qualification_ids']==[]


def test_catalog_normalization_idempotency_and_updates(auth_client):
    login(auth_client)
    headers={'X-CSRFToken':csrf(auth_client),'Idempotency-Key':str(uuid4())}
    path=prefix()+'/qualifications'
    created=auth_client.post(path,json={'name':' CPR   Certified ','description':'Coordinator attested'},headers=headers)
    assert created.status_code==201
    row=created.json['qualification'];assert row['name']=='CPR Certified'
    assert auth_client.post(path,json={'name':'CPR Certified','description':'Coordinator attested'},headers=headers).status_code==200
    duplicate=auth_client.post(path,json={'name':'cpr certified'},headers={**headers,'Idempotency-Key':str(uuid4())})
    assert duplicate.status_code==409 and duplicate.json['error']=='duplicate_qualification'
    assert patch(auth_client,path+'/'+row['id'],{'revision':1,'name':'CPR Certificate'}).json['qualification']['id']==row['id']
    assert patch(auth_client,path+'/'+row['id'],{'revision':1,'description':'Stale'}).status_code==409
    assert auth_client.get(path+'?q=cpr&limit=1').json['page']['total']==1


def set_role(client, ids, **changes):
    row=client.get(prefix()+'/events/ea').json['event']
    return patch(client,prefix()+'/events/ea',{'revision':row['revision'],'roles':[{'id':'role-a','name':'Preparation','required_count':2,'required_qualification_ids':ids,**changes}]})


def test_requirements_matching_review_policy_and_inactive_status(auth_client,auth_app):
    login(auth_client)
    assert preview(auth_client).json['qualifications']['qualified']
    result=set_role(auth_client,['q-a'])
    assert result.status_code==200 and result.json['event']['revision']==2
    assert preview(auth_client).json['qualifications']['missing']==[{'id':'q-a','name':'Food Handler'}]
    patch(auth_client,endpoint('qualifications'),{'revision':1,'qualification_ids':['q-a']})
    assert preview(auth_client).json['qualifications']['qualified']
    assert set_role(auth_client,['q-a'],eligibility_description='Food handler needed',eligibility_reviewed=False).status_code==200
    assert preview(auth_client).json['qualifications']['code']=='needs_review'
    set_role(auth_client,['q-a'],eligibility_reviewed=True)
    assert preview(auth_client).json['qualifications']['qualified']
    set_role(auth_client,[],eligibility_reviewed=True)
    assert preview(auth_client).json['qualifications']['code']=='needs_review'
    set_role(auth_client,[],eligibility_description='',description='Informational instructions')
    assert preview(auth_client).json['qualifications']['qualified']
    with auth_app.app_context():
        db.session.get(VolunteerProfile,'p1').status='inactive';db.session.commit()
    result=preview(auth_client).json
    assert result['availability']['code']==result['qualifications']['code']=='inactive'


def test_every_qualification_is_required_and_cross_org_sets_rejected(auth_client):
    login(auth_client)
    created=auth_client.post(prefix()+'/qualifications',json={'name':'Driver'},headers={'X-CSRFToken':csrf(auth_client),'Idempotency-Key':str(uuid4())}).json['qualification']
    set_role(auth_client,['q-a',created['id']])
    patch(auth_client,endpoint('qualifications'),{'revision':1,'qualification_ids':['q-a']})
    assert preview(auth_client).json['qualifications']['missing']==[{'id':created['id'],'name':'Driver'}]
    for ids in [['q-b'],['q-a','q-a'],None,['missing']]:
        assert patch(auth_client,endpoint('qualifications'),{'revision':2,'qualification_ids':ids}).status_code==422
    original=auth_client.get(prefix()+'/events/ea').json['event']
    assert set_role(auth_client,['q-b']).status_code==422
    assert auth_client.get(prefix()+'/events/ea').json['event']==original
    assert preview(auth_client,role='role-b').status_code==404
    assert preview(auth_client,volunteer='pb').status_code==404
    assert preview(auth_client,event='eb').status_code==404


def test_role_requirements_never_bypass_parent_revision_and_survive_omission(auth_client):
    login(auth_client)
    assert set_role(auth_client,['q-a']).status_code==200
    stale=patch(auth_client,prefix()+'/events/ea',{'revision':1,'roles':[{'id':'role-a','name':'Preparation','required_count':2,'required_qualification_ids':[]}]})
    assert stale.status_code==409
    assert patch(auth_client,prefix()+'/events/ea',{'revision':2,'roles':[{'id':'role-a','name':'Preparation','required_count':3}]}).status_code==200
    response=auth_client.get(prefix()+'/events/ea/roles/role-a/requirements')
    assert response.json['event_revision']==3 and response.json['role']['required_qualification_ids']==['q-a']
    assert auth_client.patch(prefix()+'/events/ea/roles/role-a/requirements',json={}).status_code==405


@pytest.mark.parametrize('kind',['availability','qualifications','eligibility'])
def test_coordinator_scope_privacy_and_csrf(auth_client,auth_app,kind):
    assert auth_client.get(endpoint(kind)).status_code==401
    login(auth_client,'bob@example.org') # Bob already has ProfileAccess and matching household email.
    assert auth_client.get(endpoint(kind)).status_code==403
    assert patch(auth_client,endpoint(kind),{'revision':1}).status_code==(405 if kind=='eligibility' else 403)
    login(auth_client)
    assert auth_client.get(endpoint(kind,org='org-c')).status_code==404
    if kind!='eligibility':
        assert auth_client.patch(endpoint(kind),json={'revision':1}).status_code==403
    with auth_app.app_context():
        db.session.get(OrganizationMembership,'alice-org-a').status='inactive';db.session.commit()
    assert auth_client.get(endpoint(kind)).status_code==404


@pytest.mark.parametrize('model,data',[
    (VolunteerQualification,{'organization_id':'org-a','volunteer_id':'p1','qualification_id':'q-b'}),
    (RoleQualification,{'organization_id':'org-a','role_id':'role-a','qualification_id':'q-b'}),
    (RoleQualification,{'organization_id':'org-a','role_id':'role-b','qualification_id':'q-a'}),
    (AvailabilityDay,{'organization_id':'org-a','volunteer_id':'pb','weekday':1}),
    (AvailabilityDay,{'organization_id':'org-a','volunteer_id':'p1','weekday':8}),
])
def test_database_scope_constraints_cannot_be_bypassed(auth_app,model,data):
    with auth_app.app_context():
        with pytest.raises(IntegrityError):
            with db.session.begin_nested():
                db.session.execute(insert(model.__table__).values(**data))


def test_populated_migration_retains_volunteers_roles_and_sets_safe_defaults(tmp_path):
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f"sqlite:///{tmp_path/'migration.sqlite3'}"})
    runner=app.test_cli_runner();assert runner.invoke(args=['db','upgrade','0005_events']).exit_code==0
    with app.app_context():
        for sql in ["INSERT INTO organizations(id,name,timezone) VALUES('o','Org','UTC')",
            "INSERT INTO volunteer_profiles(id,organization_id,name) VALUES('v','o','Volunteer')",
            "INSERT INTO events(id,organization_id,name,date,start_time,end_time) VALUES('e','o','Event','2027-07-15','09:00','12:00')",
            "INSERT INTO event_roles(id,organization_id,event_id,name,required_count,description) VALUES('r','o','e','Role',1,'Informational')"]:
            db.session.execute(text(sql))
        db.session.commit()
    result=runner.invoke(args=['db','upgrade']);assert result.exit_code==0,result.output
    with app.app_context():
        role=db.session.get(EventRole,'r')
        assert role.description=='Informational' and role.eligibility_description is None and not role.eligibility_reviewed
        assert db.session.get(VolunteerProfile,'v').revision==1
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]


def test_availability_definitions_prevent_timezone_reinterpretation(auth_client):
    login(auth_client)
    organization=auth_client.post('/api/organizations',json={'name':'Availability Org','timezone':'UTC'},headers={'X-CSRFToken':csrf(auth_client)}).json['organization']
    volunteer=auth_client.post(f"{prefix(organization['id'])}/volunteers",json={'name':'Person'},headers={'X-CSRFToken':csrf(auth_client),'Idempotency-Key':str(uuid4())}).json['volunteer']
    path=endpoint('availability',volunteer['id'],organization['id'])
    assert patch(auth_client,path,{'revision':1,'weekly':[{'weekday':1,'intervals':[]}]}).status_code==200
    response=patch(auth_client,prefix(organization['id']),{'revision':1,'timezone':'America/New_York'})
    assert response.status_code==422 and 'timezone' in response.json['fields']
    assert auth_client.get(path).json['timezone']=='UTC'


def test_catalog_and_requirement_reads_require_coordinator_scope(auth_client):
    assert auth_client.get(prefix()+'/qualifications').status_code==401
    login(auth_client,'bob@example.org')
    assert auth_client.get(prefix()+'/qualifications').status_code==403
    assert auth_client.post(prefix()+'/qualifications',json={'name':'Self Granted'},headers={'X-CSRFToken':csrf(auth_client),'Idempotency-Key':str(uuid4())}).status_code==403
    assert auth_client.get(prefix()+'/events/ea/roles/role-a/requirements').status_code==403
    login(auth_client)
    assert auth_client.get(prefix()+'/qualifications/q-b').status_code==404
    assert auth_client.get(prefix()+'/events/ea/roles/role-b/requirements').status_code==404
    assert auth_client.post(prefix()+'/qualifications',json={'name':'No CSRF'}).status_code==403
    assert patch(auth_client,prefix()+'/qualifications/q-a',{'revision':1,'normalized_name':'forged'}).status_code==422


@pytest.mark.parametrize('model,values',[
    (VolunteerQualification,{'organization_id':'org-a','volunteer_id':'p1','qualification_id':'q-a'}),
    (RoleQualification,{'organization_id':'org-a','role_id':'role-a','qualification_id':'q-a'}),
    (AvailabilityDay,{'organization_id':'org-a','volunteer_id':'p1','weekday':3}),
])
def test_duplicate_associations_and_day_definitions_are_database_rejected(auth_app,model,values):
    with auth_app.app_context():
        db.session.execute(insert(model.__table__).values(**values));db.session.commit()
        with pytest.raises(IntegrityError):
            with db.session.begin_nested():
                db.session.execute(insert(model.__table__).values(**values))


def test_database_interval_order_and_integer_weekday(auth_app):
    from datetime import time
    with auth_app.app_context():
        day=AvailabilityDay(id='day',organization_id='org-a',volunteer_id='p1',weekday=3)
        db.session.add(day);db.session.commit()
        with pytest.raises(IntegrityError):
            with db.session.begin_nested():
                db.session.execute(insert(AvailabilityInterval.__table__).values(organization_id='org-a',day_id='day',start_time=time(12),end_time=time(9)))
        with pytest.raises(IntegrityError):
            with db.session.begin_nested():
                db.session.execute(insert(AvailabilityDay.__table__).values(organization_id='org-a',volunteer_id='p2',weekday=3.5))


@pytest.mark.parametrize('kind',['availability','qualifications'])
def test_simultaneous_collection_updates_have_one_winner(tmp_path,password_hash,kind):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from volunteer_scheduler.models import Organization, User
    app=create_app({'TESTING':True,'SECRET_KEY':'test-only','SQLALCHEMY_DATABASE_URI':f"sqlite:///{tmp_path/'race.sqlite3'}"})
    assert app.test_cli_runner().invoke(args=['db','upgrade']).exit_code==0
    with app.app_context():
        db.session.add(Organization(id='org-a',name='Org',timezone='UTC'))
        db.session.add(User(id='alice',email='alice@example.org',display_name='Alice',password_hash=password_hash));db.session.flush()
        db.session.add(OrganizationMembership(organization_id='org-a',user_id='alice',role='coordinator'))
        db.session.add(VolunteerProfile(id='p1',organization_id='org-a',name='Person'))
        for identity in ['q1','q2']:
            db.session.add(Qualification(id=identity,organization_id='org-a',name=identity,normalized_name=identity))
        db.session.commit()
    clients=[app.test_client(),app.test_client()]
    for client in clients: assert login(client).status_code==200
    tokens=[csrf(client) for client in clients];barrier=Barrier(2)
    def update(index):
        barrier.wait(timeout=5)
        values={'qualification_ids':['q1' if index==0 else 'q2']} if kind=='qualifications' else {'weekly':[{'weekday':1,'intervals':[interval('09:00','10:00' if index==0 else '11:00')]}]}
        return clients[index].patch(endpoint(kind),json={'revision':1,**values},headers={'X-CSRFToken':tokens[index]})
    with ThreadPoolExecutor(max_workers=2) as pool: responses=list(pool.map(update,range(2)))
    assert sorted(item.status_code for item in responses)==[200,409]
    current=clients[0].get(endpoint(kind)).json
    winner=next(item.json for item in responses if item.status_code==200)
    assert current==winner and current['revision']==2


def test_eligibility_review_is_reset_when_requirements_or_notes_change(auth_client):
    login(auth_client)
    assert set_role(auth_client,['q-a'],eligibility_description='Reviewed note',eligibility_reviewed=True).status_code==200
    assert set_role(auth_client,['q-a'],eligibility_description='A different unresolved requirement').json['event']['roles'][0]['eligibility_reviewed'] is False
    assert preview(auth_client).json['qualifications']['code']=='needs_review'


@pytest.mark.parametrize('ids',[[{}],[[]],'q-a',True])
def test_malformed_role_qualification_sets_are_field_errors(auth_client,ids):
    login(auth_client)
    response=set_role(auth_client,ids)
    assert response.status_code==422
    assert 'roles.0.required_qualification_ids' in response.json['fields']
