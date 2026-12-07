"""Numerically controlled reports on migrated databases; no live messaging."""
from datetime import date, datetime, time, timezone
from uuid import uuid4

import pytest
from sqlalchemy import text

from test_auth import auth_app, password_hash, login, csrf, PASSWORD
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (Event, EventRole, VolunteerProfile, SchedulingGroup, SchedulingGroupMember,
    ScheduleDraft, ScheduleDraftEvent, ProposedAssignment, PublishedAssignment, VolunteerRequest,
    AvailabilityDay, AvailabilityInterval, Qualification, VolunteerQualification, RoleQualification,
    Notification, NotificationDelivery, NotificationAttempt, NotificationContext, GroupSeparationOverride)
from volunteer_scheduler.services import reporting


def stamp(day, hour=15):
    return datetime(2026,12,day,hour,tzinfo=timezone.utc)


@pytest.fixture
def reports_app(auth_app,monkeypatch):
    monkeypatch.setattr(reporting,'utc_now',lambda:stamp(7))
    auth_app.config['REPORT_RATE_LIMIT']='1000 per minute'
    with auth_app.app_context():
        db.session.get(VolunteerProfile,'p1').name='=Formula Volunteer'
        db.session.get(VolunteerProfile,'p2').status='inactive'
        for identity in ['p3','p4']:db.session.add(VolunteerProfile(id=identity,organization_id='org-a',name=identity))
        for identity,day,status in [('ea',1,'open'),('partial',2,'open'),('empty',3,'open'),('zero',4,'open'),('cancelled',5,'cancelled'),('future',10,'open'),('outside',-1,'open')]:
            e=db.session.get(Event,identity)
            if e is None:e=Event(id=identity,organization_id='org-a',name=identity,start_time=time(9),end_time=time(12))
            e.date=date(2026,11,1) if day==-1 else date(2026,12,day)
            e.name='Full Event' if identity=='ea' else identity
            e.status,e.location=status,'Hall'
            db.session.add(e)
        db.session.flush()
        for identity,event,count in [('r1','ea',2),('r2','partial',2),('r2b','partial',1),('r3','empty',2),('r5','cancelled',10),('rf','future',1),('ro','outside',2)]:
            db.session.add(EventRole(id=identity,event_id=event,organization_id='org-a',name=identity,required_count=count))
        for identity in ['g1','g2']:db.session.add(SchedulingGroup(id=identity,organization_id='org-a',name=identity))
        db.session.add(Qualification(id='q',organization_id='org-a',name='Clinical',normalized_name='clinical'))
        db.session.flush()
        for person,group in [('p1','g1'),('p2','g1'),('p3','g2')]:db.session.add(SchedulingGroupMember(organization_id='org-a',group_id=group,volunteer_id=person))
        db.session.add(RoleQualification(organization_id='org-a',role_id='r3',qualification_id='q'))
        db.session.add(VolunteerQualification(organization_id='org-a',volunteer_id='p1',qualification_id='q'))
        for person in ['p1','p4']:
            for weekday in range(7):
                d=AvailabilityDay(organization_id='org-a',volunteer_id=person,weekday=weekday)
                db.session.add(d);db.session.flush()
                db.session.add(AvailabilityInterval(organization_id='org-a',day_id=d.id,start_time=time(8),end_time=time(18)))
        snapshots={'ea':[['rq1','ea','r1','p1','requested',1],['rq3','ea','r1','p2','requested',1]],
                   'partial':[['rq2','partial','r2b','p1','requested',1]]}
        for event,people,role in [('ea',['p1','p2'],'r1'),('partial',['p1'],'r2'),('cancelled',['p4'],'r5'),('future',['p3'],'rf'),('outside',['p2'],'ro')]:
            draft=ScheduleDraft(id='pub-'+event,organization_id='org-a',created_by_user_id='alice',status='published',
                input_snapshot={'volunteer_requests':snapshots[event]} if event in snapshots else {},input_fingerprint='kept',published_at=stamp(1))
            db.session.add(draft);db.session.flush()
            db.session.add(ScheduleDraftEvent(organization_id='org-a',event_id=event,draft_id=draft.id));db.session.flush()
            for person in people:
                values=dict(organization_id='org-a',event_id=event,role_id=role,volunteer_id=person)
                db.session.add(ProposedAssignment(draft_id=draft.id,**values))
                db.session.add(PublishedAssignment(source_draft_id=draft.id,published_by_user_id='alice',published_at=stamp(1),**values))
        for identity,status in [('old','published'),('new','draft')]:
            db.session.add(ScheduleDraft(id=identity,organization_id='org-a',created_by_user_id='alice',status=status,
                input_snapshot={},input_fingerprint='old',created_at=stamp(6),published_at=stamp(1) if status=='published' else None))
            db.session.flush();db.session.add(ScheduleDraftEvent(organization_id='org-a',event_id='ea',draft_id=identity));db.session.flush()
            db.session.add(ProposedAssignment(organization_id='org-a',event_id='ea',role_id='r1',volunteer_id='p4',draft_id=identity))
        for identity,event,role,person,status in [('rq1','ea','r1','p1','requested'),('rq2','partial','r2b','p1','requested'),('rq3','ea','r1','p2','withdrawn'),('rq4','future','rf','p3','requested')]:
            db.session.add(VolunteerRequest(id=identity,organization_id='org-a',event_id=event,role_id=role,volunteer_id=person,
                requested_by_user_id='alice',creation_key=identity,creation_fingerprint='kept',status=status,created_at=stamp(1)))
        db.session.add(GroupSeparationOverride(organization_id='org-a',draft_id='pub-ea',event_id='ea',group_id='g1',stage='published',group_revision=1,
            member_ids=['p1','p2'],present_volunteer_ids=['p1'],acknowledged_by_user_id='alice',acknowledged_at=stamp(1),reason='Recorded group exception'))
        db.session.add(NotificationContext(id='change',organization_id='org-a',type='schedule_change',title='Change',created_at=stamp(2),entries=[
            {'event_id':'ea','volunteer_id':'p1','previous_assignment':'Before','updated_assignment':'r1'}]))
        for number,status,event,created in [(1,'partially_failed','ea',stamp(1)),(2,'simulated','ea',stamp(2)),(3,'delivered','future',stamp(3)),(4,'draft',None,stamp(4)),(5,'cancelled','ea',stamp(5)),(6,'pending','ea',datetime(2026,11,30,15,tzinfo=timezone.utc))]:
            db.session.add(Notification(id=f'n{number}',organization_id='org-a',created_by_user_id='alice',type='custom_announcement',subject=f'Notice {number}',
                payload={'channels':['email','sms'] if number==1 else ['email']},related_event_ids=[event] if event else [],status=status,
                creation_key=str(uuid4()),creation_fingerprint='kept',created_at=created))
        db.session.flush()
        for identity,parent,person,channel,mode,status,day,attempts in [
            ('d1','n1','p1','email','live','accepted',1,1),('d2','n1','p1','sms','live','failed',1,2),
            ('d3','n2','p2','email','simulation','simulated',2,1),('d4','n3','p3','email','live','delivered',3,1),
            ('d5','n5','p4','email','live','cancelled',5,0),('d6','n6','p1','email','live','pending',6,0)]:
            db.session.add(NotificationDelivery(id=identity,organization_id='org-a',notification_id=parent,volunteer_id=person,volunteer_name=person,
                channel=channel,destination='private@example.invalid',subject='Private subject',message='Private message must not appear in reports',mode=mode,status=status,created_at=stamp(day)))
            db.session.flush()
            for _ in range(attempts):db.session.add(NotificationAttempt(organization_id='org-a',delivery_id=identity,status='accepted' if status=='delivered' else status,created_at=stamp(day)))
        db.session.commit()
    return auth_app


