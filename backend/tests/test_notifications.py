"""Communications on migrated isolated databases. No real provider calls."""
from datetime import date, time, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text, inspect

from test_auth import auth_app, password_hash, login, csrf, PASSWORD
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (User, VolunteerProfile, Event, EventRole, AvailabilityDay, AvailabilityInterval,
    SchedulingGroup, SchedulingGroupMember, Notification, NotificationContext, NotificationDelivery, NotificationAttempt,
    PublishedAssignment, ScheduleDraft)
from volunteer_scheduler.models.common import utc_now
from volunteer_scheduler.services import notifications as service
from volunteer_scheduler.services import notification_delivery as providers
from volunteer_scheduler.services.workflow import generate_draft, adjust, publish


def placement(identity):
    return {'event_id': 'ea', 'role_id': 'ra', 'volunteer_id': identity}


@pytest.fixture
def notifications_app(auth_app):
    auth_app.config.update(NOTIFICATION_MODE='simulation', NOTIFICATION_RATE_LIMIT='1000 per minute')
    with auth_app.app_context():
        db.session.add(VolunteerProfile(id='p3', organization_id='org-a', name='Third Volunteer'))
        db.session.flush()
        for identity in ['p1', 'p2', 'p3']:
            v = db.session.get(VolunteerProfile, identity)
            v.email, v.phone, v.sms_notifications = f'{identity}@example.invalid', '+15550100100', True
            for weekday in range(7):
                day = AvailabilityDay(organization_id='org-a', volunteer_id=identity, weekday=weekday)
                db.session.add(day); db.session.flush()
                db.session.add(AvailabilityInterval(organization_id='org-a', day_id=day.id, start_time=time(8), end_time=time(18)))
        e = db.session.get(Event, 'ea'); e.date, e.status, e.location = date(2099, 7, 15), 'open', 'Community Hall'
        db.session.add(EventRole(id='ra', organization_id='org-a', event_id='ea', name='Serving', required_count=3))
        db.session.add(SchedulingGroup(id='g', organization_id='org-a', name='Together'))
        db.session.flush()
        for identity in ['p1', 'p2']:
            db.session.add(SchedulingGroupMember(organization_id='org-a', group_id='g', volunteer_id=identity))
        db.session.commit()
        draft = generate_draft('org-a', 'alice', {'event_ids': ['ea']}, str(uuid4()))
        draft = adjust('org-a', draft.id, 'alice', {'revision': draft.revision, 'assignments': [placement('p1'), placement('p2')]})
        publish('org-a', draft.id, 'alice', {'revision': draft.revision, 'approve': True})
    return auth_app


@pytest.fixture
def coordinator(notifications_app):
    client = notifications_app.test_client()
    assert login(client).status_code == 200
    return client


def base(org='org-a'):
    return f'/api/organizations/{org}/notifications'


def body(**changes):
    return {'type': 'custom_announcement', 'subject': 'Hello from {organization_name}',
            'message': 'Hello {volunteer_name}, from {coordinator_name}.',
            'channels': ['email'], 'recipients': {'volunteer_ids': ['p1']}, **changes}


def write(client, path='', payload=None, method='POST', key=None, org='org-a'):
    return client.open(base(org) + path, method=method, json=payload,
        headers={'X-CSRFToken': csrf(client), 'Idempotency-Key': key or str(uuid4())})


def create(client, payload=None):
    response = write(client, payload=payload or body())
    assert response.status_code == 201, response.json
    return response.json['notification']


def send(client, row, key=None):
    reviewed = write(client, '/preview', row['payload'])
    assert reviewed.status_code == 200, reviewed.json
    payload = {'revision': row['revision'], 'confirm': True, 'preview_token': reviewed.json['preview_token']}
    response = write(client, f'/{row["id"]}/send', payload, key=key)
    assert response.status_code == 200, response.json
    return response.json['notification'], payload


def drain(client, row):
    for _ in range(10):
        if not row['delivery_counts'].get('pending'):
            return row
        response = write(client, f'/{row["id"]}/process', {})
        assert response.status_code == 200, response.json
        row = response.json['notification']
    pytest.fail('Outbox did not drain')


