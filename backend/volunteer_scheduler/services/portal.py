"""Explicit delegation and profile-scoped volunteer self-service."""
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from ..extensions import db
from ..models import (User, Organization, OrganizationMembership, ProfileAccess, ProfileAccessDecision,
    VolunteerProfile, VolunteerRequest, Event, EventRole, PublishedAssignment, EventExclusion)
from ..models.common import utc_now
from ..security import APIError
from .authorization import active_membership, require_coordinator
from .scheduling_inputs import lock_inputs
from .idempotency import creation_identity
from .readiness import revision_payload, bump_volunteer, availability_snapshot, update_availability, eligibility_preview
from .workflow import eligible


def profile(org,identity):
    active_membership(org)
    row=db.session.scalar(db.select(VolunteerProfile).join(ProfileAccess,db.and_(ProfileAccess.organization_id==VolunteerProfile.organization_id,ProfileAccess.volunteer_profile_id==VolunteerProfile.id)).where(
        VolunteerProfile.organization_id==org,VolunteerProfile.id==identity,ProfileAccess.user_id==current_user.id).execution_options(populate_existing=True))
    if row is None:raise APIError(404,'not_found','Resource not found.')
    return row


def profiles(org):
    active_membership(org)
    return db.session.scalars(db.select(VolunteerProfile).join(ProfileAccess,db.and_(ProfileAccess.organization_id==VolunteerProfile.organization_id,ProfileAccess.volunteer_profile_id==VolunteerProfile.id)).where(ProfileAccess.organization_id==org,ProfileAccess.user_id==current_user.id).order_by(VolunteerProfile.name,VolunteerProfile.id)).all()


def access_data(org,identity):
    row=db.session.scalar(db.select(VolunteerProfile).where(VolunteerProfile.organization_id==org,VolunteerProfile.id==identity))
    if row is None:raise APIError(404,'not_found','Resource not found.')
    grants=db.session.scalars(db.select(ProfileAccess).where(ProfileAccess.organization_id==org,ProfileAccess.volunteer_profile_id==identity)).all()
    return {'revision':row.revision,'grants':[{'id':v.id,'user_id':v.user_id,'name':db.session.get(User,v.user_id).display_name} for v in grants]}


def change_access(org,identity,actor,payload):
    revision=revision_payload(payload,{'user_id','action'})
    if payload.get('action') not in ('grant','revoke') or not isinstance(payload.get('user_id'),str):
        raise APIError(422,'validation_error','Choose an organization member and grant or revoke.')
    try:
        lock_inputs(org)
        recipient=db.session.scalar(db.select(OrganizationMembership).join(User).where(OrganizationMembership.organization_id==org,OrganizationMembership.user_id==payload['user_id']))
        if recipient is None or (payload['action']=='grant' and (recipient.status!='active' or db.session.get(User,recipient.user_id).status!='active')):
            raise APIError(422,'validation_error','Grant access only to existing active organization members.')
        access_data(org,identity);bump_volunteer(org,identity,revision)
        grant=db.session.scalar(db.select(ProfileAccess).where(ProfileAccess.organization_id==org,ProfileAccess.volunteer_profile_id==identity,ProfileAccess.user_id==recipient.user_id))
        changed=False
        if payload['action']=='grant' and grant is None:
            db.session.add(ProfileAccess(organization_id=org,user_id=recipient.user_id,volunteer_profile_id=identity));changed=True
        if payload['action']=='revoke' and grant is not None:db.session.delete(grant);changed=True
        if changed:db.session.add(ProfileAccessDecision(organization_id=org,user_id=recipient.user_id,actor_id=actor,volunteer_id=identity,action=payload['action']))
        db.session.commit();return access_data(org,identity)
    except Exception:db.session.rollback();raise


def event_data(event):
    return {'id':event.id,'name':event.name,'description':event.description,'date':event.date.isoformat(),
        'start_time':event.start_time.isoformat(),'end_time':event.end_time.isoformat(),'location':event.location}