@pytest.fixture
def reporter(reports_app):
    client=reports_app.test_client();assert login(client).status_code==200
    return client


PERIOD='period=custom&date_from=2026-12-01&date_to=2026-12-07'


def get(client,kind='overview',query=PERIOD,org='org-a'):
    response=client.get(f'/api/organizations/{org}/reports/{kind}?{query}')
    assert response.status_code==200,response.json
    return response.json


def test_exact_overview_multislot_and_current_snapshots(reporter):
    report=get(reporter)
    assert report['summary']['snapshot']=={'total_volunteers':4,'active_volunteers':3,'inactive_volunteers':1,'upcoming_events':1}
    p=report['summary']['period']
    assert (p['events'],p['past_events'],p['cancelled_events'])==(5,5,1)
    assert (p['required_positions'],p['filled_positions'],p['unfilled_positions'],p['coverage'])==(7,3,4,42.86)
    assert (p['assignments'],p['unique_volunteers_assigned'],p['scheduled_hours'])==(3,2,9)
    assert p['preferences']=={'matched':2,'evaluable':3,'percentage':66.67}
    assert {r['id'] for r in report['rows']}=={'partial','empty'}


def test_event_staffing_drafts_versions_cancelled_and_zero_denominators(reporter):
    report=get(reporter,'events')
    rows={r['id']:r for r in report['rows']}
    assert rows['ea']['filled']==2 and rows['ea']['coverage']==100 and rows['ea']['newer_draft']
    assert rows['partial']['filled']==1 and rows['partial']['unfilled']==2 and rows['partial']['coverage']==33.33
    assert rows['empty']['coverage']==0 and rows['empty']['unfilled']==2
    assert rows['zero']['coverage'] is None and rows['zero']['unfilled']==0
    assert rows['cancelled']['coverage'] is None and rows['cancelled']['assigned']==0
    detail=get(reporter,'events/ea')['detail']
    assert len(detail['assignments'])==2 and len(detail['positions'])==1
    assert detail['changes'][0]['previous_assignment']=='Before'
    assert detail['overrides'][0]['reason']=='Recorded group exception'


