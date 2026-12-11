"""Final correction regressions through real authorization and persisted workflows."""
from test_final_features import (feature_app,owner,password_hash,write,ROOT,request_event,generated,approved)
from test_auth import PASSWORD,login
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (Organization,OrganizationMembership,User,VolunteerProfile,CreditOutcome,CreditTransaction,Event,AuthSession,RecoveryCode)
from volunteer_scheduler.services.workflow import adjust,draft_data
from volunteer_scheduler.services.fairness import balances,optimization_balances
from sqlalchemy import text
import pytest


def test_repeated_unchanged_publications_do_not_oscillate(feature_app):
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True
        request_event('a');request_event('b');db.session.commit()
        first=generated();winner=draft_data(first)['assignments'][0]['volunteer_id'];approved(first)
        baseline=balances('o');count=db.session.scalar(db.select(db.func.count()).select_from(CreditTransaction))
        for _ in range(4):
            proposal=generated();assert draft_data(proposal)['assignments'][0]['volunteer_id']==winner
            approved(proposal);assert balances('o')==baseline
        assert db.session.scalar(db.select(db.func.count()).select_from(CreditTransaction))==count
        assert all(v>=0 for v in baseline.values())
        assert optimization_balances('o',['e','f'])['e']=={}
        assert optimization_balances('o',['e','f'])['f']==baseline


def test_disabled_unrelated_replacement_preserves_missed_request(feature_app):
    with feature_app.app_context():
        org=db.session.get(Organization,'o');org.fairness_enabled=True;request_event('b');db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':'a'}]});approved(d)
        assert balances('o')['b']==1
        org=db.session.get(Organization,'o');org.fairness_enabled=False;db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':'c'}]});approved(d)
        assert balances('o')['b']==1
        org=db.session.get(Organization,'o');org.fairness_enabled=True;db.session.commit()
        assert optimization_balances('o',['f'])['f']['b']==1


def test_owner_deletion_removes_populated_scoped_graph_and_preserves_accounts(owner,feature_app):
    with feature_app.app_context():
        db.session.get(Organization,'o').owner_user_id='owner'
        db.session.add(OrganizationMembership(organization_id='foreign',user_id='owner',role='coordinator'))
        db.session.add(RecoveryCode(id='saved-recovery',user_id='owner',code_hash='0'*64))
        db.session.commit()
        approved(generated())
        before_users=set(db.session.scalars(db.select(User.id)))
        before_hash=db.session.get(User,'owner').password_hash
        before_sessions=set(db.session.scalars(db.select(AuthSession.token_hash)))
    response=write(owner,ROOT,{'name':'o','password':PASSWORD,'confirm':True,'revision':owner.get(ROOT).json['organization']['revision']},'DELETE')
    assert response.status_code==204,response.json
    with feature_app.app_context():
        assert db.session.get(Organization,'o') is None
        assert db.session.get(Organization,'foreign')
        assert set(db.session.scalars(db.select(User.id)))==before_users
        assert db.session.get(User,'owner').password_hash==before_hash
        assert set(db.session.scalars(db.select(AuthSession.token_hash)))==before_sessions
        assert db.session.get(RecoveryCode,'saved-recovery').code_hash=='0'*64
        for table in db.metadata.tables.values():
            if 'organization_id' in table.c:assert db.session.scalar(db.select(db.func.count()).select_from(table).where(table.c.organization_id=='o'))==0
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]
    assert owner.get('/api/auth/me').status_code==200
    assert owner.get('/api/organizations/foreign').status_code==200


@pytest.mark.parametrize('change',[{'name':'wrong'},{'password':'wrong'},{'confirm':False},{'revision':99}])
def test_deletion_confirmation_failures_are_atomic(owner,feature_app,change):
    with feature_app.app_context():db.session.get(Organization,'o').owner_user_id='owner';db.session.commit()
    response=write(owner,ROOT,{'name':'o','password':PASSWORD,'confirm':True,'revision':owner.get(ROOT).json['organization']['revision'],**change},'DELETE')
    assert response.status_code in [403,409]
    with feature_app.app_context():assert db.session.get(VolunteerProfile,'a')


def test_nonowner_and_foreign_deletion_denied(owner,feature_app):
    assert write(owner,ROOT,{'name':'o','password':PASSWORD,'confirm':True,'revision':owner.get(ROOT).json['organization']['revision']},'DELETE').status_code==403
    assert write(owner,'/api/organizations/foreign',{},'DELETE').status_code==404


def test_delete_failure_rolls_back_children(owner,feature_app):
    from sqlalchemy.exc import IntegrityError
    with feature_app.app_context():
        db.session.get(Organization,'o').owner_user_id='owner'
        db.session.execute(text("CREATE TRIGGER block_delete BEFORE DELETE ON organizations BEGIN SELECT RAISE(ABORT,'test rollback'); END"));db.session.commit()
    response=write(owner,ROOT,{'name':'o','password':PASSWORD,'confirm':True,'revision':owner.get(ROOT).json['organization']['revision']},'DELETE')
    assert response.status_code==409
    with feature_app.app_context():assert db.session.get(VolunteerProfile,'a') and db.session.get(Organization,'o')


