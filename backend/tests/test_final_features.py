"""Security, optimizer, credit, import and report integration regressions."""
import base64
import io
import itertools
from datetime import date,time,timedelta
from uuid import uuid4
from collections import Counter
import pytest
from openpyxl import Workbook
from sqlalchemy import text
from test_auth import password_hash, PASSWORD, login, csrf
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (User,Organization,OrganizationMembership,VolunteerProfile,Event,EventRole,
    AvailabilityDay,AvailabilityInterval,RecoveryCode,Invitation,ProfileAccess,VolunteerRequest,PublishedAssignment,
    ProposedAssignment,ScheduleDraft,CreditOutcome,CreditTransaction,ImportBatch,Qualification,VolunteerQualification)
from volunteer_scheduler.models.common import utc_now
from volunteer_scheduler.services.optimizer import optimize
from volunteer_scheduler.services.workflow import generate_draft,publish,adjust,draft_data
from volunteer_scheduler.services.fairness import balances
from volunteer_scheduler.services.onboarding import issue_codes,reset_password
from volunteer_scheduler.services.events import edit_event
from volunteer_scheduler.security import APIError


@pytest.fixture
def feature_app(app,password_hash):
    app.config.update(LOGIN_RATE_LIMIT='1000 per minute',REGISTRATION_RATE_LIMIT='1000 per minute',REPORT_RATE_LIMIT='1000 per minute')
    with app.app_context():
        db.create_all()
        for org in ['o','foreign']:db.session.add(Organization(id=org,name=org,timezone='UTC'))
        for identity in ['owner','volunteer','stranger']:
            db.session.add(User(id=identity,email=f'{identity}@example.org',display_name=identity,password_hash=password_hash))
        db.session.flush()
        db.session.add(OrganizationMembership(organization_id='o',user_id='owner',role='coordinator'))
        for identity in ['a','b','c']:
            db.session.add(VolunteerProfile(id=identity,organization_id='o',name=identity))
        db.session.add(VolunteerProfile(id='foreign-profile',organization_id='foreign',name='Private'))
        for identity in ['e','f']:
            db.session.add(Event(id=identity,organization_id='o',name=identity,date=date(2099,1,1),start_time=time(9),end_time=time(12),status='open'))
        db.session.flush()
        for identity in ['e','f']:
            db.session.add(EventRole(id=identity+'r',event_id=identity,organization_id='o',name='Helper',required_count=1,eligibility_reviewed=True))
        for identity in ['a','b','c']:
            day=AvailabilityDay(organization_id='o',volunteer_id=identity,date=date(2099,1,1))
            db.session.add(day);db.session.flush()
            db.session.add(AvailabilityInterval(organization_id='o',day_id=day.id,start_time=time(8),end_time=time(18)))
        db.session.commit()
    return app


@pytest.fixture
def owner(feature_app):
    client=feature_app.test_client();assert login(client,'owner@example.org').status_code==200
    return client


def write(client,path,body=None,method='POST',**kwargs):
    return client.open(path,method=method,json=body,headers={'X-CSRFToken':csrf(client),'Idempotency-Key':str(uuid4())},**kwargs)


ROOT='/api/organizations/o'


def invite(client,profiles=None):
    response=write(client,ROOT+'/invitations',{'label':'Join helpers','profile_ids':profiles or []})
    assert response.status_code==201,response.json
    return response.json


def test_invitation_existing_profiles_single_use_and_no_account_claim(owner,feature_app):
    issued=invite(owner,['a','b']);token=issued['token']
    listed=owner.get(ROOT+'/invitations').json
    assert token not in str(listed) and 'token_hash' not in str(listed)
    recipient=feature_app.test_client();assert login(recipient,'volunteer@example.org').status_code==200
    assert recipient.get(ROOT+'/portal/profiles').status_code==404
    accepted=write(recipient,'/api/invitations/accept',{'token':token})
    assert accepted.status_code==200
    assert {p['id'] for p in recipient.get(ROOT+'/portal/profiles').json['profiles']}=={'a','b'}
    assert recipient.get(ROOT+'/volunteers').status_code==403
    assert write(recipient,'/api/invitations/accept',{'token':token}).status_code==200
    stranger=feature_app.test_client();login(stranger,'stranger@example.org')
    assert write(stranger,'/api/invitations/accept',{'token':token}).status_code==400
    with feature_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(VolunteerProfile).where(VolunteerProfile.organization_id=='o'))==3
        assert db.session.scalar(db.select(Invitation)).token_hash!=token


