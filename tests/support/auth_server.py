"""Isolated Playwright backend. Never opens a developer database."""
import os
from pathlib import Path
import secrets
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import Organization, OrganizationMembership, User

with tempfile.TemporaryDirectory(prefix='volunteer-browser-tests-') as temporary:
    password = os.environ['VD_E2E_PASSWORD']
    app = create_app({'SQLALCHEMY_DATABASE_URI': f'sqlite:///{temporary}/browser.sqlite3',
                      'LOGIN_RATE_LIMIT': '100 per minute', 'REGISTRATION_RATE_LIMIT': '100 per minute',
                      'NOTIFICATION_MODE': 'simulation', 'NOTIFICATION_RATE_LIMIT': '1000 per minute',
                      'REPORT_RATE_LIMIT': '1000 per minute',
                      'SECRET_KEY': secrets.token_urlsafe(48)})
    result = app.test_cli_runner().invoke(args=['db', 'upgrade'])
    if result.exit_code:
        raise RuntimeError(result.output)
    with app.app_context():
        user = User(id='browser-user', email='browser@example.invalid', display_name='Browser Tester')
        user.set_password(password)
        db.session.add(user)
        db.session.add(Organization(id='browser-org', name='Database Test Organization', timezone='UTC'))
        db.session.flush()
        db.session.add(OrganizationMembership(user_id=user.id, organization_id='browser-org', role='coordinator'))
        db.session.add(Organization(id='race-org', name='Concurrent Organization', timezone='UTC'))
        for user_id in ['race-a', 'race-b', 'browser-volunteer', 'management', 'roster', 'roster-peer', 'events-user', 'events-peer', 'readiness', 'readiness-peer', 'groups', 'groups-peer', 'workflow', 'portal-coordinator', 'portal-volunteer', 'ui-restoration']:
            extra = User(id=user_id, email=f'{user_id}@example.invalid', display_name=user_id)
            extra.set_password(password)
            db.session.add(extra)
        db.session.flush()
        for user_id in ['race-a', 'race-b']:
            db.session.add(OrganizationMembership(user_id=user_id, organization_id='race-org', role='coordinator'))
        db.session.add(Organization(id='groups-org', name='Group Organization', timezone='America/New_York'))
        db.session.add(Organization(id='readiness-org', name='Readiness Organization', timezone='America/New_York'))
        db.session.add(Organization(id='events-org', name='Event Organization', timezone='America/New_York'))
        db.session.add(Organization(id='roster-org', name='Roster Organization', timezone='UTC'))
        db.session.flush()
        for user_id in ['groups', 'groups-peer']:
            db.session.add(OrganizationMembership(user_id=user_id, organization_id='groups-org', role='coordinator'))
        for user_id in ['readiness', 'readiness-peer']:
            db.session.add(OrganizationMembership(user_id=user_id, organization_id='readiness-org', role='coordinator'))
        for user_id in ['events-user', 'events-peer']:
            db.session.add(OrganizationMembership(user_id=user_id, organization_id='events-org', role='coordinator'))
        for user_id in ['roster', 'roster-peer']:
            db.session.add(OrganizationMembership(user_id=user_id, organization_id='roster-org', role='coordinator'))
        db.session.add(OrganizationMembership(user_id='browser-volunteer' , organization_id='browser-org', role='volunteer'))
        db.session.add(Organization(id='workflow-org',name='Scheduling Organization',timezone='UTC'))
        db.session.flush()
        db.session.add(OrganizationMembership(user_id='workflow',organization_id='workflow-org',role='coordinator'))
        from volunteer_scheduler.models import VolunteerProfile, AvailabilityDay, AvailabilityInterval, Event, EventRole, SchedulingGroup, SchedulingGroupMember, Qualification, RoleQualification
        from datetime import date, time
        for i in range(1,4):
            db.session.add(VolunteerProfile(id=f'workflow-v{i}',organization_id='workflow-org',name=f'Workflow Person {i}'))
        db.session.flush()
        for i in range(1,4):
            for day in range(7):
                row=AvailabilityDay(organization_id='workflow-org',volunteer_id=f'workflow-v{i}',weekday=day)
                db.session.add(row);db.session.flush()
                db.session.add(AvailabilityInterval(organization_id='workflow-org',day_id=row.id,start_time=time(8),end_time=time(18)))
        for i in range(1,3):
            db.session.add(Event(id=f'workflow-e{i}',organization_id='workflow-org',name=f'Workflow Dinner {i}',date=date(2035,7,15+i),start_time=time(9),end_time=time(12),status='open',location='Hall'))
        db.session.add(SchedulingGroup(id='workflow-g',organization_id='workflow-org',name='Together'))
        db.session.add(Qualification(id='workflow-q',organization_id='workflow-org',name='Clinical',normalized_name='clinical'))
        db.session.flush()
        for i in range(1,3):
            db.session.add(EventRole(id=f'workflow-r{i}',organization_id='workflow-org',event_id=f'workflow-e{i}',name='Serving',required_count=2))
            db.session.add(SchedulingGroupMember(organization_id='workflow-org',group_id='workflow-g',volunteer_id=f'workflow-v{i}'))
        db.session.add(EventRole(id='workflow-clinical',organization_id='workflow-org',event_id='workflow-e1',name='Clinical',required_count=1))
        db.session.flush()
        db.session.add(RoleQualification(organization_id='workflow-org',role_id='workflow-clinical',qualification_id='workflow-q'))
        # Dedicated UI fixtures avoid sharing mutable records with workflow tests.
        db.session.add(Organization(id='ui-org', name='UI Community', timezone='America/Los_Angeles'))
        db.session.add(Organization(id='ui-other', name='Other UI Community', timezone='Pacific/Kiritimati'))
        db.session.flush()
        for organization_id in ['ui-org', 'ui-other']:
            db.session.add(OrganizationMembership(user_id='ui-restoration', organization_id=organization_id, role='coordinator'))
            db.session.add(VolunteerProfile(id=f'{organization_id}-volunteer', organization_id=organization_id,
                name=f'{organization_id} volunteer', email=f'{organization_id}@example.invalid'))
        for number in range(103):
            event_date = date(2035, 6, 15) if number < 101 else date(2035, 6, 30) if number == 101 else date(2035, 7, 1)
            name = f'Calendar event {number + 1:03}' if number < 101 else 'Month boundary event' if number == 101 else 'Next month event'
            db.session.add(Event(id=f'ui-event-{number}', organization_id='ui-org', name=name, date=event_date,
                start_time=time(9), end_time=time(12), status='open', location='Community Hall'))
        db.session.flush()
        for number in range(103):
            db.session.add(EventRole(id=f'ui-role-{number}', organization_id='ui-org', event_id=f'ui-event-{number}', name='Helper', required_count=1))
        db.session.add(Organization(id='portal-org',name='Portal Organization',timezone='America/New_York',email='coordinator@example.invalid'))
        db.session.flush()
        db.session.add(OrganizationMembership(user_id='portal-coordinator',organization_id='portal-org',role='coordinator'))
        db.session.add(OrganizationMembership(user_id='portal-volunteer',organization_id='portal-org',role='volunteer'))
        db.session.add(VolunteerProfile(id='portal-profile',organization_id='portal-org',name='Portal Volunteer'))
        db.session.add(VolunteerProfile(id='portal-other',organization_id='portal-org',name='Private Person'))
        db.session.add(Event(id='portal-event',organization_id='portal-org',name='Community Breakfast',date=date(2035,7,20),start_time=time(9),end_time=time(12),status='open',location='Community Hall',description='Arrive at the front desk'))
        db.session.flush()
        db.session.add(EventRole(id='portal-role',organization_id='portal-org',event_id='portal-event',name='Serving',required_count=1))
        for weekday in range(7):
            day=AvailabilityDay(organization_id='portal-org',volunteer_id='portal-profile',weekday=weekday)
            db.session.add(day);db.session.flush()
            db.session.add(AvailabilityInterval(organization_id='portal-org',day_id=day.id,start_time=time(8),end_time=time(18)))
        from volunteer_scheduler.models import ProfileAccess, ScheduleDraft, CreditTransaction
        history_user=User(id='history-user',email='history@example.invalid',display_name='History Volunteer')
        history_user.set_password(password);db.session.add(history_user)
        db.session.add(Organization(id='history-org',name='History Organization',timezone='UTC'))
        db.session.flush()
        db.session.add(OrganizationMembership(organization_id='history-org',user_id='history-user',role='volunteer'))
        db.session.add(VolunteerProfile(id='history-profile',organization_id='history-org',name='History Volunteer'))
        db.session.add(Event(id='history-event',organization_id='history-org',name='History Opportunity',date=date(2035,7,20),start_time=time(9),end_time=time(12),status='open'))
        db.session.flush()
        db.session.add(ProfileAccess(organization_id='history-org',user_id='history-user',volunteer_profile_id='history-profile'))
        draft=ScheduleDraft(organization_id='history-org',created_by_user_id='history-user',input_snapshot={},input_fingerprint='test')
        db.session.add(draft);db.session.flush()
        for index in range(105):db.session.add(CreditTransaction(organization_id='history-org',volunteer_id='history-profile',event_id='history-event',source_draft_id=draft.id,delta=0,balance_after=0,reason=f'Recorded correction {index}'))
        db.session.commit()
    app.run(host='127.0.0.1', port=int(os.environ.get('VD_E2E_PORT','5058')), debug=False, use_reloader=False)
