"""Imported availability is persistent, editable, scoped and atomic."""
from datetime import date,time,timedelta
import pytest
from sqlalchemy import text
from test_final_features import feature_app,owner,password_hash,upload_preview,confirm_import,generated
from volunteer_scheduler.extensions import db
from volunteer_scheduler.models import AvailabilityDay,AvailabilityInterval,VolunteerProfile,Event,ProfileAccess,ImportBatch
from volunteer_scheduler.services.readiness import availability_days,availability_snapshot,update_availability
from volunteer_scheduler.services.evaluation import availability_for
from volunteer_scheduler.services.scheduling import validate_assignments
from volunteer_scheduler.services.workflow import draft_data


@pytest.mark.parametrize('enabled',[True,False])
def test_import_availability_scheduling_boundaries_editing_and_retry(owner,feature_app,enabled):
    identity,preview=upload_preview(owner,'Full Name\nImported Person\n',{'name':0})
    response=confirm_import(owner,identity,preview,[2],initialize_availability=enabled)
    assert response.status_code==200,response.json
    person_id=response.json['volunteer_ids'][0]
    assert confirm_import(owner,identity,preview,[2],initialize_availability=enabled).json==response.json
    assert confirm_import(owner,identity,preview,[2],initialize_availability=not enabled).status_code==409
    with feature_app.app_context():
        person=db.session.get(VolunteerProfile,person_id)
        days=availability_days('o',person_id)
        assert len(days)==(7 if enabled else 0)
        if enabled:
            assert {day.weekday for day in days}==set(range(7))
            assert all(len(day.intervals)==1 and day.intervals[0].start_time==time.min and day.intervals[0].end_time==time.max for day in days)
        event=db.session.get(Event,'e')
        for offset in range(7):
            event.date=date(2099,1,1)+timedelta(days=offset)
            event.start_time=time.min;event.end_time=time.max
            assert availability_for(person,event,days)['available']==enabled
        event.date=date(2099,1,1);db.session.commit()
        assignment={'event_id':'e','role_id':'er','volunteer_id':person_id}
        issues=validate_assignments('o',[assignment],['e'])
        assert bool(issues)==(not enabled)
        if not enabled:
            assert availability_for(person,event,days)['code']=='unknown'
            return
        for other in ['a','b','c']:db.session.get(VolunteerProfile,other).status='inactive'
        db.session.commit()
        proposal=generated(['e'])
        assert draft_data(proposal)['assignments'][0]['volunteer_id']==person_id
        assert availability_days('foreign',person_id)==[]
        # The ordinary coordinator service can replace the imported defaults.
        snapshot=availability_snapshot('o',person_id)
        updated=update_availability('o',person_id,{'revision':snapshot['revision'],'weekly':[]})
        assert updated['weekly']==[]
        assert availability_for(person,event,availability_days('o',person_id))['code']=='unknown'
        db.session.add(ProfileAccess(organization_id='o',user_id='owner',volunteer_profile_id=person_id));db.session.commit()
    # Explicitly linked users retain the existing volunteer editing route.
    from test_final_features import write,ROOT
    snapshot=owner.get(ROOT+f'/portal/profiles/{person_id}/availability').json
    response=write(owner,ROOT+f'/portal/profiles/{person_id}/availability',{'revision':snapshot['revision'],'weekly':[{'weekday':0,'intervals':[{'start_time':'00:00','end_time':'23:59:59.999999'}]}]},'PATCH')
    assert response.status_code==200,response.json


def test_availability_failure_rolls_back_entire_import(owner,feature_app):
    identity,preview=upload_preview(owner,'Name\nFirst Import\nSecond Import\n',{'name':0})
    with feature_app.app_context():
        before_days=db.session.scalar(db.select(db.func.count()).select_from(AvailabilityDay))
        before_intervals=db.session.scalar(db.select(db.func.count()).select_from(AvailabilityInterval))
        db.session.execute(text("CREATE TRIGGER reject_import_availability BEFORE INSERT ON availability_days WHEN NEW.weekday=6 BEGIN SELECT RAISE(ABORT,'test rollback'); END"));db.session.commit()
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError):confirm_import(owner,identity,preview,[2,3],initialize_availability=True)
    with feature_app.app_context():
        assert not db.session.scalars(db.select(VolunteerProfile).where(VolunteerProfile.name.in_(['First Import','Second Import']))).all()
        assert db.session.get(ImportBatch,identity).completed_at is None
        assert db.session.scalar(db.select(db.func.count()).select_from(AvailabilityDay))==before_days
        assert db.session.scalar(db.select(db.func.count()).select_from(AvailabilityInterval))==before_intervals


@pytest.mark.parametrize('value',[None,1,'true'])
def test_availability_option_requires_boolean(owner,value):
    identity,preview=upload_preview(owner,'Name\nPerson\n',{'name':0})
    assert confirm_import(owner,identity,preview,[2],initialize_availability=value).status_code==422