@pytest.mark.parametrize('condition',['expired','revoked','foreign-profile','bad-code','inactive-member'])
def test_invitation_restrictions(owner,feature_app,condition):
    if condition=='foreign-profile':
        assert write(owner,ROOT+'/invitations',{'profile_ids':['foreign-profile']}).status_code==404;return
    issued=invite(owner,['a'])
    if condition=='revoked': assert write(owner,ROOT+'/invitations/'+issued['invitation']['id'],method='DELETE').status_code==204
    with feature_app.app_context():
        if condition=='expired':db.session.get(Invitation,issued['invitation']['id']).expires_at=utc_now()-timedelta(seconds=1)
        if condition=='inactive-member':db.session.add(OrganizationMembership(organization_id='o',user_id='volunteer',role='volunteer',status='inactive'))
        db.session.commit()
    recipient=feature_app.test_client();login(recipient,'volunteer@example.org')
    assert write(recipient,'/api/invitations/accept',{'token':'x'*43 if condition=='bad-code' else issued['token']}).status_code==400
    with feature_app.app_context(): assert not db.session.scalars(db.select(ProfileAccess)).all()


def test_general_invitation_register_join_and_profile_isolation(owner,feature_app):
    issued=invite(owner)
    recipient=feature_app.test_client()
    response=write(recipient,'/api/auth/register',{'display_name':'New Person','email':'new@example.org','password':PASSWORD,'password_confirmation':PASSWORD})
    assert response.status_code==201
    assert recipient.get('/api/organizations').json['organizations']==[]
    assert write(recipient,'/api/invitations/accept',{'token':issued['token'],'role':'coordinator'}).status_code==422
    assert write(recipient,'/api/invitations/accept',{'token':issued['token']}).status_code==200
    profiles=recipient.get(ROOT+'/portal/profiles').json['profiles'];assert len(profiles)==1 and profiles[0]['name']=='New Person'
    assert recipient.get(ROOT+'/portal/profiles/a').status_code==404
    assert recipient.get('/api/organizations/foreign/fairness').status_code==404


@pytest.mark.parametrize('payload',[{'expires_days':0},{'expires_days':31},{'profile_ids':['a','a']},{'profile_ids':'a'},{'role':'coordinator'},{'label':''}])
def test_invalid_invitation(owner,payload): assert write(owner,ROOT+'/invitations',payload).status_code==422


def test_recovery_codes_hash_regeneration_single_use_and_session_revocation(owner,feature_app,caplog):
    assert write(owner,'/api/auth/recovery-codes',{'password':'incorrect'}).status_code==401
    old=write(owner,'/api/auth/recovery-codes',{'password':PASSWORD}).json['codes']
    codes=write(owner,'/api/auth/recovery-codes',{'password':PASSWORD}).json['codes']
    assert len(codes)==8 and len(set(codes))==8 and not set(codes)&set(old)
    cookie=owner.get_cookie(feature_app.config['SESSION_COOKIE_NAME']).value
    public=feature_app.test_client()
    body={'email':'owner@example.org','code':old[0],'password':'A new long passphrase!','password_confirmation':'A new long passphrase!'}
    assert write(public,'/api/auth/recover',body).status_code==400
    body['code']=codes[0];assert write(public,'/api/auth/recover',body).status_code==200
    assert write(public,'/api/auth/recover',body).status_code==400
    replay=feature_app.test_client();replay.set_cookie(feature_app.config['SESSION_COOKIE_NAME'],cookie)
    assert replay.get('/api/auth/me').status_code==401
    assert login(public,'owner@example.org',PASSWORD).status_code==401
    assert login(public,'owner@example.org','A new long passphrase!').status_code==200
    with feature_app.app_context():
        stored=db.session.scalars(db.select(RecoveryCode)).all()
        assert len(stored)==8 and sum(r.used_at is not None for r in stored)==1
        assert all(r.code_hash not in codes for r in stored)
    assert not any(c in caplog.text for c in codes) and body['password'] not in caplog.text


@pytest.mark.parametrize('change',[{'email':'missing@example.org'},{'code':'invalid'},{'password':'short'},{'password_confirmation':'mismatch'}])
def test_recovery_generic_failures(owner,feature_app,change):
    code=write(owner,'/api/auth/recovery-codes',{'password':PASSWORD}).json['codes'][0]
    public=feature_app.test_client()
    body={'email':'owner@example.org','code':code,'password':PASSWORD,'password_confirmation':PASSWORD}
    response=write(public,'/api/auth/recover',{**body,**change})
    assert response.status_code==400 and response.json['error']=='recovery_failed'
    with feature_app.app_context():assert db.session.scalar(db.select(db.func.count()).select_from(RecoveryCode).where(RecoveryCode.used_at.is_not(None)))==0