def request_data(row):
    event=db.session.get(Event,row.event_id);role=db.session.get(EventRole,row.role_id)
    return {'id':row.id,'revision':row.revision,'event':event_data(event),'role':{'id':role.id,'name':role.name},'volunteer_id':row.volunteer_id,'status':row.status,'requested_at':row.created_at.isoformat(),'withdrawn_at':row.withdrawn_at.isoformat() if row.withdrawn_at else None}


def dashboard(org,identity):
    volunteer=profile(org,identity);organization=db.session.get(Organization,org)
    assignments=db.session.scalars(db.select(PublishedAssignment).where(PublishedAssignment.organization_id==org,PublishedAssignment.volunteer_id==identity)).all()
    confirmed=[]
    excluded={frozenset((v.event_id,v.other_event_id)) for v in db.session.scalars(db.select(EventExclusion).where(EventExclusion.organization_id==org))}
    for row in assignments:
        event=db.session.get(Event,row.event_id);role=db.session.get(EventRole,row.role_id)
        if event.utc_interval()[1]<utc_now():continue
        evaluation=eligibility_preview(org,identity,event.id,role.id)
        conflicting=any(other.event_id!=event.id and (frozenset((event.id,other.event_id)) in excluded or (event.date==db.session.get(Event,other.event_id).date and event.start_time<db.session.get(Event,other.event_id).end_time and event.end_time>db.session.get(Event,other.event_id).start_time)) for other in assignments)
        confirmed.append({'event':event_data(event),'role':{'id':role.id,'name':role.name},'status':'confirmed','needs_attention':not evaluation['eligible'] or event.status!='open' or conflicting,'availability':evaluation['availability'],'qualifications':evaluation['qualifications']})
    requests=db.session.scalars(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==org,VolunteerRequest.volunteer_id==identity).order_by(VolunteerRequest.created_at.desc())).all()
    return {'profile':{'id':volunteer.id,'name':volunteer.name,'status':volunteer.status,'revision':volunteer.revision,'email':volunteer.email,'phone':volunteer.phone,'preferred_roles':volunteer.preferred_roles},'organization':{'id':org,'name':organization.name,'timezone':organization.timezone,'email':organization.email,'phone':organization.phone},
        'assignments':confirmed,'requests':[request_data(row) for row in requests[:200]],'requests_has_more':len(requests)>200}


def opportunities(org,identity,args):
    profile(org,identity)
    try:
        offset=int(args.get('offset',0));limit=int(args.get('limit',20))
        if not 0<=offset<=1000000 or not 1<=limit<=50:raise ValueError
    except ValueError:raise APIError(422,'validation_error','Use limit 1–50 and a nonnegative offset.') from None
    query=args.get('q','').strip()
    if len(query)>200:raise APIError(422,'validation_error','Use a search of at most 200 characters.')
    events=sorted([e for e in eligible(org) if query.casefold() in e.name.casefold()],key=lambda e:(e.date,e.start_time,e.id))
    active={(r.event_id,r.role_id) for r in db.session.scalars(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==org,VolunteerRequest.volunteer_id==identity,VolunteerRequest.status=='requested'))}
    assigned=set(db.session.scalars(db.select(PublishedAssignment.event_id).where(PublishedAssignment.organization_id==org,PublishedAssignment.volunteer_id==identity)))
    occupancy=dict(db.session.execute(db.select(PublishedAssignment.role_id,db.func.count()).where(PublishedAssignment.organization_id==org).group_by(PublishedAssignment.role_id)).all())
    result=[]
    for event in events[offset:offset+limit]:
        result.append({**event_data(event),'roles':[{'id':role.id,'name':role.name,'required_count':role.required_count,'open_count':max(0,role.required_count-occupancy.get(role.id,0)),'requested':(event.id,role.id) in active,'confirmed':event.id in assigned,'eligibility':eligibility_preview(org,identity,event.id,role.id)} for role in event.roles]})
    return {'events':result,'page':{'offset':offset,'limit':limit,'has_more':offset+limit<len(events),'total':len(events)}}