def test_participation_inactive_history_fairness_and_request_snapshots(reporter):
    report=get(reporter,'volunteers')
    people={r['id']:r for r in report['rows']}
    assert people['p1']['assignments']==2 and people['p2']['assignments']==1 and people['p2']['status']=='inactive'
    assert people['p3']['assignments']==people['p4']['assignments']==0
    assert people['p1']['preferences']=={'matched':1,'evaluable':2,'percentage':50}
    assert people['p2']['preferences']['percentage']==100  # preserved request, now withdrawn
    assert report['summary']['average_assignments']==0.75 and report['summary']['median_assignments']==0.5
    assert report['summary']['distribution']==[{'assignments':0,'volunteers':2},{'assignments':1,'volunteers':1},{'assignments':2,'volunteers':1}]
    assert report['summary']['current_rule_eligible_volunteers']==2
    assert report['summary']['priority_credits']['supported'] is False
    assert report['summary']['priority_credits']['enabled'] is None
    assert all(r['priority_credits'] is None for r in report['rows'])
    all_time=get(reporter,'fairness','period=all')
    assert all_time['summary']['average_assignments']==1.25 and all_time['summary']['median_assignments']==1.5
    assert next(r for r in all_time['rows'] if r['id']=='p3')['preferences']['percentage'] is None


def test_notification_counts_retries_simulation_and_independent_time_bases(reporter):
    report=get(reporter,'notifications')
    s=report['summary']
    assert (s['notifications_created'],s['notification_recipients'],s['unique_volunteers'],s['channel_deliveries'],s['delivery_attempts'])==(5,5,4,6,5)
    assert (s['provider_accepted'],s['confirmed_deliveries'],s['failed'],s['simulated'],s['pending'],s['cancelled_notifications'])==(1,1,1,1,1,1)
    assert s['live_recipient_count']==4 and s['live_successful_recipients']==2
    assert s['recipient_acceptance_rate']==50 and s['recipient_confirmation_rate']==25
    assert len(report['rows'])==6 and next(r for r in report['rows'] if r['id']=='n6')['created_in_period'] is False
    future=get(reporter,'notifications',PERIOD+'&event_id=future')
    assert future['summary']['confirmed_deliveries']==1  # notification date, not future event date
    assert future['summary']['notifications_created']==1
    encoded=str(report)
    assert 'private@example.invalid' not in encoded and 'Private message' not in encoded and 'password_hash' not in encoded