def request_event(person,event='e'):
    db.session.add(VolunteerRequest(organization_id='o',event_id=event,role_id=event+'r',volunteer_id=person,requested_by_user_id='owner',creation_key=str(uuid4()),creation_fingerprint='test'))


def generated(ids=None): return generate_draft('o','owner',{'event_ids':ids or ['e']},str(uuid4()))
def approved(draft): return publish('o',draft.id,'owner',{'revision':draft.revision,'approve':True})


def test_credit_publish_preview_repeat_revision_and_disabled(feature_app):
    with feature_app.app_context():
        org=db.session.get(Organization,'o');org.fairness_enabled=True
        request_event('a');request_event('b');db.session.commit()
        draft=generated();assert draft.revision==1 and balances('o')=={}
        assert not db.session.scalars(db.select(CreditTransaction)).all()
        assigned={a['volunteer_id'] for a in draft_data(draft)['assignments']}
        missed=({'a','b'}-assigned).pop();winner=({'a','b'}&assigned).pop()
        approved(draft);assert balances('o')[missed]==1 and balances('o')[winner]==0
        count=db.session.scalar(db.select(db.func.count()).select_from(CreditTransaction))
        publish('o',draft.id,'owner',{'revision':1,'approve':True})
        new=generated();approved(new)
        # Same outcome despite a new published draft produces no additional awards.
        assert balances('o')[missed] in (0,1)
        # Explicit revision switches winner and reconciles the prior event award.
        revision=generated();revision=adjust('o',revision.id,'owner',{'revision':revision.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':missed}]});approved(revision)
        assert balances('o')[missed]==0 and balances('o')[winner]==1
        before=balances('o').copy();org=db.session.get(Organization,'o');org.fairness_enabled=False;db.session.commit()
        other=generated(['f']);approved(other);assert balances('o')==before
        assert db.session.scalar(db.select(db.func.count()).select_from(CreditOutcome))==2
        assert balances('foreign')=={}


def test_credit_spend_cancellation_and_later_spending_replay(feature_app):
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True
        request_event('b');db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':'a'}]});approved(d)
        assert balances('o')['b']==1
        # Nonoverlapping second event. b spends its first credit.
        event=db.session.get(Event,'f');event.start_time=time(13);event.end_time=time(14)
        request_event('b','f');db.session.commit()
        d=generated(['f']);approved(d);assert balances('o')['b']==0
        e=db.session.get(Event,'e');edit_event('o','e',{'revision':e.revision,'status':'cancelled','confirm_cancel':True})
        assert balances('o')['b']==0
        assert all(t.balance_after>=0 for t in db.session.scalars(db.select(CreditTransaction)))
        assert sum(t.delta for t in db.session.scalars(db.select(CreditTransaction).where(CreditTransaction.volunteer_id=='b')))==0


@pytest.mark.parametrize('reason',['inactive','unavailable','unqualified','withdrawn','no_request','outside_overlap','infeasible_group'])
def test_credit_eligibility(feature_app,reason):
    with feature_app.app_context():
        from volunteer_scheduler.models import RoleQualification,SchedulingGroup,SchedulingGroupMember
        db.session.get(Organization,'o').fairness_enabled=True
        if reason!='no_request':request_event('b')
        if reason=='inactive':db.session.get(VolunteerProfile,'b').status='inactive'
        elif reason=='unavailable':db.session.execute(db.delete(AvailabilityInterval).where(AvailabilityInterval.day_id.in_(db.select(AvailabilityDay.id).where(AvailabilityDay.volunteer_id=='b'))))
        elif reason=='unqualified':
            db.session.add(Qualification(id='q',organization_id='o',name='Special',normalized_name='special'));db.session.flush()
            db.session.add(RoleQualification(organization_id='o',role_id='er',qualification_id='q'))
        elif reason=='withdrawn':db.session.flush();db.session.scalar(db.select(VolunteerRequest)).status='withdrawn'
        elif reason=='outside_overlap':
            db.session.commit();d=generated(['f']);d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[{'event_id':'f','role_id':'fr','volunteer_id':'b'}]});approved(d)
        elif reason=='infeasible_group':
            db.session.add(SchedulingGroup(id='g',organization_id='o',name='Together'));db.session.flush()
            for v in ['a','b']:db.session.add(SchedulingGroupMember(organization_id='o',group_id='g',volunteer_id=v))
        db.session.commit();approved(generated())
        assert balances('o').get('b',0)==0


