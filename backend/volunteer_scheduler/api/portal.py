"""Volunteer DTOs expose only granted profiles and published commitments."""
from flask import Blueprint, jsonify, request
from flask_login import current_user
from ..extensions import db
from ..models import OrganizationMembership, User, VolunteerRequest
from ..services.authorization import require_membership, require_coordinator
from ..services import portal
bp=Blueprint('portal',__name__,url_prefix='/organizations/<organization_id>')


@bp.get('/portal/profiles')
@require_membership()
def profiles(organization_id):
    return jsonify(profiles=[{'id':v.id,'name':v.name,'status':v.status} for v in portal.profiles(organization_id)])


@bp.route('/portal/profiles/<profile_id>',methods=['GET','PATCH'])
@require_membership()
def dashboard(organization_id,profile_id):
    return jsonify(portal.edit_profile(organization_id,profile_id,request.get_json(silent=True)) if request.method=='PATCH' else portal.dashboard(organization_id,profile_id))


@bp.get('/portal/profiles/<profile_id>/opportunities')
@require_membership()
def opportunities(organization_id,profile_id):
    return jsonify(portal.opportunities(organization_id,profile_id,request.args))


@bp.route('/portal/profiles/<profile_id>/requests',methods=['GET','POST'])
@require_membership()
def submit(organization_id,profile_id):
    if request.method=='GET':
        portal.profile(organization_id,profile_id)
        try:
            offset=int(request.args.get('offset',0))
            if not 0<=offset<=1000000:raise ValueError
        except ValueError:
            from ..security import APIError
            raise APIError(422,'validation_error','Use a nonnegative offset.') from None
        records=db.session.scalars(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==organization_id,VolunteerRequest.volunteer_id==profile_id).order_by(VolunteerRequest.created_at.desc(),VolunteerRequest.id).offset(offset).limit(51)).all()
        return jsonify(requests=[portal.request_data(r) for r in records[:50]],has_more=len(records)>50)
    row,created=portal.submit_request(organization_id,profile_id,request.get_json(silent=True),request.headers.get('Idempotency-Key'))
    return jsonify(request=portal.request_data(row)),201 if created else 200


@bp.patch('/portal/profiles/<profile_id>/requests/<request_id>')
@require_membership()
def withdraw(organization_id,profile_id,request_id):
    return jsonify(request=portal.request_data(portal.withdraw(organization_id,profile_id,request_id,request.get_json(silent=True))))


@bp.route('/portal/profiles/<profile_id>/availability',methods=['GET','PATCH'])
@require_membership()
def availability(organization_id,profile_id):
    if request.method=='GET':
        portal.profile(organization_id,profile_id)
        return jsonify(portal.availability_snapshot(organization_id,profile_id))
    try:
        portal.lock_inputs(organization_id);portal.profile(organization_id,profile_id)
        return jsonify(portal.update_availability(organization_id,profile_id,request.get_json(silent=True)))
    except Exception:db.session.rollback();raise


@bp.route('/volunteers/<profile_id>/access',methods=['GET','PATCH'])
@require_coordinator
def access(organization_id,profile_id):
    return jsonify(portal.access_data(organization_id,profile_id) if request.method=='GET' else portal.change_access(organization_id,profile_id,current_user.id,request.get_json(silent=True)))


@bp.get('/access-members')
@require_coordinator
def members(organization_id):
    try:
        offset=int(request.args.get('offset',0))
        if not 0<=offset<=1000000:raise ValueError
    except ValueError:
        from ..security import APIError
        raise APIError(422,'validation_error','Use a nonnegative offset.') from None
    query=db.select(User).join(OrganizationMembership).where(OrganizationMembership.organization_id==organization_id,OrganizationMembership.status=='active',User.status=='active').order_by(User.display_name,User.id)
    records=db.session.scalars(query.offset(offset).limit(50)).all()
    total=db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    return jsonify(members=[{'id':v.id,'name':v.display_name,'email':v.email} for v in records],has_more=offset+len(records)<total)


@bp.get('/events/<event_id>/requests')
@require_coordinator
def event_requests(organization_id,event_id):
    from ..services.events import get_event
    from ..models import VolunteerProfile
    get_event(organization_id,event_id)
    records=db.session.scalars(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==organization_id,VolunteerRequest.event_id==event_id).order_by(VolunteerRequest.created_at.desc())).all()
    return jsonify(requests=[{**portal.request_data(row),'volunteer_name':db.session.get(VolunteerProfile,row.volunteer_id).name} for row in records])