def test_draft_create_edit_delete_and_idempotency(coordinator):
    key = str(uuid4())
    first = write(coordinator, payload=body(recipients={}), key=key)
    assert first.status_code == 201
    row = first.json['notification']
    assert row['status'] == 'draft' and row['recipients'] == []
    assert write(coordinator, payload=body(recipients={}), key=key).json['notification']['id'] == row['id']
    assert write(coordinator, payload=body(subject='Different'), key=key).status_code == 409
    changed = write(coordinator, f'/{row["id"]}', {**body(), 'revision': 1}, 'PATCH')
    assert changed.status_code == 200 and changed.json['notification']['revision'] == 2
    assert write(coordinator, f'/{row["id"]}', {**body(), 'revision': 1}, 'PATCH').status_code == 409
    assert write(coordinator, f'/{row["id"]}', {'revision': 2, 'confirm': True}, 'DELETE').status_code == 204
    assert coordinator.get(base() + f'/{row["id"]}').status_code == 404


@pytest.mark.parametrize('criteria,expected', [
    ({'volunteer_ids': ['p3']}, {'p3'}), ({'group_ids': ['g']}, {'p1', 'p2'}),
    ({'event_ids': ['ea']}, {'p1', 'p2'}), ({'role_ids': ['ra']}, {'p1', 'p2'}),
    ({'all_active': True}, {'p1', 'p2', 'p3'}),
    ({'volunteer_ids':['p1','p1'], 'group_ids':['g'], 'event_ids':['ea'], 'role_ids':['ra'], 'all_active':True, 'exclude_ids':['p3']}, {'p1','p2'}),
])
def test_recipient_criteria_deduplicate_and_personalize(coordinator, criteria, expected):
    response = write(coordinator, '/preview', body(channels=['email','sms'], recipients=criteria))
    assert response.status_code == 200, response.json
    assert response.json['recipient_count'] == len(expected)
    assert len(response.json['recipients']) == len(expected) * 2
    assert {r['volunteer_id'] for r in response.json['recipients']} == expected
    for r in response.json['recipients']:
        assert f'Hello {r["volunteer_name"]}' in r['message'] and 'alice' in r['message']
        assert r['mode'] == 'simulation' and '{' not in r['message']


def test_contact_and_preference_problems_remain_visible(coordinator, notifications_app):
    with notifications_app.app_context():
        one, two, three = [db.session.get(VolunteerProfile, v) for v in ['p1','p2','p3']]
        one.email, one.phone = None, '123'
        two.status = 'inactive'
        three.email_notifications, three.sms_notifications = False, False
        db.session.commit()
    payload = body(channels=['email','sms'], recipients={'volunteer_ids':['p1','p2','p3']})
    reviewed = write(coordinator, '/preview', payload).json
    assert reviewed['recipient_count'] == 3 and reviewed['blocked_count'] == 6
    problems = ' '.join(r['problem'] for r in reviewed['recipients'])
    for value in ['Missing email', 'international phone', 'Inactive', 'opted out', 'SMS consent']:
        assert value in problems
    row, _ = send(coordinator, create(coordinator, payload))
    assert row['status'] == 'failed' and len(row['recipients']) == 6
    assert all(r['status'] == 'blocked' and r['attempts'] == [] for r in row['recipients'])


def test_simulated_email_sms_history_filters_and_login_persistence(coordinator):
    row, _ = send(coordinator, create(coordinator, body(channels=['email','sms'], event_id='ea', recipients={'group_ids':['g']})))
    row = drain(coordinator, row)
    assert row['status'] == 'simulated' and len(row['recipients']) == 4
    assert all(r['status'] == 'simulated' and len(r['attempts']) == 1 for r in row['recipients'])
    assert all('No email or SMS was sent' in r['detail'] for r in row['recipients'])
    assert write(coordinator, f'/{row["id"]}', {**body(), 'revision':row['revision']}, 'PATCH').status_code == 409
    history = coordinator.get(base() + '?channel=sms&event_id=ea&status=simulated&sort=subject&q=Hello').json
    assert history['page']['total'] == 1 and history['summary']['sent'] == 0 and history['summary']['simulated'] == 1
    assert history['notifications'][0]['recipient_count'] == 2
    assert coordinator.post('/api/auth/logout', headers={'X-CSRFToken':csrf(coordinator)}).status_code == 200
    assert login(coordinator).status_code == 200
    assert coordinator.get(base()+f'/{row["id"]}').json['notification']['status'] == 'simulated'