def test_publication_failure_rolls_back_credit_ledger(feature_app,monkeypatch):
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True;request_event('b');db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[]});identity=d.id
        original=db.session.add
        def fail(obj,*a,**kw):
            if isinstance(obj,PublishedAssignment):raise RuntimeError('forced')
            return original(obj,*a,**kw)
        # Force a later write failure after the credit reconciliation.
        from volunteer_scheduler.services import notification_sources
        monkeypatch.setattr(notification_sources,'publication_contexts',lambda *a: (_ for _ in ()).throw(RuntimeError('forced')))
        with pytest.raises(RuntimeError):approved(d)
        assert not db.session.scalars(db.select(CreditTransaction)).all()
        assert not db.session.scalars(db.select(CreditOutcome)).all()
        assert db.session.get(ScheduleDraft,identity).status=='draft'


def encoded_csv(content): return {'filename':'people.csv','content_base64':base64.b64encode(content.encode()).decode()}


def upload_preview(client,content,mapping):
    uploaded=write(client,ROOT+'/imports',encoded_csv(content));assert uploaded.status_code==201,uploaded.json
    identity=uploaded.json['id'];preview=write(client,ROOT+f'/imports/{identity}/preview',{'mapping':mapping})
    assert preview.status_code==200,preview.json
    return identity,preview.json


def confirm_import(client,identity,preview,rows,**changes):
    return write(client,ROOT+f'/imports/{identity}/confirm',{'preview_hash':preview['preview_hash'],'include_rows':rows,'acknowledge_duplicates':False,'confirm_qualifications':False,**changes})


def test_csv_import_unicode_validation_duplicates_confirmation_and_no_login(owner,feature_app):
    identity,preview=upload_preview(owner,'First,Last,Email,Phone,Qualifications,Roles,Notes\nZoë,李,shared@example.org,555-0100,First Aid,Helper,Welcome\nAl,Young,shared@example.org,555-0100,,,Shared contact\nInvalid,,bad-email,,,,\n',{'first_name':0,'last_name':1,'email':2,'phone':3,'qualifications':4,'preferred_roles':5,'notes':6})
    assert not preview['rows'][0]['errors'] and preview['rows'][1]['duplicates'] and preview['rows'][2]['errors']
    assert confirm_import(owner,identity,preview,[2,3]).status_code==422
    result=confirm_import(owner,identity,preview,[2,3],acknowledge_duplicates=True,confirm_qualifications=True)
    assert result.status_code==200 and result.json['imported']==2 and result.json['excluded']==1
    assert confirm_import(owner,identity,preview,[2,3],acknowledge_duplicates=True,confirm_qualifications=True).json==result.json
    assert confirm_import(owner,identity,preview,[2],confirm_qualifications=True).status_code==409
    with feature_app.app_context():
        profiles=db.session.scalars(db.select(VolunteerProfile).where(VolunteerProfile.email=='shared@example.org')).all()
        assert len(profiles)==2 and {p.name for p in profiles}=={'Zoë 李','Al Young'}
        assert next(p for p in profiles if p.name=='Zoë 李').preferred_roles==['Helper']
        assert db.session.scalar(db.select(db.func.count()).select_from(User))==3
        assert db.session.scalar(db.select(db.func.count()).select_from(VolunteerQualification))==1
        assert db.session.get(ImportBatch,identity).records==[]


@pytest.mark.parametrize('content',['','name\n','name,name\nOne,Two\n','name\n"unterminated','name\n'+('a'*5001),'name\n'+('One\n'*501),'name\x00\nPerson'])
def test_bad_csv_rejected(owner,content): assert write(owner,ROOT+'/imports',encoded_csv(content)).status_code==422


@pytest.mark.parametrize('mapping',[{}, {'unknown':0},{'name':7},{'name':True},{'name':0,'email':0},{'first_name':0}])
def test_invalid_mapping(owner,mapping):
    uploaded=write(owner,ROOT+'/imports',encoded_csv('Name,Email\nPerson,p@example.org\n')).json
    assert write(owner,ROOT+f'/imports/{uploaded["id"]}/preview',{'mapping':mapping}).status_code==422


