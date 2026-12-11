"""Scoped final feature APIs using the existing session, CSRF and permission guards."""
from flask import Blueprint, jsonify, request, current_app
from flask_login import current_user
from ..extensions import db, limiter
from ..models import Invitation, Organization, RecoveryCode
from ..models.common import utc_now
from ..security import APIError
from ..services.authorization import require_authenticated, require_coordinator
from ..services.onboarding import issue_codes, reset_password, create_invitation, invitation_data, accept_invitation
from ..services.scheduling_inputs import lock_inputs

bp=Blueprint('features',__name__)


@bp.route('/auth/recovery-codes',methods=['GET','POST'])
@require_authenticated
@limiter.limit('5 per minute;20 per hour',methods=['POST'])
def recovery_codes():
    if request.method=='GET':
        count=db.session.scalar(db.select(db.func.count()).select_from(RecoveryCode).where(RecoveryCode.user_id==current_user.id,RecoveryCode.used_at.is_(None)))
        return jsonify(remaining=count)
    payload=request.get_json(silent=True)
    return jsonify(codes=issue_codes(current_user.id,payload.get('password') if isinstance(payload,dict) else None))


@bp.post('/auth/recover')
@limiter.limit(lambda:current_app.config['RECOVERY_RATE_LIMIT'])
def recover():
    reset_password(request.get_json(silent=True))
    return jsonify(message='Password reset. Sign in with your new password.')


@bp.route('/organizations/<organization_id>/invitations',methods=['GET','POST'])
@require_coordinator
@limiter.limit('20 per minute;200 per hour')
def invitations(organization_id):
    if request.method=='POST':
        row,token=create_invitation(organization_id,current_user.id,request.get_json(silent=True))
        return jsonify(invitation=invitation_data(row),token=token),201
    try:
        offset=int(request.args.get('offset',0))
        if not 0<=offset<=1000000:raise ValueError
    except ValueError:raise APIError(422,'validation_error','Use a nonnegative invitation offset.') from None
    rows=db.session.scalars(db.select(Invitation).where(Invitation.organization_id==organization_id)
         .order_by(Invitation.created_at.desc(),Invitation.id).offset(offset).limit(101)).all()
    return jsonify(invitations=[invitation_data(r) for r in rows[:100]],has_more=len(rows)>100)


@bp.delete('/organizations/<organization_id>/invitations/<invitation_id>')
@require_coordinator
def revoke_invitation(organization_id,invitation_id):
    try:
        lock_inputs(organization_id)
        row=db.session.scalar(db.select(Invitation).where(Invitation.organization_id==organization_id,Invitation.id==invitation_id))
        if row is None: raise APIError(404,'not_found','Resource not found.')
        row.revoked_at=utc_now();db.session.commit();return '',204
    except Exception: db.session.rollback();raise


@bp.post('/invitations/accept')
@require_authenticated
@limiter.limit('10 per minute;60 per hour')
def accept():
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict) or set(payload)!={'token'}: raise APIError(422,'validation_error','Provide your invitation code.')
    row=accept_invitation(current_user.id,payload['token'])
    return jsonify(organization_id=row.organization_id)


@bp.route('/organizations/<organization_id>/fairness',methods=['GET','PATCH'])
@require_coordinator
def fairness(organization_id):
    from ..services.fairness import credit_data
    if request.method=='PATCH':
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or set(payload)!={'enabled','revision'} or type(payload['enabled']) is not bool or type(payload['revision']) is not int:
            raise APIError(422,'validation_error','Provide enabled and the current organization revision.')
        try:
            org=lock_inputs(organization_id)
            if org.revision!=payload['revision']: raise APIError(409,'stale_revision','Organization settings changed. Reload before saving.')
            org.fairness_enabled=payload['enabled'];org.revision+=1
            db.session.commit()
        except Exception:db.session.rollback();raise
    try:
        offset=int(request.args.get('offset',0))
        if not 0<=offset<=1000000:raise ValueError
    except ValueError: raise APIError(422,'validation_error','Use a nonnegative history offset.') from None
    return jsonify(**credit_data(organization_id,offset=offset),revision=db.session.get(Organization,organization_id).revision)


@bp.get('/organizations/<organization_id>/portal/profiles/<profile_id>/fairness')
@require_authenticated
def own_fairness(organization_id,profile_id):
    from ..services.portal import profile
    from ..services.fairness import credit_data
    profile(organization_id,profile_id)
    try:
        offset=int(request.args.get('offset',0))
        if not 0<=offset<=1000000:raise ValueError
    except ValueError:raise APIError(422,'validation_error','Use a nonnegative history offset.') from None
    return jsonify(credit_data(organization_id,profile_id,offset=offset))


@bp.post('/organizations/<organization_id>/imports')
@require_coordinator
@limiter.limit('5 per minute;30 per hour')
def import_upload(organization_id):
    from ..services.importing import upload,FIELDS,suggest_mapping
    row=upload(organization_id,current_user.id,request.get_json(silent=True))
    return jsonify(id=row.id,headers=row.headers,sample=row.records[:5],fields=FIELDS,
                   suggested_mapping=suggest_mapping(row.headers)),201


@bp.post('/organizations/<organization_id>/imports/<batch_id>/preview')
@require_coordinator
@limiter.limit('10 per minute;60 per hour')
def import_preview(organization_id,batch_id):
    from ..services.importing import preview
    row=preview(organization_id,batch_id,request.get_json(silent=True))
    return jsonify(id=row.id,preview_hash=row.preview_hash,rows=row.preview['rows'])


@bp.post('/organizations/<organization_id>/imports/<batch_id>/confirm')
@require_coordinator
@limiter.limit('5 per minute;30 per hour')
def import_confirm(organization_id,batch_id):
    from ..services.importing import confirm
    return jsonify(confirm(organization_id,batch_id,request.get_json(silent=True)))


@bp.get('/organizations/<organization_id>/imports/template.csv')
@require_coordinator
def import_template(organization_id):
    from flask import Response
    return Response('\ufeffFirst name,Last name,Email,Phone,Qualifications,Preferred roles,Notes\r\nAlex,Rivera,alex@example.org,555-0100,First Aid,Greeter,Review qualifications before importing\r\n',
        content_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="volunteer-template.csv"'})


@bp.get('/organizations/<organization_id>/updates')
@require_coordinator
def updates(organization_id):
    from ..models import NotificationContext
    rows=db.session.scalars(db.select(NotificationContext).where(NotificationContext.organization_id==organization_id)
         .order_by(NotificationContext.created_at.desc(),NotificationContext.id).limit(100)).all()
    return jsonify(updates=[{'id':r.id,'title':r.title,'type':r.type,'created_at':r.created_at.isoformat()} for r in rows])