@pytest.mark.parametrize('query,required,filled,assignments',[
    ('&event_id=partial',3,1,1),('&role_id=r2b',1,0,0),('&group_id=g1',7,3,3),
    ('&volunteer_status=inactive',7,3,1),('&volunteer_id=p1',7,3,2),('&volunteer_id=p4',7,3,0),
    ('&event_status=cancelled',0,0,0),('&event_q=Full',2,2,2),('&volunteer_q=Formula',7,3,2),
])
def test_filter_metrics_have_consistent_defined_scopes(reporter,query,required,filled,assignments):
    result=get(reporter,query=PERIOD+query)
    assert result['summary']['period']['required_positions']==required
    assert result['summary']['period']['filled_positions']==filled
    assert result['summary']['period']['assignments']==assignments


def test_presets_custom_boundaries_and_empty_periods(reporter):
    assert get(reporter,query='period=7')['summary']['period']['assignments']==3
    assert get(reporter,query='period=30')['summary']['period']['assignments']==3
    assert get(reporter,query='period=90')['summary']['period']['assignments']==4
    exact=get(reporter,'events','period=custom&date_from=2026-12-02&date_to=2026-12-02')
    assert [r['id'] for r in exact['rows']]==['partial']
    assert get(reporter,'overview','period=custom&date_from=2040-01-01&date_to=2040-01-02')['summary']['period']['coverage'] is None
    assert get(reporter,'events/ea','period=custom&date_from=2040-01-01&date_to=2040-01-02')['detail'] is None


def test_organization_local_notification_midnight_boundaries(reporter,reports_app):
    with reports_app.app_context():
        for identity,created in [('before',datetime(2026,12,1,4,59,59,tzinfo=timezone.utc)),('start',datetime(2026,12,1,5,tzinfo=timezone.utc)),('last',datetime(2026,12,2,4,59,59,tzinfo=timezone.utc)),('after',datetime(2026,12,2,5,tzinfo=timezone.utc))]:
            db.session.add(Notification(id=identity,organization_id='org-a',created_by_user_id='alice',type='event_reminder',subject=identity,payload={'channels':['email']},related_event_ids=[],
                creation_key=str(uuid4()),creation_fingerprint='kept',created_at=created))
        db.session.commit()
    report=get(reporter,'notifications','period=custom&date_from=2026-12-01&date_to=2026-12-01&notification_type=event_reminder')
    assert report['summary']['notifications_created']==2
    assert {r['id'] for r in report['rows']}=={'start','last'}


def test_scheduled_hours_use_existing_dst_rules(reporter,reports_app):
    with reports_app.app_context():
        event=db.session.get(Event,'ea')
        event.date,event.start_time,event.end_time=date(2026,11,1),time(0),time(3)
        db.session.commit()
    report=get(reporter,'volunteers','period=all&event_id=ea')
    assert {r['scheduled_hours'] for r in report['rows'] if r['assignments']}=={4}


def test_notification_channel_status_cohort_and_type_filters(reporter):
    sms=get(reporter,'notifications',PERIOD+'&channel=sms')['summary']
    assert (sms['notification_recipients'],sms['delivery_attempts'],sms['failed'],sms['recipient_acceptance_rate'])==(1,2,1,0)
    delivered=get(reporter,'notifications',PERIOD+'&delivery_status=delivered')['summary']
    assert delivered['confirmed_deliveries']==1 and delivered['recipient_confirmation_rate']==100
    cohort=get(reporter,'notifications',PERIOD+'&group_id=g1')['summary']
    assert (cohort['notification_recipients'],cohort['unique_volunteers'],cohort['delivery_attempts'])==(3,2,4)
    absent=get(reporter,'notifications',PERIOD+'&notification_type=replacement_request')['summary']
    assert absent['notifications_created']==0 and absent['recipient_acceptance_rate'] is None