def test_authorized_history_beyond_one_hundred(owner,feature_app):
    from volunteer_scheduler.models import ProfileAccess
    with feature_app.app_context():
        source=generated()
        db.session.add(ProfileAccess(organization_id='o',user_id='owner',volunteer_profile_id='a'))
        for i in range(105):db.session.add(CreditTransaction(organization_id='o',volunteer_id='a',event_id='e',source_draft_id=source.id,delta=0,balance_after=0,reason=f'Correction {i}'))
        db.session.commit()
    path=ROOT+'/portal/profiles/a/fairness'
    first=owner.get(path).json;second=owner.get(path+'?offset=100').json
    assert len(first['transactions'])==100 and first['page']['has_more']
    assert len(second['transactions'])==5 and not second['page']['has_more']
    assert not {r['id'] for r in first['transactions']} & {r['id'] for r in second['transactions']}
    assert all(t['event_name']=='e' for t in second['transactions'])
    assert owner.get(path+'?offset=-1').status_code==422
    assert owner.get(ROOT+'/portal/profiles/b/fairness').status_code==404


def test_future_credit_and_same_event_spending_are_separated(feature_app):
    from datetime import time
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True
        request_event('a');request_event('b');db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':'a'}]});approved(d)
        assert balances('o')['b']==1
        e=db.session.get(Event,'f');e.start_time=time(13);e.end_time=time(14)
        request_event('a','f');request_event('b','f');db.session.commit()
        d=generated(['f']);assert draft_data(d)['assignments'][0]['volunteer_id']=='b';approved(d)
        assert balances('o')['b']==0
        again=generated(['f']);assert draft_data(again)['assignments'][0]['volunteer_id']=='b'
        together=generated(['e','f']);values=draft_data(together)['assignments']
        assert {v['event_id']:v['volunteer_id'] for v in values}=={'e':'a','f':'b'}
        db.session.get(Organization,'o').fairness_enabled=False;db.session.commit()
        revised=generated(['e']);revised=adjust('o',revised.id,'owner',{'revision':revised.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':'c'}]});approved(revised)
        assert balances('o')['b']==0
        db.session.get(Organization,'o').fairness_enabled=True
        db.session.get(VolunteerProfile,'a').status='inactive';db.session.commit()
        changed=generated(['e']);assert draft_data(changed)['assignments'][0]['volunteer_id']=='b'


def test_simultaneous_first_publications_do_not_feed_each_other(feature_app):
    from datetime import time
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True
        later=db.session.get(Event,'f');later.start_time=time(13);later.end_time=time(14)
        for event in ['e','f']:
            request_event('a',event);request_event('b',event)
        db.session.commit()
        initial=generated(['e','f']);expected=draft_data(initial)['assignments'];approved(initial)
        assert optimization_balances('o',['e','f'])=={'e':{},'f':{}}
        transaction_count=db.session.scalar(db.select(db.func.count()).select_from(CreditTransaction))
        for _ in range(3):
            regenerated=generated(['e','f'])
            actual=draft_data(regenerated)['assignments']
            assert {(a['event_id'],a['role_id'],a['volunteer_id']) for a in actual}=={(a['event_id'],a['role_id'],a['volunteer_id']) for a in expected}
            approved(regenerated)
            assert optimization_balances('o',['e','f'])=={'e':{},'f':{}}
        assert db.session.scalar(db.select(db.func.count()).select_from(CreditTransaction))==transaction_count


def test_ownership_migration_preserves_legacy_data_and_ambiguity(tmp_path):
    from volunteer_scheduler import create_app
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f'sqlite:///{tmp_path / "ownership.sqlite3"}'})
    runner=app.test_cli_runner();result=runner.invoke(args=['db','upgrade','0011_final_features']);assert result.exit_code==0,result.output
    with app.app_context():
        for sql in ["INSERT INTO users(id,email,display_name) VALUES('a','a@example.org','A'),('b','b@example.org','B')",
                    "INSERT INTO organizations(id,name,timezone) VALUES('solo','Keep Solo','UTC'),('ambiguous','Keep Shared','UTC')",
                    "INSERT INTO organization_memberships(id,organization_id,user_id,role) VALUES('m1','solo','a','coordinator'),('m2','ambiguous','a','coordinator'),('m3','ambiguous','b','coordinator')",
                    "INSERT INTO volunteer_profiles(id,organization_id,name) VALUES('v','solo','Keep Profile')"]:
            db.session.execute(text(sql))
        db.session.commit()
    result=runner.invoke(args=['db','upgrade']);assert result.exit_code==0,result.output
    with app.app_context():
        assert db.session.get(Organization,'solo').owner_user_id=='a'
        assert db.session.get(Organization,'ambiguous').owner_user_id is None
        assert db.session.get(VolunteerProfile,'v').name=='Keep Profile'
        assert db.session.execute(text('PRAGMA foreign_key_check')).all()==[]
    result=runner.invoke(args=['db','check']);assert result.exit_code==0,result.output
