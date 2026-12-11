"""Google Forms-style exports through the real upload/preview/confirmation API."""
import base64
from pathlib import Path

import pytest
from test_final_features import (
    feature_app, owner, password_hash, write, ROOT, encoded_csv, confirm_import,
)
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import (
    ContactAccount, VolunteerProfile, Qualification, VolunteerQualification, User, ProfileAccess,
)

FIXTURES=Path(__file__).resolve().parents[2]/'tests'/'fixtures'


@pytest.mark.parametrize('extension',['csv','xlsx'])
def test_forms_export_preview_and_transactional_import(owner,feature_app,extension):
    with feature_app.app_context():
        db.session.add(ContactAccount(id='shared-contact',organization_id='o',name='Shared contact',email='shared@example.invalid'))
        db.session.commit()
    filename=f'google-forms-responses.{extension}'
    response=write(owner,ROOT+'/imports',{
        'filename':filename,'content_base64':base64.b64encode((FIXTURES/filename).read_bytes()).decode(),
    })
    assert response.status_code==201,response.json
    uploaded=response.json
    mapping={'first_name':1,'last_name':2,'email':3,'phone':4,'qualifications':5,'preferred_roles':6,'notes':7}
    assert uploaded['suggested_mapping']==mapping
    assert uploaded['headers'][0]=='Timestamp' and 0 not in mapping.values() and 8 not in mapping.values()
    assert len(uploaded['sample'])==3 and all(len(row)==9 for row in uploaded['sample'])
    assert uploaded['sample'][0][2]=='Rivera, Jr.'
    assert uploaded['sample'][0][7]=='Can help, after lunch.\nPlease call "Z".'
    identity=uploaded['id']
    response=write(owner,ROOT+f'/imports/{identity}/preview',{'mapping':mapping})
    assert response.status_code==200,response.json
    preview=response.json
    first,empty,shared=preview['rows']
    assert all(not row['errors'] for row in preview['rows'])
    assert first['values']['name']=='Zoë Rivera, Jr.'
    assert first['values']['qualifications']==['First Aid','CPR']
    assert first['values']['preferred_roles']==['Greeter','Driver']
    assert first['values']['phone']=='+1 (555) 010-0100'
    assert first['values']['notes']=='Can help, after lunch.\nPlease call "Z".'
    assert any(match['reference']=='shared-contact' for match in first['duplicates'])
    assert any(match['reference']=='file row 2' for match in shared['duplicates'])
    assert empty['values']['email'] is None and empty['values']['phone'] is None
    assert empty['values']['qualifications']==[] and empty['values']['preferred_roles']==[]
    assert empty['values']['notes']=='Line one\nLine two.'
    assert shared['values']['qualifications']==['Food Safety','CPR']
    assert shared['values']['preferred_roles']==['Driver','Setup'] and shared['values']['notes'] is None
    assert confirm_import(owner,identity,preview,[2,3,4],confirm_qualifications=True).status_code==422
    assert confirm_import(owner,identity,preview,[2,3,4],acknowledge_duplicates=True).status_code==422
    with feature_app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(VolunteerProfile).where(VolunteerProfile.organization_id=='o'))==3
    result=confirm_import(owner,identity,preview,[2,3,4],acknowledge_duplicates=True,confirm_qualifications=True)
    assert result.status_code==200 and result.json['imported']==3
    assert confirm_import(owner,identity,preview,[2,3,4],acknowledge_duplicates=True,confirm_qualifications=True).json==result.json
    with feature_app.app_context():
        profiles=db.session.scalars(db.select(VolunteerProfile).where(VolunteerProfile.id.in_(result.json['volunteer_ids']))).all()
        assert len(profiles)==3 and len({p.id for p in profiles})==3
        assert {p.name for p in profiles}=={'Zoë Rivera, Jr.','Ben Lee','Al Rivera'}
        assert sum(p.email=='shared@example.invalid' for p in profiles)==2
        assert all(p.contact_account_id is None for p in profiles)
        assert next(p for p in profiles if p.name=='Zoë Rivera, Jr.').notes==first['values']['notes']
        assert next(p for p in profiles if p.name=='Zoë Rivera, Jr.').preferred_roles==['Greeter','Driver']
        assert {q.name for q in db.session.scalars(db.select(Qualification))}=={'First Aid','CPR','Food Safety'}
        assert db.session.scalar(db.select(db.func.count()).select_from(VolunteerQualification))==4
        assert db.session.get(ContactAccount,'shared-contact').email=='shared@example.invalid'
        assert db.session.scalar(db.select(db.func.count()).select_from(User))==3
        assert db.session.scalar(db.select(db.func.count()).select_from(ProfileAccess))==0


def test_full_name_suggestion_and_manual_mapping_require_fresh_preview(owner):
    response=write(owner,ROOT+'/imports',encoded_csv(
        'Timestamp,First Name,Last Name,Full Name,E-mail Address,Phone Number,Tell us about yourself\r\n'
        '12/11/2026 09:00:00,Zoë,Rivera,"Rivera, Zoë",zoe@example.invalid,,"Available, weekends\nand holidays"\r\n'
    ))
    assert response.status_code==201,response.json
    uploaded=response.json
    assert uploaded['suggested_mapping']=={'name':3,'email':4,'phone':5}
    path=ROOT+f'/imports/{uploaded["id"]}'
    first=write(owner,path+'/preview',{'mapping':uploaded['suggested_mapping']}).json
    assert first['rows'][0]['values']['name']=='Rivera, Zoë'
    assert first['rows'][0]['values']['notes'] is None
    edited={'first_name':1,'last_name':2,'email':4,'phone':5,'notes':6}
    reviewed=write(owner,path+'/preview',{'mapping':edited})
    assert reviewed.status_code==200,reviewed.json
    assert reviewed.json['rows'][0]['values']['name']=='Zoë Rivera'
    assert reviewed.json['rows'][0]['values']['notes']=='Available, weekends\nand holidays'
    assert confirm_import(owner,uploaded['id'],first,[2]).status_code==409
    assert confirm_import(owner,uploaded['id'],reviewed.json,[2]).status_code==200


@pytest.mark.parametrize('field,header',[('qualifications','Qualifications'),('preferred_roles','Preferred Roles')])
def test_comma_separated_choices_still_enforce_validation_limits(owner,field,header):
    choices=', '.join(f'Choice {i}' for i in range(31))
    uploaded=write(owner,ROOT+'/imports',encoded_csv(f'Full Name,{header}\nPerson,"{choices}"\n')).json
    assert uploaded['suggested_mapping']=={'name':0,field:1}
    preview=write(owner,ROOT+f'/imports/{uploaded["id"]}/preview',{'mapping':uploaded['suggested_mapping']}).json
    assert any('up to 30' in error for error in preview['rows'][0]['errors'])
    assert confirm_import(owner,uploaded['id'],preview,[2],confirm_qualifications=True).status_code==422