@pytest.mark.parametrize('query',[
    'period=bad','period=custom','period=custom&date_from=2026-02-30&date_to=2026-12-01',
    'period=custom&date_from=2026-12-07&date_to=2026-12-01','period=custom&date_from=20261201&date_to=2026-12-07',
    'period=all&date_from=2026-12-01','limit=0','limit=101','limit=no','offset=-1','offset=1000001',
    'event_status=deleted','volunteer_status=deleted','sort=password_hash','channel=fax','delivery_status=draft',
    'notification_type=unknown','event_id=ea&role_id=ro','organization_id=org-b','event_q='+('x'*201),
    'period=7&period=30','event_id='+('x'*37),'event_id=%00','group_id=%00',
])
def test_invalid_filters_are_rejected(reporter,query):
    response=reporter.get('/api/organizations/org-a/reports/events?'+query)
    assert response.status_code==422,response.json


@pytest.mark.parametrize('query',[
    'event_q=one&event_q=two','volunteer_id=p1&volunteer_id=p2',
    'event_q=%00','volunteer_q=%00','group_q=%00','group_q='+('x'*201),
])
def test_invalid_lookup_filters_are_rejected(reporter,query):
    response=reporter.get('/api/organizations/org-a/reports/options?'+query)
    assert response.status_code==422,response.json


def test_unrepresentable_local_date_boundary_is_rejected(reporter,reports_app):
    from volunteer_scheduler.models import Organization
    with reports_app.app_context():
        db.session.get(Organization,'org-a').timezone='Asia/Tokyo'
        db.session.commit()
    response=reporter.get('/api/organizations/org-a/reports/events?period=custom&date_from=0001-01-01&date_to=0001-01-02')
    assert response.status_code==422,response.json


@pytest.mark.parametrize('path',['overview','events','events/ea','volunteers','volunteers/p1','fairness','notifications'])
def test_csv_and_full_print_exports(reporter,path):
    response=reporter.get(f'/api/organizations/org-a/reports/{path}/export.csv?{PERIOD}')
    assert response.status_code==200,response.json
    assert response.content_type=='text/csv; charset=utf-8'
    assert response.data.startswith(b'\xef\xbb\xbf')
    assert '2026-12-01_to_2026-12-07.csv' in response.headers['Content-Disposition']
    assert response.headers['Cache-Control']=='no-store'
    printed=get(reporter,path+'/print',PERIOD)
    assert printed['page']['has_more'] is False
    assert printed['meta']['date_from']=='2026-12-01'


def test_csv_reflects_filters_ignores_ui_pagination_and_escapes_formulas(reporter,reports_app):
    import csv,io
    from volunteer_scheduler.services.report_exports import cell
    page=get(reporter,'events',PERIOD+'&limit=1')
    assert len(page['rows'])==1 and page['page']['total']==5
    response=reporter.get('/api/organizations/org-a/reports/events/export.csv?'+PERIOD)
    rows=list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
    header=next(i for i,r in enumerate(rows) if r[:2]==['Event','Event ID'])
    assert len(rows[header+1:])==5
    selected=reporter.get('/api/organizations/org-a/reports/events/export.csv?'+PERIOD+'&event_id=partial')
    assert b'partial' in selected.data and b'Full Event' not in selected.data
    volunteer_csv=reporter.get('/api/organizations/org-a/reports/volunteers/export.csv?'+PERIOD)
    assert "'=Formula Volunteer" in volunteer_csv.data.decode('utf-8-sig')
    for malicious in ['=1+1','+SUM(A1)','-cmd','@SUM(A1)','  =1','\t=cmd','\r=cmd','\n=cmd','\ufeff=cmd','\v=cmd','\f=cmd','\u2003=cmd','\ufeff\t=cmd',' \x01=cmd','＝cmd','＋cmd','－cmd','＠cmd']:
        assert str(cell(malicious)).startswith("'")
    assert cell(-3)==-3 and cell('2026-12-01')=='2026-12-01'
    assert reporter.get('/api/organizations/org-a/reports/events/export.csv?limit=1').status_code==422