def test_xlsx_literal_cells_and_formula_rejection(owner):
    workbook=Workbook();sheet=workbook.active;sheet.append(['Name','Email']);sheet.append(['XLSX Person','xlsx@example.org'])
    output=io.BytesIO();workbook.save(output)
    payload={'filename':'people.xlsx','content_base64':base64.b64encode(output.getvalue()).decode()}
    response=write(owner,ROOT+'/imports',payload);assert response.status_code==201,response.json
    preview=write(owner,ROOT+f'/imports/{response.json["id"]}/preview',{'mapping':{'name':0,'email':1}}).json
    assert confirm_import(owner,response.json['id'],preview,[2]).status_code==200
    sheet.append(['=1+1','formula@example.org']);output=io.BytesIO();workbook.save(output)
    payload['content_base64']=base64.b64encode(output.getvalue()).decode()
    assert write(owner,ROOT+'/imports',payload).status_code==422


def test_import_transaction_rollback_and_roster_stale_preview(owner,feature_app):
    identity,preview=upload_preview(owner,'Name\nOne\nTwo\n',{'name':0})
    with feature_app.app_context():
        db.session.execute(text("CREATE TRIGGER reject_second_import BEFORE INSERT ON volunteer_profiles WHEN NEW.name='Two' BEGIN SELECT RAISE(ABORT,'test rollback'); END"));db.session.commit()
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError):confirm_import(owner,identity,preview,[2,3])
    with feature_app.app_context():
        assert db.session.scalar(db.select(VolunteerProfile).where(VolunteerProfile.name=='One')) is None
        assert db.session.get(ImportBatch,identity).completed_at is None
        db.session.execute(text('DROP TRIGGER reject_second_import'));db.session.add(VolunteerProfile(organization_id='o',name='One'));db.session.commit()
    assert confirm_import(owner,identity,preview,[2]).status_code==409
    assert write(owner,'/api/organizations/foreign/imports/'+identity+'/preview',{'mapping':{'name':0}}).status_code==404


def test_reports_published_only_credits_filters_and_safe_export(owner,feature_app):
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True;request_event('b');db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[]});approved(d)
        generated(['f'])  # A filled draft must never count officially.
    report=owner.get(ROOT+'/reports/overview').json
    assert report['summary']['period']['assignments']==0
    fairness=owner.get(ROOT+'/reports/fairness').json
    assert fairness['summary']['priority_credits']['supported'] is True
    assert fairness['summary']['priority_credits']['eligible_unfulfilled']==1
    assert next(r for r in fairness['rows'] if r['id']=='b')['priority_credits']==1
    filtered=owner.get(ROOT+'/reports/fairness?event_id=f').json
    assert filtered['summary']['priority_credits']['eligible_unfulfilled']==0
    csv=owner.get(ROOT+'/reports/fairness/export.csv');assert csv.status_code==200
    assert b'Priority credits (current balance)' in csv.data and b'Credit transaction date' in csv.data
    assert owner.get('/api/organizations/foreign/reports/fairness').status_code==404


def pure_problem(qualifications,needs,priorities=None,groups=()):
    events=[{'id':f'e{i}','priority':(priorities or ['medium']*len(needs))[i],'date':'2099-01-01','start_time':'09:00','roles':[{'id':f'r{i}','name':'Role','required_count':1}]} for i in range(len(needs))]
    def validate(values):
        issues=[]
        for a in values:
            if not set(needs[int(a['event_id'][1:])])<=set(qualifications[int(a['volunteer_id'][1:])]):issues.append({'code':'qualification'})
        if any(n>1 for n in Counter(a['role_id'] for a in values).values()):issues.append({'code':'capacity'})
        if any(n>1 for n in Counter(a['volunteer_id'] for a in values).values()):issues.append({'code':'overlap'})
        for e in events:
            for unit in groups:
                present={a['volunteer_id'] for a in values if a['event_id']==e['id']} & set(unit)
                if present and present!=set(unit):issues.append({'code':'group_separation'})
        return issues
    people=[{'id':f'v{i}'} for i in range(len(qualifications))]
    conflicts=[(a['id'],b['id']) for i,a in enumerate(events) for b in events[i+1:]]
    return events,people,validate,conflicts


def test_optimizer_repairs_greedy_role_trap_and_is_deterministic():
    from volunteer_scheduler.services.engine import generate
    e,v,validate,conflicts=pure_problem([['special'],[]],[[],['special']])
    assert len(generate(e,v,[],[],[],validate))==1
    a,meta=optimize(e,v,[],[],[],validate,conflict_pairs=conflicts)
    b,_=optimize(e,v,[],[],[],validate,conflict_pairs=conflicts)
    assert len(a)==2 and a==b and meta['proven_optimal'] and not validate(a)


