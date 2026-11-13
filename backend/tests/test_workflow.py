"""Full authoritative scheduling workflow on isolated migrated databases."""
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import pytest
from test_scheduling import app, auth_app as foundation_app, assignment, codes
from test_auth import auth_app as base_auth_app, auth_client, password_hash, login, csrf
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import Event, PublishedAssignment, ScheduleDraft, GroupSeparationOverride, EventRole
from volunteer_scheduler.services.workflow import generate_draft, adjust, publish, draft_data
from volunteer_scheduler.services.groups import save_group
from volunteer_scheduler.security import APIError


@pytest.fixture
def auth_app(foundation_app):
    with foundation_app.app_context():
        for event in db.session.scalars(db.select(Event)):
            event.date+=timedelta(weeks=520)
        db.session.commit()
    return foundation_app


def generate(org='org-a',ids=None,key=None):
    return generate_draft(org,'alice',{'event_ids':ids or ['ea']},key or str(uuid4()))


def test_generate_manual_publish_retry_subset_and_retain_override(auth_app):
    with auth_app.app_context():
        save_group('org-a','alice',{'name':'Transport','member_ids':['p1','p2']},key=str(uuid4()))
        key=str(uuid4());draft=generate(key=key);identity=draft.id
        assert generate(key=key).id==identity
        data=draft_data(draft);assert len(data['assignments'])==2 and data['issues']==[]
        assert {a['volunteer_id'] for a in data['assignments']}=={'p1','p2'}
        # Remove one member deliberately; no partial write without acknowledgment.
        with pytest.raises(APIError) as error:adjust('org-a',identity,'alice',{'revision':1,'assignments':[assignment()]})
        assert error.value.code=='group_acknowledgment_required'
        assert len(draft_data(db.session.get(ScheduleDraft,identity))['assignments'])==2
        draft=adjust('org-a',identity,'alice',{'revision':1,'assignments':[assignment()],'acknowledge_groups':True,'reason':'Separate transport confirmed'})
        assert draft.revision==2
        draft=publish('org-a',identity,'alice',{'revision':2,'approve':True})
        assert draft.status=='published' and draft.reviewed_by_user_id=='alice'
        publish('org-a',identity,'alice',{'revision':2,'approve':True})
        before=db.session.scalar(db.select(PublishedAssignment)).id
        second=generate(ids=['ea2']);publish('org-a',second.id,'alice',{'revision':1,'approve':True})
        assert db.session.get(PublishedAssignment,before)
        assert db.session.scalar(db.select(GroupSeparationOverride).where(GroupSeparationOverride.stage=='published',GroupSeparationOverride.revoked_at.is_(None))).reason=='Separate transport confirmed'
        # Start a revision for the first event and retain existing valid placements.
        revision=generate();assert any(a['volunteer_id']=='p1' for a in draft_data(revision)['assignments'])
        publish('org-a',revision.id,'alice',{'revision':1,'approve':True})
        assert db.session.scalar(db.select(GroupSeparationOverride).where(GroupSeparationOverride.stage=='published',GroupSeparationOverride.revoked_at.is_(None))) is None


def test_manual_hard_constraints_staleness_regeneration_and_approval(auth_app):
    with auth_app.app_context():
        draft=generate();identity=draft.id
        with pytest.raises(APIError):adjust('org-a',identity,'alice',{'revision':1,'assignments':[assignment('pb')],'acknowledge_groups':True,'reason':'Cannot bypass'})
        draft=adjust('org-a',identity,'alice',{'revision':1,'assignments':[]})
        draft=adjust('org-a',identity,'alice',{'revision':2,'assignments':[assignment('p3')]})
        assert draft_data(draft)['assignments'][0]['volunteer_id']=='p3'
        with pytest.raises(APIError):publish('org-a',identity,'alice',{'revision':3,'approve':False})
        db.session.get(EventRole,'ra').required_count=3;db.session.commit()
        with pytest.raises(APIError) as error:publish('org-a',identity,'alice',{'revision':3,'approve':True})
        assert error.value.code=='stale_inputs'
        with pytest.raises(APIError):generate_draft('org-a','alice',{'event_ids':['ea'],'replace_draft_id':identity,'revision':3},str(uuid4()))
        replacement=generate_draft('org-a','alice',{'event_ids':['ea'],'replace_draft_id':identity,'revision':3,'confirm_discard':True},str(uuid4()))
        assert db.session.get(ScheduleDraft,identity).status=='superseded' and replacement.id!=identity


def test_competing_publications_and_failure_rollback(auth_app,monkeypatch):
    with auth_app.app_context():a=generate().id;b=generate().id
    barrier=Barrier(2)
    def commit(identity):
        with auth_app.app_context():
            barrier.wait()
            try:publish('org-a',identity,'alice',{'revision':1,'approve':True});return 200
            except APIError as error:return error.status
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(commit,[a,b]))==[200,409]
    with auth_app.app_context():
        existing=[r.id for r in db.session.scalars(db.select(PublishedAssignment))]
        draft=generate()
        from volunteer_scheduler.services import workflow
        original_add=db.session.add
        def fail_insert(value,*args,**kwargs):
            if isinstance(value,PublishedAssignment):raise RuntimeError('injected publication failure')
            return original_add(value,*args,**kwargs)
        monkeypatch.setattr(db.session,'add',fail_insert)
        with pytest.raises(RuntimeError):publish('org-a',draft.id,'alice',{'revision':1,'approve':True})
        assert [r.id for r in db.session.scalars(db.select(PublishedAssignment))]==existing
        assert db.session.get(ScheduleDraft,draft.id).status=='draft'