def test_reports_and_exports_do_not_write_operational_data_or_call_providers(reporter,reports_app,monkeypatch):
    from sqlalchemy import event
    from volunteer_scheduler.services import notification_delivery
    def forbidden(*args,**kwargs):pytest.fail('A report invoked a delivery provider')
    monkeypatch.setattr(notification_delivery,'smtp_send',forbidden)
    monkeypatch.setattr(notification_delivery,'twilio_send',forbidden)
    writes=[]
    def record(connection,cursor,statement,parameters,context,executemany):
        if statement.lstrip().split()[0].upper() in {'INSERT','UPDATE','DELETE','CREATE','ALTER','DROP'}:writes.append(statement)
    with reports_app.app_context():engine=db.engine
    event.listen(engine,'before_cursor_execute',record)
    try:
        for kind in ['overview','events','volunteers','fairness','notifications']:
            get(reporter,kind)
            assert reporter.get(f'/api/organizations/org-a/reports/{kind}/export.csv?{PERIOD}').status_code==200
    finally:event.remove(engine,'before_cursor_execute',record)
    assert writes==[]


def test_query_count_is_bounded_without_per_volunteer_queries(reporter,reports_app):
    from sqlalchemy import event
    statements=[]
    def record(*args):statements.append(args[2])
    with reports_app.app_context():
        for index in range(50):db.session.add(VolunteerProfile(organization_id='org-a',name=f'Extra {index}'))
        db.session.commit();engine=db.engine
    event.listen(engine,'before_cursor_execute',record)
    try:get(reporter,'fairness')
    finally:event.remove(engine,'before_cursor_execute',record)
    assert len(statements)<35


@pytest.mark.parametrize('suffix',['overview','events/ea','volunteers/p1','notifications','events/export.csv','fairness/print','options'])
def test_authorization_for_reports_and_exports(reports_app,suffix):
    client=reports_app.test_client()
    url='/api/organizations/org-a/reports/'+suffix
    assert client.get(url).status_code==401
    assert login(client,'bob@example.org').status_code==200
    assert client.get(url).status_code==403
    assert login(client,'outsider@example.org').status_code==200
    assert client.get(url).status_code==404


def test_foreign_references_and_new_empty_organizations(reporter,reports_app):
    for path in ['events/eb','volunteers/pb','events?event_id=eb','volunteers?volunteer_id=pb','options?event_id=eb']:
        assert reporter.get('/api/organizations/org-a/reports/'+path).status_code==404
    client=reports_app.test_client()
    account={'display_name':'Independent','email':'report-owner@example.invalid','password':PASSWORD,'password_confirmation':PASSWORD}
    assert client.post('/api/auth/register',json=account,headers={'X-CSRFToken':csrf(client)}).status_code==201
    assert client.get('/api/organizations/org-a/reports/overview').status_code==404
    org=client.post('/api/organizations',json={'name':'Empty Reports','timezone':'UTC'},headers={'X-CSRFToken':csrf(client)}).json['organization']['id']
    for kind in ['overview','events','volunteers','fairness','notifications']:
        report=get(client,kind,'period=all',org)
        assert report['rows']==[]
        assert report['meta']['organization']['name']=='Empty Reports'
    assert get(client,'overview','period=all',org)['summary']['period']['coverage'] is None
    assert get(client,'fairness','period=all',org)['summary']['average_assignments'] is None
    assert get(client,'notifications','period=all',org)['summary']['recipient_acceptance_rate'] is None


def test_report_rate_limit_and_large_report_error(reporter,reports_app,monkeypatch):
    reports_app.config['REPORT_RATE_LIMIT']='2 per minute'
    get(reporter);get(reporter,'events')
    assert reporter.get('/api/organizations/org-a/reports/volunteers').status_code==429
    reports_app.config['REPORT_RATE_LIMIT']='1000 per minute'
    monkeypatch.setattr(reporting,'MAX_ROWS',1)
    response=reporter.get('/api/organizations/org-a/reports/overview')
    assert response.status_code==422 and response.json['error']=='report_too_large'