def test_send_requires_review_and_rechecks_preferences(coordinator, notifications_app):
    row = create(coordinator)
    reviewed = write(coordinator, '/preview', row['payload']).json
    assert write(coordinator, f'/{row["id"]}/send', {'revision':1,'confirm':False,'preview_token':reviewed['preview_token']}).status_code == 422
    assert write(coordinator, f'/{row["id"]}/send', {'revision':1,'confirm':True,'preview_token':'forged'}).status_code == 409
    with notifications_app.app_context():
        db.session.get(VolunteerProfile,'p1').email_notifications = False
        db.session.commit()
    assert write(coordinator, f'/{row["id"]}/send', {'revision':1,'confirm':True,'preview_token':reviewed['preview_token']}).json['error'] == 'preview_changed'
    assert coordinator.get(base()+f'/{row["id"]}').json['notification']['status'] == 'draft'


def test_duplicate_send_and_failed_retry_never_resend_successes(coordinator, monkeypatch):
    calls, failing = [], {'sms':True}
    def adapter(delivery):
        calls.append((delivery.id,delivery.channel))
        return providers.result('failed','Test rejection') if delivery.channel=='sms' and failing['sms'] else providers.result('accepted','Provider accepted; not delivered','test-ref')
    monkeypatch.setattr(service,'deliver',adapter)
    key = str(uuid4())
    row, confirmation = send(coordinator, create(coordinator,body(channels=['email','sms'])),key)
    assert row['status']=='partially_failed'
    assert write(coordinator,f'/{row["id"]}/send',confirmation,key=key).status_code==200
    assert len(calls)==2
    failing['sms']=False
    key, payload = str(uuid4()), {'revision':row['revision'],'confirm':True}
    retried=write(coordinator,f'/{row["id"]}/retry',payload,key=key).json['notification']
    assert retried['status']=='accepted' and len(calls)==3
    assert write(coordinator,f'/{row["id"]}/retry',payload,key=key).status_code==200
    assert len(calls)==3 and sorted(len(r['attempts']) for r in retried['recipients'])==[1,2]


def test_uncertain_and_interrupted_attempts_are_never_retried(coordinator, notifications_app, monkeypatch):
    monkeypatch.setattr(service,'deliver',lambda d:providers.result('uncertain','Provider result uncertain'))
    row,_=send(coordinator,create(coordinator))
    retried=write(coordinator,f'/{row["id"]}/retry',{'revision':row['revision'],'confirm':True}).json['notification']
    assert retried['status']=='uncertain' and len(retried['recipients'][0]['attempts'])==1
    with notifications_app.app_context():
        d=db.session.get(NotificationDelivery,row['recipients'][0]['id'])
        d.status,d.claimed_at='sending',utc_now()-timedelta(minutes=6)
        db.session.add(NotificationAttempt(organization_id='org-a',delivery_id=d.id,status='sending'))
        db.session.commit()
    recovered=write(coordinator,f'/{row["id"]}/process',{}).json['notification']
    assert recovered['status']=='uncertain' and recovered['recipients'][0]['attempts'][-1]['status']=='uncertain'


def test_pending_cancellation_and_cli_consent_rechecks(coordinator, notifications_app):
    row,_=send(coordinator,create(coordinator,body(channels=['email','sms'],recipients={'all_active':True})))
    assert row['delivery_counts']['pending']==3
    cancelled=write(coordinator,f'/{row["id"]}/cancel',{'revision':row['revision'],'confirm':True}).json['notification']
    assert cancelled['delivery_counts']=={'simulated':3,'cancelled':3}
    row,_=send(coordinator,create(coordinator,body(channels=['email','sms'],recipients={'all_active':True})))
    with notifications_app.app_context():
        for v in db.session.scalars(db.select(VolunteerProfile).where(VolunteerProfile.organization_id=='org-a')):
            v.email_notifications,v.sms_notifications=False,False
        db.session.commit()
    result=notifications_app.test_cli_runner().invoke(args=['notifications','deliver-pending'])
    assert result.exit_code==0,result.output
    row=coordinator.get(base()+f'/{row["id"]}').json['notification']
    assert row['status']=='partially_failed' and row['delivery_counts']['blocked']==3