def submit_request(org,identity,payload,key):
    if not isinstance(payload,dict) or set(payload)!={'event_id','role_id'} or any(not isinstance(v,str) for v in payload.values()):
        raise APIError(422,'validation_error','Provide event_id and role_id only.')
    key,fingerprint=creation_identity({'volunteer_id':identity,**payload},key,current_user.id)
    try:
        lock_inputs(org);profile(org,identity)
        existing=db.session.scalar(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==org,VolunteerRequest.creation_key==key))
        if existing:
            if existing.creation_fingerprint!=fingerprint:raise APIError(409,'idempotency_conflict','This request key already saved different values.')
            db.session.commit();return existing,False
        if payload['event_id'] not in {event.id for event in eligible(org)}:raise APIError(422,'validation_error','Request an upcoming Open event with staffing roles.')
        report=eligibility_preview(org,identity,payload['event_id'],payload['role_id'])
        if not report['eligible']:raise APIError(422,'not_eligible',report['availability']['reason']+' '+report['qualifications']['reason'])
        assigned=db.session.scalar(db.select(PublishedAssignment.id).where(PublishedAssignment.organization_id==org,PublishedAssignment.event_id==payload['event_id'],PublishedAssignment.volunteer_id==identity))
        if assigned:raise APIError(409,'already_confirmed','You already have a confirmed assignment at this event. Contact the coordinator to change it.')
        occupied=db.session.scalar(db.select(db.func.count()).select_from(PublishedAssignment).where(PublishedAssignment.organization_id==org,PublishedAssignment.role_id==payload['role_id']))
        if occupied>=db.session.get(EventRole,payload['role_id']).required_count:raise APIError(409,'role_filled','This role currently has all positions confirmed. Choose another opportunity.')
        existing=db.session.scalar(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==org,VolunteerRequest.volunteer_id==identity,VolunteerRequest.event_id==payload['event_id'],VolunteerRequest.role_id==payload['role_id'],VolunteerRequest.status=='requested'))
        if existing:raise APIError(409,'request_exists','This profile already requested this role. Review My Requests.')
        row=VolunteerRequest(organization_id=org,volunteer_id=identity,requested_by_user_id=current_user.id,creation_key=key,creation_fingerprint=fingerprint,**payload)
        db.session.add(row);db.session.commit();return row,True
    except IntegrityError:
        db.session.rollback();raise APIError(409,'request_conflict','This request changed. Reload your requests before trying again.') from None
    except Exception:db.session.rollback();raise


def withdraw(org,identity,request_id,payload):
    revision=revision_payload(payload,{'confirm'})
    if payload.get('confirm') is not True:raise APIError(422,'confirmation_required','Confirm withdrawing this request. Confirmed assignments will remain.')
    try:
        lock_inputs(org);profile(org,identity)
        row=db.session.scalar(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==org,VolunteerRequest.volunteer_id==identity,VolunteerRequest.id==request_id).execution_options(populate_existing=True))
        if row is None:raise APIError(404,'not_found','Resource not found.')
        if row.status=='withdrawn' and row.revision in (revision,revision+1):db.session.commit();return row
        if row.revision!=revision:raise APIError(409,'stale_revision','This request changed. Reload before withdrawing.')
        row.status='withdrawn';row.withdrawn_by_user_id=current_user.id;row.withdrawn_at=utc_now()
        db.session.flush()
        from .fairness import reconcile
        reconcile(org,'Request withdrawn')
        db.session.commit();return row
    except Exception:db.session.rollback();raise


def edit_profile(org,identity,payload):
    revision=revision_payload(payload,{'name','email','phone','preferred_roles'})
    from .roster import validate_record
    values=validate_record('volunteers',payload,updating=True)
    try:
        lock_inputs(org);profile(org,identity)
        result=db.session.execute(db.update(VolunteerProfile).where(VolunteerProfile.organization_id==org,
                VolunteerProfile.id==identity,VolunteerProfile.revision==revision).values(**values,revision=revision+1)
                .execution_options(synchronize_session=False))
        if result.rowcount!=1:raise APIError(409,'stale_revision','This profile changed. Reload before saving.')
        db.session.commit();return dashboard(org,identity)
    except Exception:db.session.rollback();raise
