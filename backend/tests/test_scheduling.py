"""Persistent groups and proposal invariants; publication remains deliberately absent."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError

from test_auth import auth_app as base_auth_app, auth_client, password_hash, login, csrf
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (Organization, VolunteerProfile, Event, EventRole, AvailabilityDay,
    AvailabilityInterval, Qualification, VolunteerQualification, RoleQualification, SchedulingGroup,
    SchedulingGroupMember, ScheduleDraft, ScheduleDraftEvent, ProposedAssignment, PublishedAssignment,
    GroupSeparationOverride)
from volunteer_scheduler.security import APIError
from volunteer_scheduler.services.groups import save_group
from volunteer_scheduler.services.scheduling import (create_draft, save_proposal, draft_is_stale,
    validate_assignments, publication_context, override_applies, foundation_status)


@pytest.fixture
def app(tmp_path):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'test-only',
        'SQLALCHEMY_DATABASE_URI': f'sqlite:///{tmp_path / "scheduling.sqlite3"}'})
    yield app
    with app.app_context():
        db.session.remove(); db.engine.dispose()


@pytest.fixture
def auth_app(base_auth_app):
    with base_auth_app.app_context():
        db.session.get(Event, 'ea').status = 'open'
        db.session.get(Event, 'eb').status = 'open'
        db.session.add(VolunteerProfile(id='p3', organization_id='org-a', name='Third'))
        db.session.add(Event(id='ea2', organization_id='org-a', name='Second', status='open',
            date=date(2026, 7, 15), start_time=time(12), end_time=time(14)))
        db.session.flush()
        for identity, org, event, count in [('ra','org-a','ea',2),('ra2','org-a','ea2',2),('rb','org-b','eb',1)]:
            db.session.add(EventRole(id=identity, organization_id=org, event_id=event, name=identity, required_count=count))
        for volunteer in ['p1','p2','p3']:
            day = AvailabilityDay(organization_id='org-a', volunteer_id=volunteer, weekday=3)
            db.session.add(day); db.session.flush()
            db.session.add(AvailabilityInterval(organization_id='org-a',day_id=day.id,start_time=time(8),end_time=time(18)))
        db.session.commit()
    return base_auth_app


def path(suffix='groups', org='org-a'):
    return f'/api/organizations/{org}/{suffix}'


def request(client, method, suffix, body, key=None):
    return getattr(client,method)(path(suffix),json=body,headers={'X-CSRFToken':csrf(client),**({'Idempotency-Key':key} if key else {})})


def group(client, ids=None, key=None):
    return request(client,'post','groups',{'name':'Together','member_ids':ids or ['p1','p2']},key or str(uuid4()))


def assignment(volunteer='p1', event='ea', role='ra'):
    return {'volunteer_id':volunteer,'event_id':event,'role_id':role}


def published(draft, volunteer='p1', event='ea', role='ra'):
    row=PublishedAssignment(organization_id='org-a',source_draft_id=draft.id,event_id=event,role_id=role,
        volunteer_id=volunteer,published_by_user_id='alice')
    db.session.add(row);db.session.commit()
    return row


def decision(draft, group_id, stage='draft'):
    row=GroupSeparationOverride(organization_id='org-a',draft_id=draft.id,event_id='ea',group_id=group_id,
        stage=stage,group_revision=1,member_ids=['p1','p2'],present_volunteer_ids=['p1'],
        acknowledged_by_user_id='alice',reason='Coordinator reviewed transport arrangements')
    db.session.add(row);db.session.commit()
    return row


def codes(issues):
    return {issue['code'] for issue in issues}


def test_group_crud_replay_revision_and_preserved_people(auth_client,auth_app):
    login(auth_client);key=str(uuid4());response=group(auth_client,key=key)
    assert response.status_code==201
    row=response.json['group'];identity=row['id']
    assert row['member_ids']==['p1','p2'] and row['revision']==1
    assert group(auth_client,ids=['p2','p1'],key=key).json['group']['id']==identity
    assert request(auth_client,'post','groups',{'name':'Changed','member_ids':['p1','p2']},key).status_code==409
    assert auth_client.get(path('groups?volunteer_id=p1')).json['groups'][0]['id']==identity
    assert request(auth_client,'patch',f'groups/{identity}',{'revision':1,'description':'Transport','member_ids':['p1','p3']}).status_code==200
    assert request(auth_client,'patch',f'groups/{identity}',{'revision':1,'name':'Stale'}).status_code==409
    assert request(auth_client,'delete',f'groups/{identity}',{'revision':1}).status_code==409
    assert request(auth_client,'delete',f'groups/{identity}',{'revision':2}).status_code==204
    assert auth_client.get(path()).json['groups']==[]
    assert group(auth_client,key=key).json['group']['archived'] is True
    assert group(auth_client).status_code==201
    with auth_app.app_context():
        assert db.session.get(VolunteerProfile,'p1') and db.session.get(VolunteerProfile,'p3')
        assert db.session.get(SchedulingGroup,identity).archived_member_ids==['p1','p3']
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]


def test_group_validation_scope_and_multi_record_rollback(auth_client):
    login(auth_client)
    for ids in [['p1'],['p1','p1'],['p1','pb'],['p1','missing'],[None,'p1']]:
        assert group(auth_client,ids).status_code==422
    first=group(auth_client).json['group']
    assert group(auth_client,['p2','p3']).status_code==422
    bad=request(auth_client,'patch',f"groups/{first['id']}",{'revision':1,'name':'Must roll back','member_ids':['p1','pb']})
    assert bad.status_code==422
    assert auth_client.get(path(f"groups/{first['id']}")).json['group']==first
    assert request(auth_client,'patch',f"groups/{first['id']}",{'revision':1}).status_code==422
    assert request(auth_client,'patch',f"groups/{first['id']}",{'revision':True,'name':'Bad'}).status_code==422
    assert request(auth_client,'patch',f"groups/{first['id']}",{'revision':1,'organization_id':'org-b'}).status_code==422
    assert auth_client.get(path('groups?limit=101')).status_code==422
    assert auth_client.get(path('groups?volunteer_id=pb')).status_code==404


def test_group_and_scheduling_permissions_and_csrf(auth_client):
    assert auth_client.get(path()).status_code==401
    assert auth_client.get(path('scheduling')).status_code==401
    login(auth_client,'bob@example.org')
    assert auth_client.get(path()).status_code==403
    assert group(auth_client).status_code==403
    assert auth_client.get(path('scheduling')).status_code==403
    login(auth_client)
    row=group(auth_client).json['group']
    assert auth_client.post(path(),json={'name':'Unsafe'}).status_code==403
    assert auth_client.delete(path(f"groups/{row['id']}"),json={'revision':1}).status_code==403
    assert auth_client.get(path(org='org-c')).status_code==404
    assert auth_client.get(path(org='org-b')).status_code==403
    assert auth_client.get(path('scheduling',org='org-c')).status_code==404
    assert auth_client.post(path('scheduling/generate'),json={},headers={'X-CSRFToken':csrf(auth_client)}).status_code==404
    assert auth_client.get(path('groups/missing')).status_code==404


def test_assignment_database_relationships_and_uniqueness(auth_app):
    with auth_app.app_context():
        draft=create_draft('org-a',['ea'],'alice')
        values=dict(organization_id='org-a',draft_id=draft.id,event_id='ea',role_id='ra',volunteer_id='p1')
        db.session.add(ProposedAssignment(**values));db.session.commit()
        for changes in [{},{'volunteer_id':'pb'},{'role_id':'rb','volunteer_id':'p2'},{'role_id':'ra2','volunteer_id':'p2'}, {'event_id':'ea2','role_id':'ra2'}, {'organization_id':'org-b'}]:
            with pytest.raises(IntegrityError), db.session.begin_nested():
                db.session.execute(insert(ProposedAssignment.__table__).values(**{**values,**changes}))
        saved=published(draft)
        for changes in [{}, {'published_by_user_id':'outsider','volunteer_id':'p2'}, {'volunteer_id':'pb'}, {'role_id':'ra2','volunteer_id':'p2'}]:
            with pytest.raises(IntegrityError),db.session.begin_nested():
                db.session.execute(insert(PublishedAssignment.__table__).values(organization_id='org-a',source_draft_id=draft.id,
                    event_id='ea',role_id=changes.get('role_id','ra'),volunteer_id=changes.get('volunteer_id','p1'),published_by_user_id=changes.get('published_by_user_id','alice')))
        assert db.session.get(PublishedAssignment,saved.id)
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]


def test_group_database_scope_and_single_membership(auth_app):
    with auth_app.app_context():
        one,_=save_group('org-a','alice',{'name':'One','member_ids':['p1','p2']},key=str(uuid4()))
        two=SchedulingGroup(organization_id='org-a',name='Two');db.session.add(two);db.session.commit()
        for org,gid,volunteer in [('org-a',two.id,'p1'),('org-a',one.id,'pb'),('org-b',one.id,'pb')]:
            with pytest.raises(IntegrityError),db.session.begin_nested():
                db.session.execute(insert(SchedulingGroupMember.__table__).values(organization_id=org,group_id=gid,volunteer_id=volunteer))


def test_proposal_capacity_duplicate_validation_and_atomic_rollback(auth_app):
    with auth_app.app_context():
        draft=create_draft('org-a',['ea'],'alice')
        assert not draft_is_stale(draft)
        save_proposal('org-a',draft.id,1,[assignment()],'alice')
        original=db.session.scalar(db.select(ProposedAssignment)).id
        for rows,expected in [([assignment(),assignment('p2'),assignment('p3')],'capacity'),([assignment(),assignment()],'duplicate_position'),([assignment(role='ra2')],'invalid_reference')]:
            with pytest.raises(APIError) as failure:save_proposal('org-a',draft.id,2,rows,'alice')
            assert failure.value.status==422 and expected in codes(failure.value.fields['assignments'])
            assert db.session.get(ScheduleDraft,draft.id).revision==2
            assert db.session.scalar(db.select(ProposedAssignment)).id==original
        assert db.session.scalar(db.select(db.func.count()).select_from(PublishedAssignment))==0
        save_proposal('org-a',draft.id,2,[],'alice')
        with pytest.raises(APIError) as failure:save_proposal('org-a',draft.id,2,[],'alice')
        assert failure.value.code=='stale_revision'
        assert db.session.scalar(db.select(db.func.count()).select_from(ProposedAssignment))==0


def test_validation_combines_availability_qualifications_and_groups(auth_app):
    with auth_app.app_context():
        group_row,_=save_group('org-a','alice',{'name':'Together','member_ids':['p1','p2']},key=str(uuid4()))
        draft=create_draft('org-a',['ea'],'alice')
        assert codes(validate_assignments('org-a',[assignment()],['ea']))=={'group_separation'}
        ack=decision(draft,group_row.id)
        assert validate_assignments('org-a',[assignment()],['ea'],overrides=[ack])==[]
        q=Qualification(id='q',organization_id='org-a',name='Training',normalized_name='training');db.session.add(q);db.session.flush()
        db.session.add(RoleQualification(organization_id='org-a',role_id='ra',qualification_id=q.id));db.session.commit()
        assert 'qualification' in codes(validate_assignments('org-a',[assignment()],['ea'],overrides=[ack]))
        db.session.add(VolunteerQualification(organization_id='org-a',volunteer_id='p1',qualification_id=q.id))
        db.session.add(AvailabilityDay(organization_id='org-a',volunteer_id='p1',date=date(2026,7,15)));db.session.commit()
        assert codes(validate_assignments('org-a',[assignment()],['ea'],overrides=[ack]))=={'availability'}
        assert draft_is_stale(draft)
        with pytest.raises(APIError) as failure:save_proposal('org-a',draft.id,1,[],'alice')
        assert failure.value.code=='stale_inputs'


def test_group_decisions_revoke_permanently_on_membership_change(auth_client,auth_app):
    login(auth_client);row=group(auth_client).json['group']
    with auth_app.app_context():
        draft=create_draft('org-a',['ea'],'alice');ack=decision(draft,row['id'],'published');ack_id=ack.id
        draft_ack_id=decision(draft,row['id']).id
        published(draft)
    assert request(auth_client,'patch',f"groups/{row['id']}",{'revision':1,'name':'Renamed'}).status_code==200
    with auth_app.app_context():
        assert override_applies(db.session.get(GroupSeparationOverride,ack_id),db.session.get(SchedulingGroup,row['id']),['p1','p2'],['p1'])
    for revision,ids in [(2,['p1','p3']),(3,['p1','p2'])]:
        assert request(auth_client,'patch',f"groups/{row['id']}",{'revision':revision,'member_ids':ids}).status_code==200
    with auth_app.app_context():
        assert db.session.get(GroupSeparationOverride,ack_id).revoked_at is not None
        assert db.session.get(GroupSeparationOverride,draft_ack_id).revoked_at is not None
        assert foundation_status('org-a')['published_needs_review']
        assert db.session.scalar(db.select(db.func.count()).select_from(PublishedAssignment))==1


def test_subset_context_preserves_outside_assignments_and_overrides(auth_app):
    with auth_app.app_context():
        row,_=save_group('org-a','alice',{'name':'Together','member_ids':['p1','p2']},key=str(uuid4()))
        old=create_draft('org-a',['ea'],'alice');assignment_row=published(old);ack=decision(old,row.id,'published')
        draft=create_draft('org-a',['ea2'],'alice')
        retained,decisions=publication_context('org-a',['ea2'])
        assert [item.id for item in retained]==[assignment_row.id] and [item.id for item in decisions]==[ack.id]
        assert validate_assignments('org-a',[assignment('p1','ea2','ra2'),assignment('p2','ea2','ra2')],['ea2'])==[]
        save_proposal('org-a',draft.id,1,[assignment('p1','ea2','ra2'),assignment('p2','ea2','ra2')],'alice')
        db.session.get(Event,'ea2').start_time=time(11);db.session.commit()
        assert 'overlap' in codes(validate_assignments('org-a',[assignment('p1','ea2','ra2')],['ea2']))
        assert db.session.get(PublishedAssignment,assignment_row.id) and db.session.get(GroupSeparationOverride,ack.id).revoked_at is None


def test_stale_snapshot_detects_each_scheduling_input_and_other_org_isolated(auth_app):
    with auth_app.app_context():
        draft=create_draft('org-a',['ea'],'alice')
        db.session.get(VolunteerProfile,'pb').status='inactive';db.session.commit()
        assert not draft_is_stale(draft)
        for model,identity,field,value in [(VolunteerProfile,'p1','status','inactive'),(Event,'ea','priority','high'),
            (EventRole,'ra','required_count',3)]:
            draft=create_draft('org-a',['ea'],'alice')
            setattr(db.session.get(model,identity),field,value);db.session.commit()
            assert draft_is_stale(draft)
        draft=create_draft('org-a',['ea'],'alice')
        interval=db.session.scalar(db.select(AvailabilityInterval));interval.end_time=time(17);db.session.commit()
        assert draft_is_stale(draft)
        draft=create_draft('org-a',['ea'],'alice')
        db.session.add(Qualification(organization_id='org-a',name='New',normalized_name='new'));db.session.commit()
        assert draft_is_stale(draft)
        # A long-lived integration caller may already hold cached input objects.
        draft=create_draft('org-a',['ea'],'alice')
        cached_role=db.session.get(EventRole,'ra')
        assert cached_role.required_count==3
        def external_edit():
            from volunteer_scheduler.services.events import edit_event
            with auth_app.app_context():
                event=db.session.get(Event,'ea')
                edit_event('org-a','ea',{'revision':event.revision,'roles':[{'id':'ra','name':'ra','required_count':4}]})
        with ThreadPoolExecutor(max_workers=1) as pool:pool.submit(external_edit).result()
        assert draft_is_stale(draft)
        assert cached_role.required_count==4
        with pytest.raises(APIError):create_draft('org-a',['eb'],'alice')
        with pytest.raises(APIError):create_draft('org-a',['ea'],'bob')


def test_published_lifecycle_and_capacity_changes_rejected_atomically(auth_client,auth_app):
    login(auth_client)
    with auth_app.app_context():
        draft=create_draft('org-a',['ea'],'alice');published(draft);published(draft,'p2')
    revision=auth_client.get(path('events/ea')).json['event']['revision']
    for suffix,body in [('volunteers/p1',{'revision':1,'status':'inactive'}),('events/ea',{'revision':revision,'status':'cancelled','confirm_cancel':True}),
        ('events/ea',{'revision':revision,'name':'Rollback','roles':[{'id':'ra','name':'ra','required_count':1}]})]:
        response=request(auth_client,'patch',suffix,body)
        assert response.status_code==409 and response.json['error']=='published_assignment_conflict'
    assert auth_client.get(path('events/ea')).json['event']['revision']==revision
    assert auth_client.get(path('volunteers/p1')).json['volunteer']['status']=='active'
    # Other eligibility inputs remain editable but flag the preserved schedule for review.
    assert request(auth_client,'patch','volunteers/p1/availability',{'revision':1,'weekly':[]}).status_code==200
    status=auth_client.get(path('scheduling')).json
    assert status['published_assignment_count']==2 and status['published_needs_review']
    assert status['generation_available'] is False and status['publication_available'] is False


def test_concurrent_group_membership_and_revision_writers(auth_app):
    barrier=Barrier(2)
    def create(index):
        with auth_app.app_context():
            barrier.wait()
            try: return save_group('org-a','alice',{'name':str(index),'member_ids':['p1','p2' if index==0 else 'p3']},key=str(uuid4()))[0].id
            except APIError as failure: return failure.status
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(create,range(2)))
    assert sum(isinstance(item,str) for item in results)==1 and 422 in results
    identity=next(item for item in results if isinstance(item,str));barrier=Barrier(2)
    def edit(index):
        with auth_app.app_context():
            barrier.wait()
            try:save_group('org-a','alice',{'revision':1,'description':str(index)},identity=identity);return 200
            except APIError as failure:return failure.status
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(edit,range(2)))==[200,409]


def test_concurrent_proposals_revision_and_input_change(auth_app):
    with auth_app.app_context():draft_id=create_draft('org-a',['ea'],'alice').id
    barrier=Barrier(2)
    def save(index):
        with auth_app.app_context():
            barrier.wait()
            try:save_proposal('org-a',draft_id,1,[assignment('p1' if index==0 else 'p2')],'alice');return 200
            except APIError as failure:return failure.status
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(save,range(2)))==[200,409]
    # Whichever writer acquires the organization lock first, an input edit is never lost.
    from volunteer_scheduler.services.readiness import update_availability
    barrier=Barrier(2)
    def mutate(index):
        with auth_app.app_context():
            barrier.wait()
            if index==0: update_availability('org-a','p1',{'revision':1,'weekly':[]});return 'input'
            try:save_proposal('org-a',draft_id,2,[assignment()],'alice');return 'saved'
            except APIError as failure:return failure.code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(mutate,range(2)))
    assert results[0]=='input' and results[1] in ('saved','stale_inputs')
    with auth_app.app_context():
        assert draft_is_stale(db.session.get(ScheduleDraft,draft_id))
        assert db.session.scalar(db.select(db.func.count()).select_from(PublishedAssignment))==0


def test_migration_populated_readiness_and_guarded_downgrade(tmp_path):
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f'sqlite:///{tmp_path / "upgrade.sqlite3"}'})
    runner=app.test_cli_runner();assert runner.invoke(args=['db','upgrade','0006_readiness']).exit_code==0
    with app.app_context():
        statements=["INSERT INTO organizations(id,name,timezone) VALUES('o','Keep','UTC')",
            "INSERT INTO volunteer_profiles(id,organization_id,name) VALUES('v','o','Person')",
            "INSERT INTO qualifications(id,organization_id,name,normalized_name) VALUES('q','o','Training','training')",
            "INSERT INTO volunteer_qualifications(id,organization_id,volunteer_id,qualification_id) VALUES('vq','o','v','q')",
            "INSERT INTO availability_days(id,organization_id,volunteer_id,weekday) VALUES('d','o','v',3)"]
        for statement in statements:db.session.execute(text(statement))
        db.session.commit()
    result=runner.invoke(args=['db','upgrade']);assert result.exit_code==0,result.output
    with app.app_context():
        assert db.session.get(VolunteerQualification,'vq').qualification_id=='q'
        assert db.session.get(AvailabilityDay,'d').weekday==3
        db.session.add(SchedulingGroup(id='g',organization_id='o',name='Keep group'));db.session.commit()
    result=runner.invoke(args=['db','downgrade','0006_readiness']);assert result.exit_code!=0
    with app.app_context():
        assert db.session.get(SchedulingGroup,'g').name=='Keep group'
        assert db.session.execute(text('SELECT version_num FROM alembic_version')).scalar_one()=='0007_scheduling'
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]
        db.session.remove();db.engine.dispose()