def test_template_crud_defaults_and_personalized_rendering(coordinator):
    payload={'name':'Personal','type':'custom_announcement','subject':'For {volunteer_name}','message':'From {organization_name}: hello {volunteer_name}'}
    result=write(coordinator,'/templates',payload)
    assert result.status_code==201,result.json
    template=result.json['template']
    updated=write(coordinator,f'/templates/{template["id"]}',{**payload,'revision':1,'name':'Updated'},'PATCH')
    assert updated.json['template']['revision']==2
    assert write(coordinator,f'/templates/{template["id"]}',{**payload,'revision':1},'PATCH').status_code==409
    assert write(coordinator,'/templates',{**payload,'name':'Copy'}).json['template']['id']!=template['id']
    settings=coordinator.get(base()+'/options').json['settings']
    result=write(coordinator,'/settings',{**settings,'default_channel':'both','offer_changes':False,'default_templates':{'custom_announcement':template['id']}},'PATCH')
    assert result.status_code==200,result.json
    saved=coordinator.get(base()+'/options').json['settings']
    assert saved['default_channel']=='both' and saved['offer_changes'] is False
    assert saved['default_templates']['custom_announcement']==template['id']
    assert write(coordinator,'/settings',settings,'PATCH').status_code==409
    rendered=write(coordinator,'/preview',body(subject=payload['subject'],message=payload['message'])).json
    assert rendered['recipients'][0]['subject']=='For p1'
    assert write(coordinator,f'/templates/{template["id"]}',{'revision':2,'confirm':True},'DELETE').status_code==204
    assert coordinator.get(base()+'/options').json['settings']['default_templates']=={}


@pytest.mark.parametrize('changes',[
    {'subject':''},{'subject':'a\r\nBcc: injected@example.invalid'},{'subject':'x'*201},{'message':''},
    {'message':'{unknown}'},{'message':'{{volunteer_name}}'},{'message':'{volunteer_name'},
    {'message':'{volunteer_name.__class__}'},{'channels':[]},{'channels':['fax']},
    {'channels':['email','email']},{'channels':[{}]},{'type':'unsupported'},{'type':[]},
    {'recipients':{'all_active':'true'}},{'recipients':{'volunteer_ids':['missing']}},
    {'recipients':{'role':'admin'}},{'event_id':'eb','role_id':'ra'},{'created_by_user_id':'bob'},
])
def test_invalid_fields_are_rejected_on_backend(coordinator,changes):
    response=write(coordinator,'/preview',body(**changes))
    assert response.status_code in [404,422],response.json


def test_missing_context_addresses_and_header_injection(coordinator,notifications_app):
    assert write(coordinator,'/preview',body(message='{event_name}')).status_code==422
    assert write(coordinator,'/preview',body(message='{previous_assignment}',event_id='ea')).status_code==422
    assert write(coordinator,'/preview',body(message='x'*1601,channels=['sms'])).status_code==422
    with notifications_app.app_context():
        db.session.get(VolunteerProfile,'p1').email='invalid<@email'
        db.session.commit()
    assert 'Invalid email' in write(coordinator,'/preview',body()).json['recipients'][0]['problem']
    with notifications_app.app_context():
        db.session.get(VolunteerProfile,'p1').name='Name\nBcc: injection'
        db.session.commit()
    assert write(coordinator,'/preview',body(subject='{volunteer_name}')).status_code==422