@pytest.mark.parametrize('mask',range(16))
def test_small_optimizer_matches_exhaustive_maximum(mask):
    quals=[['a'] if mask&(1<<i) else [] for i in range(4)]
    e,v,validate,conflicts=pure_problem(quals,[[],['a'],[]])
    actual,meta=optimize(e,v,[],[],[],validate,conflict_pairs=conflicts)
    optimum=0
    for choices in itertools.product([None,*range(4)],repeat=3):
        candidate=[{'event_id':f'e{i}','role_id':f'r{i}','volunteer_id':f'v{p}'} for i,p in enumerate(choices) if p is not None]
        if not validate(candidate):optimum=max(optimum,len(candidate))
    assert len(actual)==optimum and meta['proven_optimal']


def test_optimizer_priority_over_preferences_and_bounded_fallback():
    e,v,validate,conflicts=pure_problem([[]],[[],[]],['high','low'])
    result,meta=optimize(e,v,[],[],[],validate,conflict_pairs=conflicts,requests=[{'event_id':'e1','role_id':'r1','volunteer_id':'v0'}],credits={'v0':99999})
    assert result[0]['event_id']=='e0' and meta['proven_optimal']
    limited,meta=optimize(e,v,[],[],[],validate,conflict_pairs=conflicts,node_limit=1)
    assert not validate(limited) and not meta['proven_optimal'] and meta['status']=='feasible_limit'


def test_optimizer_credits_only_after_coverage_and_requests():
    e,v,validate,conflicts=pure_problem([[],[]],[[]])
    requests=[{'event_id':'e0','role_id':'r0','volunteer_id':f'v{i}'} for i in [0,1]]
    result,meta=optimize(e,v,[],[],[],validate,requests=requests,credits={'v1':3},conflict_pairs=conflicts)
    assert result[0]['volunteer_id']=='v1'
    result,_=optimize(e,v,[],[],[],validate,requests=requests,credits={},conflict_pairs=conflicts)
    assert result[0]['volunteer_id']=='v0'


def test_self_profile_permissions_and_credit_read_only(owner,feature_app):
    issued=invite(owner,['a']);client=feature_app.test_client();login(client,'volunteer@example.org')
    assert write(client,'/api/invitations/accept',{'token':issued['token']}).status_code==200
    path=ROOT+'/portal/profiles/a'
    current=client.get(path).json['profile']
    result=write(client,path,{'revision':current['revision'],'name':'My new name','preferred_roles':['Helper']},'PATCH')
    assert result.status_code==200 and result.json['profile']['name']=='My new name'
    assert write(client,path,{'revision':result.json['profile']['revision'],'status':'active'},'PATCH').status_code==422
    assert write(client,ROOT+'/portal/profiles/b',{'revision':1,'name':'Take over'},'PATCH').status_code==404
    credits=client.get(path+'/fairness');assert credits.status_code==200
    assert [v['volunteer_id'] for v in credits.json['balances']]==['a']
    assert write(client,path+'/fairness',{'balance':999},'PATCH').status_code==405
    assert write(client,ROOT+'/fairness',{'enabled':True,'revision':1},'PATCH').status_code==403


@pytest.mark.parametrize('attack',['sparse_column','sparse_row','macro','external_links','entity','bad_archive'])
def test_xlsx_archive_defenses(owner,attack):
    import zipfile
    if attack=='bad_archive':
        payload={'filename':'attack.xlsx','content_base64':base64.b64encode(b'not a zip archive').decode()}
    else:
        workbook=Workbook();workbook.active.append(['Name']);workbook.active.append(['Safe']);output=io.BytesIO();workbook.save(output)
        original=zipfile.ZipFile(io.BytesIO(output.getvalue()));changed=io.BytesIO()
        with zipfile.ZipFile(changed,'w') as archive:
            for item in original.infolist():
                content=original.read(item.filename)
                if item.filename=='xl/worksheets/sheet1.xml':
                    if attack=='sparse_column':content=content.replace(b'r="A2"',b'r="XFD2"')
                    if attack=='sparse_row':content=content.replace(b'r="A2"',b'r="A1048576"')
                    if attack=='entity':content=b'<!DOCTYPE x [<!ENTITY x "test">]>'+content
                archive.writestr(item.filename,content)
            if attack=='macro':archive.writestr('xl/vbaProject.bin',b'macro')
            if attack=='external_links':archive.writestr('xl/externalLinks/externalLink1.xml',b'<externalLink/>')
        payload={'filename':'attack.xlsx','content_base64':base64.b64encode(changed.getvalue()).decode()}
    assert write(owner,ROOT+'/imports',payload).status_code==422