def test_api_authorization_csrf_eligibility_and_exclusions(auth_client,auth_app):
    base='/api/organizations/org-a/scheduling'
    assert auth_client.get(base+'/events').status_code==401
    login(auth_client,'bob@example.org');assert auth_client.get(base+'/published').status_code==403
    login(auth_client);assert auth_client.post(base+'/drafts',json={}).status_code==403
    headers={'X-CSRFToken':csrf(auth_client),'Idempotency-Key':str(uuid4())}
    assert auth_client.post(base+'/drafts',json={'event_ids':['eb']},headers=headers).status_code==422
    result=auth_client.post(base+'/drafts',json={'event_ids':['ea']},headers=headers)
    assert result.status_code==200,result.json
    identity=result.json['draft']['id']
    assert auth_client.get('/api/organizations/org-b/scheduling/drafts/'+identity).status_code==403
    revision=auth_client.get('/api/organizations/org-a').json['organization']['revision']
    assert auth_client.patch(base+'/exclusions',json={'revision':revision,'pairs':[['ea','ea2']]},headers=headers).status_code==200
    assert auth_client.post(base+'/drafts/'+identity+'/publish',json={'revision':1,'approve':True},headers=headers).status_code==409
    with auth_app.app_context():
        from volunteer_scheduler.services.scheduling import validate_assignments
        assert 'event_exclusion' in codes(validate_assignments('org-a',[assignment(),assignment('p1','ea2','ra2')],['ea','ea2']))
        db.session.get(Event,'ea').date-=timedelta(weeks=520);db.session.commit()
    assert all(e['id']!='ea' for e in auth_client.get(base+'/events').json['events'])


def test_shared_prototype_engine_fixtures():
    import json
    from pathlib import Path
    from volunteer_scheduler.services.engine import generate as greedy
    fixtures=json.loads((Path(__file__).parents[2]/'tests/fixtures/scheduling-parity.json').read_text())
    for fixture in fixtures:
        people={p['id']:p for p in fixture['people']}
        roles={r['id']:r for e in fixture['events'] for r in e['roles']}
        def validate(values):
            issues=[]
            for row in values:
                if not set(roles[row['role_id']]['tags'])<=set(people[row['volunteer_id']]['tags']):issues.append({'code':'qualification'})
                if sum(v['role_id']==row['role_id'] for v in values)>roles[row['role_id']]['count']:issues.append({'code':'capacity'})
                if sum(v['volunteer_id']==row['volunteer_id'] for v in values)>1:issues.append({'code':'overlap'})
            for event in fixture['events']:
                for members in fixture['groups']:
                    present={v['volunteer_id'] for v in values if v['event_id']==event['id']} & set(members)
                    if present and present!=set(members):issues.append({'code':'group_separation'})
            return issues
        result=greedy([{**e,'priority':e['priority'].lower(),'date':'2099-06-01','start_time':'09:00'} for e in fixture['events']], [{'id':p['id'],'name':p['id']} for p in people.values()],fixture['groups'],[],[],validate)
        assert sorted([v['event_id'],v['role_id'],v['volunteer_id']] for v in result)==sorted(fixture['expected']),fixture['name']


def test_0008_upgrade_preserves_populated_drafts_and_published_rows(tmp_path):
    from volunteer_scheduler import create_app
    from sqlalchemy import text
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f'sqlite:///{tmp_path / "populated-0007.sqlite3"}'})
    runner=app.test_cli_runner();assert runner.invoke(args=['db','upgrade','0007_scheduling']).exit_code==0
    with app.app_context():
        statements=["INSERT INTO organizations(id,name,timezone) VALUES('o','Org','UTC')",
            "INSERT INTO users(id,email,display_name) VALUES('u','u@example.org','Coordinator')",
            "INSERT INTO organization_memberships(id,organization_id,user_id,role) VALUES('m','o','u','coordinator')",
            "INSERT INTO volunteer_profiles(id,organization_id,name) VALUES('v','o','Volunteer')",
            "INSERT INTO events(id,organization_id,name,date,start_time,end_time,status) VALUES('e','o','Event','2035-07-15','09:00','12:00','open')",
            "INSERT INTO event_roles(id,organization_id,event_id,name,required_count) VALUES('r','o','e','Role',2)",
            "INSERT INTO schedule_drafts(id,organization_id,created_by_user_id,input_snapshot,input_fingerprint,status) VALUES('d','o','u','{}','keep','published')",
            "INSERT INTO schedule_draft_events(id,organization_id,draft_id,event_id) VALUES('de','o','d','e')",
            "INSERT INTO proposed_assignments(id,organization_id,draft_id,event_id,role_id,volunteer_id) VALUES('p','o','d','e','r','v')",
            "INSERT INTO published_assignments(id,organization_id,source_draft_id,event_id,role_id,volunteer_id,published_by_user_id) VALUES('a','o','d','e','r','v','u')"]
        for sql in statements:db.session.execute(text(sql))
        db.session.commit()
    result=runner.invoke(args=['db','upgrade']);assert result.exit_code==0,result.output
    with app.app_context():
        assert db.session.get(PublishedAssignment,'a').source_draft_id=='d'
        assert db.session.get(ScheduleDraft,'d').input_fingerprint=='keep'
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]
        assert runner.invoke(args=['db','check']).exit_code==0
        db.session.remove();db.engine.dispose()
