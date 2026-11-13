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
                      'LOGIN_RATE_LIMIT': '100 per minute', 'SECRET_KEY': secrets.token_urlsafe(48)})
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
        for user_id in ['race-a', 'race-b', 'browser-volunteer', 'management', 'roster', 'roster-peer', 'events-user', 'events-peer', 'readiness', 'readiness-peer', 'groups', 'groups-peer']:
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
        db.session.commit()
    app.run(host='127.0.0.1', port=5058, debug=False, use_reloader=False)
