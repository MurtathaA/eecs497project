"""Production provisioning is opt-in, schema-checked and never tested against Render."""
from types import SimpleNamespace
import pytest
from click import ClickException
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from test_auth import auth_app, password_hash, PASSWORD
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import User, OrganizationMembership
from volunteer_scheduler import provisioning

# The engine retains its isolated SQLite dialect/pool. Only the advertised target
# is replaced to test the guard; no PostgreSQL server is contacted.
FAKE_URL='postgresql+psycopg://operator:fake-only-secret@render-test.example/volunteer_desk?sslmode=require'
TARGET='render-test.example:5432/volunteer_desk'
CONFIRM=f'PROVISION {TARGET}\n'


@pytest.fixture
def production_cli(auth_app,monkeypatch):
    auth_app.config['APP_ENV']='production'
    with auth_app.app_context():monkeypatch.setattr(db.engine,'url',make_url(FAKE_URL))
    monkeypatch.setattr(provisioning,'sys',SimpleNamespace(stdin=SimpleNamespace(isatty=lambda:True)))
    return auth_app


def test_target_requires_tls_and_refuses_routing_overrides(monkeypatch):
    for url in ['sqlite:///:memory:',FAKE_URL.replace('?sslmode=require',''),FAKE_URL.replace('sslmode=require','sslmode=disable'),FAKE_URL+'&host=another.example',FAKE_URL+'&options=-csearch_path=other']:
        with pytest.raises(ClickException,match='PostgreSQL|overrides'):provisioning.production_target(make_url(url))
    assert provisioning.production_target(make_url(FAKE_URL))==TARGET
    monkeypatch.setenv('PGHOSTADDR','192.0.2.15')
    with pytest.raises(ClickException,match='overrides'):provisioning.production_target(make_url(FAKE_URL))


def test_wrong_target_and_noninteractive_input_never_connect(production_cli,monkeypatch):
    with production_cli.app_context():
        def forbidden(*args,**kwargs):raise AssertionError('Guard connected before target approval')
        monkeypatch.setattr(db.engine,'connect',forbidden)
    runner=production_cli.test_cli_runner()
    commands=[['create-user','--email','new@example.org','--display-name','New'],['set-password','--email','alice@example.org'],['grant-coordinator','--email','outsider@example.org','--organization-id','org-a'],['grant-volunteer','--email','outsider@example.org','--organization-id','org-a']]
    for command in commands:
        result=runner.invoke(args=['auth',*command],input='PROVISION wrong/database\n')
        assert result.exit_code!=0 and 'confirmation did not match' in result.output
        assert 'fake-only-secret' not in result.output and 'operator' not in result.output
        assert not isinstance(result.exception,AssertionError)
    monkeypatch.setattr(provisioning,'sys',SimpleNamespace(stdin=SimpleNamespace(isatty=lambda:False)))
    result=runner.invoke(args=['auth',*commands[0]],input=CONFIRM)
    assert result.exit_code!=0 and 'interactive terminal' in result.output


def test_successful_creation_and_membership_use_hidden_password(production_cli):
    runner=production_cli.test_cli_runner()
    result=runner.invoke(args=['auth','create-user','--email','first@example.org','--display-name','First Coordinator'],input=CONFIRM+PASSWORD+'\n'+PASSWORD+'\n')
    assert result.exit_code==0,result.output
    assert result.output.index('Database migrations match')<result.output.index('Password:')
    assert PASSWORD not in result.output and 'fake-only-secret' not in result.output and 'postgresql' not in result.output
    with production_cli.app_context():
        user=db.session.scalar(db.select(User).where(User.email=='first@example.org'))
        assert user.check_password(PASSWORD) and not user.memberships
        identity=user.id
    result=runner.invoke(args=['auth','grant-coordinator','--email','first@example.org','--organization-id','org-a'],input=CONFIRM)
    assert result.exit_code==0,result.output
    with production_cli.app_context():
        member=db.session.scalar(db.select(OrganizationMembership).where(OrganizationMembership.user_id==identity))
        assert member.role=='coordinator' and member.organization_id=='org-a'
    duplicate=runner.invoke(args=['auth','create-user','--email','first@example.org','--display-name','Duplicate'],input=CONFIRM)
    assert duplicate.exit_code!=0 and 'already exists' in duplicate.output


def test_schema_mismatch_stops_before_password_or_account_write(production_cli):
    with production_cli.app_context():
        db.session.execute(text("UPDATE alembic_version SET version_num='0008_workflow'"));db.session.commit()
    result=production_cli.test_cli_runner().invoke(args=['auth','create-user','--email','blocked@example.org','--display-name','Blocked'],input=CONFIRM)
    assert result.exit_code!=0 and 'migrations do not match' in result.output
    assert 'Password:' not in result.output
    with production_cli.app_context():
        assert db.session.scalar(db.select(User).where(User.email=='blocked@example.org')) is None
        assert db.session.execute(text('SELECT version_num FROM alembic_version')).scalar_one()=='0008_workflow'


def test_connection_errors_are_redacted(production_cli,monkeypatch):
    with production_cli.app_context():
        def unavailable(*args,**kwargs):raise OperationalError('sensitive connection data',{},RuntimeError('fake-only-secret'))
        monkeypatch.setattr(db.engine,'connect',unavailable)
    result=production_cli.test_cli_runner().invoke(args=['auth','create-user','--email','blocked@example.org','--display-name','Blocked'],input=CONFIRM)
    assert result.exit_code!=0 and 'Cannot verify database migrations' in result.output
    assert 'fake-only-secret' not in result.output and 'sensitive connection data' not in result.output