def test_publication_changes_cancellation_replacements_and_reminders(coordinator,notifications_app):
    options=coordinator.get(base()+'/options').json
    confirmation=next(c for c in options['contexts'] if c['type']=='assignment_confirmation')
    templates={t['type']:t for t in options['templates']}
    template=templates['assignment_confirmation']
    reviewed=write(coordinator,'/preview',body(type='assignment_confirmation',context_id=confirmation['id'],recipients={'context':True},subject=template['subject'],message=template['message']))
    assert reviewed.status_code==200 and reviewed.json['recipient_count']==2,reviewed.json
    assert 'Serving' in reviewed.json['recipients'][0]['message'] and 'Community Hall' in reviewed.json['recipients'][0]['message']
    replacement=write(coordinator,'/preview',body(type='replacement_request',event_id='ea',role_id='ra',recipients={'eligible_unassigned':True}))
    assert replacement.status_code==200 and [r['volunteer_id'] for r in replacement.json['recipients']]==['p3'],replacement.json
    reminder=write(coordinator,'/preview',body(type='event_reminder',event_id='ea',recipients={'event_ids':['ea']}))
    assert reminder.status_code==200 and reminder.json['recipient_count']==2
    with notifications_app.app_context():
        draft=generate_draft('org-a','alice',{'event_ids':['ea']},str(uuid4()))
        draft=adjust('org-a',draft.id,'alice',{'revision':draft.revision,'assignments':[placement('p1'),placement('p3')],'acknowledge_groups':True,'reason':'Separate travel approved'})
        revision, published_id=draft.revision,draft.id
        publish('org-a',draft.id,'alice',{'revision':revision,'approve':True})
        publish('org-a',draft.id,'alice',{'revision':revision,'approve':True})
        changed=db.session.scalar(db.select(NotificationContext).where(NotificationContext.type=='schedule_change'))
        assert {e['volunteer_id'] for e in changed.entries}=={'p2','p3'}
        changed_id=changed.id
        assert len([c for c in db.session.scalars(db.select(NotificationContext)) if c.type=='schedule_change'])==1
        assert db.session.scalar(db.select(Notification)) is None
    template=templates['schedule_change']
    changed=write(coordinator,'/preview',body(type='schedule_change',context_id=changed_id,recipients={'context':True},subject=template['subject'],message=template['message']))
    assert changed.status_code==200 and {r['volunteer_id'] for r in changed.json['recipients']}=={'p2','p3'},changed.json
    assert 'No current assignment' in next(r['message'] for r in changed.json['recipients'] if r['volunteer_id']=='p2')
    current=coordinator.get('/api/organizations/org-a/events/ea').json['event']
    cancelled=coordinator.patch('/api/organizations/org-a/events/ea',json={'revision':current['revision'],'status':'cancelled','confirm_cancel':True},headers={'X-CSRFToken':csrf(coordinator)})
    assert cancelled.status_code==200,cancelled.json
    context_id=cancelled.json['event']['notification_contexts'][0]['id']
    template=templates['event_cancellation']
    cancellation=write(coordinator,'/preview',body(type='event_cancellation',context_id=context_id,recipients={'context':True},subject=template['subject'],message=template['message']))
    assert cancellation.status_code==200 and {r['volunteer_id'] for r in cancellation.json['recipients']}=={'p1','p3'},cancellation.json
    with notifications_app.app_context():
        assert not db.session.scalars(db.select(PublishedAssignment).where(PublishedAssignment.event_id=='ea')).all()
        assert db.session.get(ScheduleDraft,published_id) is not None
    assert write(coordinator,'/preview',body(type='event_reminder',event_id='ea',recipients={'volunteer_ids':['p1']})).status_code==422
    assert write(coordinator,'/preview',body(type='assignment_confirmation',context_id=confirmation['id'],recipients={'context':True})).status_code==409


@pytest.mark.parametrize('suffix',['','/options','/missing'])
def test_unauthenticated_volunteer_and_cross_org_access(notifications_app,suffix):
    client=notifications_app.test_client()
    assert client.get(base()+suffix).status_code==401
    assert login(client,'bob@example.org').status_code==200
    assert client.get(base()+suffix).status_code==403
    assert login(client,'outsider@example.org').status_code==200
    assert client.get(base()+suffix).status_code==404