def test_recovery_rate_limit_and_csrf(feature_app):
    feature_app.config['RECOVERY_RATE_LIMIT']='2 per minute'
    client=feature_app.test_client()
    assert client.post('/api/auth/recover',json={}).status_code==403
    assert write(client,'/api/auth/recover',{}).status_code==400
    assert write(client,'/api/auth/recover',{}).status_code==400
    result=write(client,'/api/auth/recover',{})
    assert result.status_code==429 and 'Retry-After' in result.headers


@pytest.mark.parametrize('kind',['invitation','recovery'])
def test_single_use_credentials_are_atomic_under_concurrent_requests(tmp_path,password_hash,kind):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from volunteer_scheduler import create_app
    from volunteer_scheduler.services.onboarding import create_invitation,accept_invitation
    app=create_app({'TESTING':True,'SQLALCHEMY_DATABASE_URI':f'sqlite:///{tmp_path / "single-use.sqlite3"}'})
    with app.app_context():
        db.create_all()
        db.session.add(Organization(id='o',name='Concurrency',timezone='UTC'))
        for identity in ['owner','first','second']:db.session.add(User(id=identity,email=f'{identity}@example.org',display_name=identity,password_hash=password_hash))
        db.session.flush();db.session.add(OrganizationMembership(organization_id='o',user_id='owner',role='coordinator'));db.session.commit()
        if kind=='invitation':_,token=create_invitation('o','owner',{})
        else:token=issue_codes('owner',PASSWORD)[0]
    barrier=Barrier(2)
    def attempt(identity):
        with app.app_context():
            barrier.wait()
            try:
                if kind=='invitation':accept_invitation(identity,token)
                else:reset_password({'email':'owner@example.org','code':token,'password':PASSWORD+'new','password_confirmation':PASSWORD+'new'})
                return 200
            except APIError as e:return e.status
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,['first','second']))
        assert sorted(results)==[200,400]
        with app.app_context():
            if kind=='invitation':assert db.session.scalar(db.select(db.func.count()).select_from(ProfileAccess))==1
            else:assert db.session.scalar(db.select(db.func.count()).select_from(RecoveryCode).where(RecoveryCode.used_at.is_not(None)))==1
    finally:
        with app.app_context():db.session.remove();db.engine.dispose()


def test_static_self_host_frontend_preserves_api_boundaries(tmp_path):
    from volunteer_scheduler import create_app
    (tmp_path/'index.html').write_text('<!doctype html><title>Volunteer Desk</title>')
    (tmp_path/'assets').mkdir();(tmp_path/'assets'/'app.js').write_text('export const ready=true;')
    app=create_app({'TESTING':True,'FRONTEND_DIST':str(tmp_path)})
    client=app.test_client()
    assert client.get('/').status_code==200
    assert client.get('/assets/app.js').status_code==200
    assert client.get('/api/not-real').status_code==404
    assert client.get('/assets/../index.html').status_code==404


def test_withdrawal_and_request_churn_do_not_multiply_event_credits(owner,feature_app):
    issued=invite(owner,['b']);assert write(owner,'/api/invitations/accept',{'token':issued['token']}).status_code==200
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True;request_event('b');db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[]});approved(d)
        assert balances('o')['b']==1
    for _ in range(3):
        with feature_app.app_context():
            r=db.session.scalar(db.select(VolunteerRequest).where(VolunteerRequest.volunteer_id=='b',VolunteerRequest.status=='requested'))
            identity,revision=r.id,r.revision
        response=write(owner,ROOT+f'/portal/profiles/b/requests/{identity}',{'revision':revision,'confirm':True},'PATCH')
        assert response.status_code==200
        with feature_app.app_context():assert balances('o')['b']==0
        response=write(owner,ROOT+'/portal/profiles/b/requests',{'event_id':'e','role_id':'er'});assert response.status_code==201,response.json
        with feature_app.app_context():
            assert balances('o')['b']==0
            d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[]});approved(d)
            assert balances('o')['b']==1
            assert db.session.scalar(db.select(db.func.count()).select_from(CreditOutcome))==1


def test_disabled_revision_reverses_existing_outcome_without_new_awards(feature_app):
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True;request_event('b');db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[]});approved(d)
        assert balances('o')['b']==1
        db.session.get(Organization,'o').fairness_enabled=False;db.session.commit()
        d=generated();d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':'b'}]});approved(d)
        assert balances('o')['b']==0
        assert db.session.scalar(db.select(db.func.count()).select_from(CreditOutcome))==1
        assert db.session.scalar(db.select(CreditOutcome)).outcome=='void'


def test_atomic_group_role_permutations_recover_greedy_failure():
    event={'id':'e','priority':'medium','date':'2099-01-01','start_time':'09:00','roles':[{'id':r,'name':r,'required_count':1} for r in ['A','B','C']]}
    allowed={'a':{'A','B'},'b':{'A','C'},'c':{'A','C'}}
    def validate(values):
        issues=[]
        if any(a['role_id'] not in allowed[a['volunteer_id']] for a in values):issues.append({'code':'qualification'})
        if any(n>1 for n in Counter(a['role_id'] for a in values).values()):issues.append({'code':'capacity'})
        if any(n>1 for n in Counter(a['volunteer_id'] for a in values).values()):issues.append({'code':'duplicate_position'})
        if values and len({a['volunteer_id'] for a in values})!=3:issues.append({'code':'group_separation'})
        return issues
    people=[{'id':v} for v in allowed]
    from volunteer_scheduler.services.engine import generate
    assert generate([event],people,[list(allowed)],[],[],validate)==[]
    result,metadata=optimize([event],people,[list(allowed)],[],[],validate)
    assert len(result)==3 and not validate(result) and metadata['proven_optimal']


def test_credit_eligibility_preserves_explicit_group_override(feature_app):
    from volunteer_scheduler.models import SchedulingGroup,SchedulingGroupMember
    with feature_app.app_context():
        db.session.get(Organization,'o').fairness_enabled=True
        db.session.add(SchedulingGroup(id='g',organization_id='o',name='Together'));db.session.flush()
        for v in ['a','b']:db.session.add(SchedulingGroupMember(organization_id='o',group_id='g',volunteer_id=v))
        request_event('b');db.session.commit()
        d=generated()
        d=adjust('o',d.id,'owner',{'revision':d.revision,'assignments':[{'event_id':'e','role_id':'er','volunteer_id':'b'}],
            'acknowledge_groups':True,'reason':'Coordinator confirms separate transport'})
        approved(d)
        outcome=db.session.scalar(db.select(CreditOutcome).where(CreditOutcome.volunteer_id=='b'))
        assert outcome.outcome=='assigned' and outcome.eligibility['eligible']
        assert outcome.eligibility['authorized_group_overrides']


def test_xlsx_shared_string_expansion_has_a_total_character_budget(owner):
    import zipfile
    ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    workbook=Workbook();sheet=workbook.active;sheet.append(['Name','Email','Notes'])
    for _ in range(150):sheet.append(['x','x','x'])
    source=io.BytesIO();workbook.save(source);output=io.BytesIO()
    text_value=''.join(f'{n:04x}' for n in range(1250))  # Exactly 5000 characters, not an archive compression bomb.
    with zipfile.ZipFile(io.BytesIO(source.getvalue())) as original,zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for part in original.infolist():
            content=original.read(part.filename)
            if part.filename=='xl/worksheets/sheet1.xml':
                # Preserve sparse coordinates and replace only data cell inline strings.
                import re
                content=re.sub(rb'(<c r="[A-C](?:[2-9]|[1-9][0-9]+)"[^>]*?)t="inlineStr"><is><t>x</t></is></c>',rb'\1t="s"><v>0</v></c>',content)
            elif part.filename=='[Content_Types].xml':
                content=content.replace(b'</Types>',b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
            elif part.filename=='xl/_rels/workbook.xml.rels':
                content=content.replace(b'</Relationships>',b'<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml" Id="sharedStrings"/></Relationships>')
            archive.writestr(part.filename,content)
        archive.writestr('xl/sharedStrings.xml',f'<sst xmlns="{ns}"><si><t>{text_value}</t></si></sst>')
    response=write(owner,ROOT+'/imports',{'filename':'shared.xlsx','content_base64':base64.b64encode(output.getvalue()).decode()})
    assert response.status_code==422 and 'Expanded spreadsheet cell text' in response.json['message']


def test_recovery_code_status_reads_do_not_exhaust_generation_quota(owner):
    for _ in range(8):assert owner.get('/api/auth/recovery-codes').status_code==200
    for _ in range(5):
        response=write(owner,'/api/auth/recovery-codes',{'password':PASSWORD})
        assert response.status_code==200 and len(response.json['codes'])==8
    assert write(owner,'/api/auth/recovery-codes',{'password':PASSWORD}).status_code==429
    assert owner.get('/api/auth/recovery-codes').json['remaining']==8