def test_new_registrations_and_organizations_cannot_access_private_communications(coordinator,notifications_app):
    notification=create(coordinator)
    template=write(coordinator,'/templates',{'name':'Private','type':'custom_announcement','subject':'Private','message':'Private'}).json['template']
    client=notifications_app.test_client()
    account={'display_name':'Independent','email':'independent@example.invalid','password':PASSWORD,'password_confirmation':PASSWORD}
    assert client.post('/api/auth/register',json=account,headers={'X-CSRFToken':csrf(client)}).status_code==201
    for suffix in ['','/options',f'/{notification["id"]}']:
        assert client.get(base()+suffix).status_code==404
    org=client.post('/api/organizations',json={'name':'Independent','timezone':'UTC'},headers={'X-CSRFToken':csrf(client)}).json['organization']['id']
    assert client.get(base(org)).json['notifications']==[]
    assert client.get(base(org)+'/options').json['contexts']==[]
    assert write(client,'/preview',body(),org=org).status_code==404
    assert write(client,f'/templates/{template["id"]}',{'revision':1,'confirm':True},'DELETE',org=org).status_code==404
    assert write(client,'/settings',{'revision':0,'default_templates':{'custom_announcement':template['id']}},'PATCH',org=org).status_code==404
    assert write(coordinator,'/preview',body(recipients={'volunteer_ids':['pb']})).status_code==404
    assert write(coordinator,'/preview',body(event_id='eb')).status_code==404


def test_csrf_origin_body_size_and_delivery_limits(coordinator,notifications_app):
    assert coordinator.post(base()+'/preview',json=body()).status_code==403
    assert coordinator.post(base()+'/preview',json=body(),headers={'X-CSRFToken':csrf(coordinator),'Origin':'https://evil.invalid'}).status_code==403
    assert write(coordinator,'/preview',body(message='x'*70000)).status_code==413
    notifications_app.config['NOTIFICATION_RATE_LIMIT']='1 per minute'
    row,_=send(coordinator,create(coordinator))
    assert write(coordinator,f'/{row["id"]}/process',{}).status_code==429


def test_populated_0009_migration_preserves_links_and_defaults(tmp_path):
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f'sqlite:///{tmp_path / "migration.sqlite3"}'})
    runner=app.test_cli_runner()
    assert runner.invoke(args=['db','upgrade','0009_portal']).exit_code==0
    with app.app_context():
        for sql in ["INSERT INTO organizations(id,name,timezone) VALUES('o','Keep','UTC')","INSERT INTO users(id,email,display_name) VALUES('u','u@example.invalid','Keep')",
            "INSERT INTO organization_memberships(id,organization_id,user_id,role) VALUES('m','o','u','coordinator')","INSERT INTO volunteer_profiles(id,organization_id,name) VALUES('v','o','Keep')",
            "INSERT INTO profile_access(id,organization_id,user_id,volunteer_profile_id) VALUES('p','o','u','v')"]:
            db.session.execute(text(sql))
        db.session.commit()
    result=runner.invoke(args=['db','upgrade'])
    assert result.exit_code==0,result.output
    with app.app_context():
        v=db.session.get(VolunteerProfile,'v')
        assert v.name=='Keep' and v.email_notifications is True and v.sms_notifications is False
        assert db.session.execute(text('SELECT volunteer_profile_id FROM profile_access')).scalar_one()=='v'
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]
    assert runner.invoke(args=['db','check']).exit_code==0
    result=runner.invoke(args=['db','downgrade','0009_portal'])
    assert result.exit_code!=0 and 'Refusing to downgrade' in str(result.exception.__context__)
    with app.app_context():
        assert 'notification_deliveries' in inspect(db.engine).get_table_names()
        db.session.remove();db.engine.dispose()


def test_queued_messages_are_blocked_when_personalized_data_changes(coordinator,notifications_app):
    row=create(coordinator,body(channels=['email','sms'],recipients={'all_active':True}))
    reviewed=write(coordinator,'/preview',row['payload']).json
    with notifications_app.app_context():
        service.authorize('org-a','alice',row['id'],{'revision':row['revision'],'confirm':True,'preview_token':reviewed['preview_token']},str(uuid4()))
        db.session.get(VolunteerProfile,'p1').name='Changed name'
        db.session.commit()
    row=drain(coordinator,coordinator.get(base()+f'/{row["id"]}').json['notification'])
    blocked=[r for r in row['recipients'] if r['volunteer_id']=='p1']
    assert all(r['status']=='blocked' and r['attempts']==[] and r['completed_at'] for r in blocked)
    assert all('details changed after confirmation' in r['detail'] for r in blocked)


def test_sms_receipts_only_confirm_sms_and_optout_disables_consent(coordinator,notifications_app,monkeypatch):
    monkeypatch.setattr(service,'deliver',lambda d:providers.result('accepted','Accepted only','SM'+'1'*32))
    row,_=send(coordinator,create(coordinator,body(channels=['email','sms'])))
    with notifications_app.app_context():
        for d in db.session.scalars(db.select(NotificationDelivery)):
            d.mode='live'
        db.session.commit()
    from volunteer_scheduler.api import notifications as routes
    def old_receipt(identity):
        delivery=db.session.scalar(db.select(NotificationDelivery).where(NotificationDelivery.channel=='sms'))
        delivery.provider_id='SM'+'2'*32
        db.session.commit()
        return providers.result('delivered','Stale receipt for a previous attempt',identity)
    monkeypatch.setattr(routes,'sms_status',old_receipt)
    stale=write(coordinator,f'/{row["id"]}/refresh-status',{}).json['notification']
    assert next(r['status'] for r in stale['recipients'] if r['channel']=='sms')=='accepted'
    monkeypatch.setattr(routes,'sms_status',lambda identity:providers.result('delivered','Confirmed by provider',identity))
    updated=write(coordinator,f'/{row["id"]}/refresh-status',{}).json['notification']
    assert {r['channel']:r['status'] for r in updated['recipients']}=={'email':'accepted','sms':'delivered'}
    monkeypatch.setattr(service,'deliver',lambda d:providers.result('blocked','SMS recipient opted out; SMS consent has been disabled.'))
    row,_=send(coordinator,create(coordinator,body(channels=['sms'])))
    assert row['recipients'][0]['status']=='blocked'
    with notifications_app.app_context():
        assert db.session.get(VolunteerProfile,'p1').sms_notifications is False


def test_simultaneous_sends_create_one_delivery_and_attempt(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock
    app=create_app({'TESTING':True,'NOTIFICATION_MODE':'simulation','SQLALCHEMY_DATABASE_URI':f'sqlite:///{tmp_path / "concurrent.sqlite3"}'})
    assert app.test_cli_runner().invoke(args=['db','upgrade']).exit_code==0
    owner=app.test_client()
    account={'display_name':'Owner','email':'owner@example.invalid','password':PASSWORD,'password_confirmation':PASSWORD}
    assert owner.post('/api/auth/register',json=account,headers={'X-CSRFToken':csrf(owner)}).status_code==201
    org=owner.post('/api/organizations',json={'name':'Own','timezone':'UTC'},headers={'X-CSRFToken':csrf(owner)}).json['organization']['id']
    with app.app_context():
        db.session.add(VolunteerProfile(id='p1',organization_id=org,name='One',email='one@example.invalid'))
        db.session.commit()
        actor=db.session.scalar(db.select(User.id))
        row=service.save_draft(org,actor,body(),str(uuid4()))
        identity,revision=row.id,row.revision
        token=service.preview(org,actor,row.payload)['preview_token']
    clients=[app.test_client(),app.test_client()]
    for client in clients:
        assert login(client,'owner@example.invalid').status_code==200
    tokens=[csrf(c) for c in clients]
    barrier,count_lock,calls=Barrier(2),Lock(),[]
    def adapter(delivery):
        with count_lock:
            calls.append(delivery.id)
        return providers.result('simulated','No real message sent')
    monkeypatch.setattr(service,'deliver',adapter)
    key=str(uuid4())
    def attempt(index):
        barrier.wait(timeout=10)
        return clients[index].post(base(org)+f'/{identity}/send',json={'revision':revision,'confirm':True,'preview_token':token},headers={'X-CSRFToken':tokens[index],'Idempotency-Key':key}).status_code
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert list(pool.map(attempt,[0,1]))==[200,200]
        with app.app_context():
            assert len(db.session.scalars(db.select(NotificationDelivery)).all())==1
            assert len(db.session.scalars(db.select(NotificationAttempt)).all())==1
        assert len(calls)==1
    finally:
        with app.app_context():
            db.session.remove();db.engine.dispose()
