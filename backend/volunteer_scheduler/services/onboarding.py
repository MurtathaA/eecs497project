"""High-entropy bearer invitations and single-use password recovery, without delivery."""
import secrets
from datetime import timedelta
from ..extensions import db
from ..models import (User, RecoveryCode, Invitation, VolunteerProfile, ProfileAccess,
                      OrganizationMembership, ProfileAccessDecision)
from ..models.common import utc_now
from ..security import APIError
from .authentication import token_digest, verify_credentials
from .scheduling_inputs import lock_inputs
from .scheduling import coordinator_actor


def issue_codes(user_id, password):
    user=db.session.get(User,user_id)
    if not isinstance(password,str) or len(password)>128 or verify_credentials(user.email,password) is None:
        raise APIError(401,'invalid_credentials','Confirm your current password to generate recovery codes.')
    try:
        # Serialize regeneration and recovery on the same account on both databases.
        db.session.execute(db.update(User).where(User.id==user_id).values(updated_at=User.updated_at))
        db.session.refresh(user)
        if verify_credentials(user.email,password) is None:
            raise APIError(401,'invalid_credentials','Confirm your current password to generate recovery codes.')
        db.session.execute(db.delete(RecoveryCode).where(RecoveryCode.user_id==user_id))
        codes=['-'.join([secrets.token_hex(4) for _ in range(4)]) for _ in range(8)]
        for code in codes: db.session.add(RecoveryCode(user_id=user_id,code_hash=token_digest(code)))
        db.session.commit(); return codes
    except Exception: db.session.rollback(); raise


def reset_password(payload):
    invalid=APIError(400,'recovery_failed','Unable to reset the password. Check your email, recovery code and new password (12–128 characters).')
    if not isinstance(payload,dict) or set(payload)!={'email','code','password','password_confirmation'}:
        raise invalid
    if any(not isinstance(v,str) for v in payload.values()) or len(payload['email'])>320 or len(payload['code'])>100 or not 12<=len(payload['password'])<=128 or payload['password']!=payload['password_confirmation']:
        raise invalid
    try:
        user=db.session.scalar(db.select(User).where(User.email==payload['email'].strip().lower()))
        if user is None or not user.is_active: raise invalid
        db.session.execute(db.update(User).where(User.id==user.id).values(updated_at=User.updated_at))
        result=db.session.execute(db.update(RecoveryCode).where(RecoveryCode.user_id==user.id,
            RecoveryCode.code_hash==token_digest(payload['code'].strip().lower()),RecoveryCode.used_at.is_(None)).values(used_at=utc_now()))
        if result.rowcount!=1: raise invalid
        db.session.refresh(user)
        if not user.is_active: raise invalid
        user.set_password(payload['password'])  # Existing hook revokes every authenticated session.
        db.session.commit()
    except Exception: db.session.rollback(); raise


def invitation_data(row):
    return {'id':row.id,'label':row.label,'profile_ids':row.profile_ids,'expires_at':row.expires_at.isoformat(),
            'status':'revoked' if row.revoked_at else 'accepted' if row.accepted_at else 'expired' if row.expires_at<=utc_now() else 'outstanding'}


def create_invitation(org,actor,payload):
    if not isinstance(payload,dict) or payload.keys()-{'label','profile_ids','expires_days'}:
        raise APIError(422,'validation_error','Provide a label and optional existing profiles.')
    label=payload.get('label','Volunteer invitation'); ids=payload.get('profile_ids',[]); days=payload.get('expires_days',7)
    if not isinstance(label,str) or not label.strip() or len(label)>200 or not isinstance(ids,list) or len(ids)>20 or any(not isinstance(v,str) for v in ids) or len(set(ids))!=len(ids) or type(days) is not int or not 1<=days<=30:
        raise APIError(422,'validation_error','Use a label, up to 20 distinct profiles, and 1–30 days.')
    try:
        lock_inputs(org); coordinator_actor(org,actor)
        found=set(db.session.scalars(db.select(VolunteerProfile.id).where(VolunteerProfile.organization_id==org,VolunteerProfile.id.in_(ids))))
        if found!=set(ids): raise APIError(404,'not_found','Resource not found.')
        token=secrets.token_urlsafe(32)
        row=Invitation(organization_id=org,created_by_user_id=actor,token_hash=token_digest(token),label=label.strip(),profile_ids=sorted(ids),expires_at=utc_now()+timedelta(days=days))
        db.session.add(row); db.session.commit()
        return row,token
    except Exception: db.session.rollback(); raise


def accept_invitation(user_id,token):
    invalid=APIError(400,'invitation_unavailable','This invitation is invalid, expired, revoked or already used. Ask your coordinator for a new invitation.')
    if not isinstance(token,str) or not 20<=len(token)<=100: raise invalid
    try:
        row=db.session.scalar(db.select(Invitation).where(Invitation.token_hash==token_digest(token)))
        if row is None: raise invalid
        lock_inputs(row.organization_id)
        db.session.refresh(row)
        if row.accepted_by_user_id==user_id and not row.revoked_at:
            db.session.commit(); return row
        try: coordinator_actor(row.organization_id,row.created_by_user_id)
        except APIError: raise invalid from None
        now=utc_now()
        result=db.session.execute(db.update(Invitation).where(Invitation.id==row.id,Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),Invitation.expires_at>now).values(accepted_at=now,accepted_by_user_id=user_id))
        if result.rowcount!=1: raise invalid
        member=db.session.scalar(db.select(OrganizationMembership).where(OrganizationMembership.organization_id==row.organization_id,OrganizationMembership.user_id==user_id))
        if member and member.status!='active': raise invalid
        if member is None:
            db.session.add(OrganizationMembership(organization_id=row.organization_id,user_id=user_id,role='volunteer',status='active'))
            db.session.flush()
        ids=list(row.profile_ids)
        if not ids:
            user=db.session.get(User,user_id)
            volunteer=VolunteerProfile(organization_id=row.organization_id,name=user.display_name,email=user.email,email_notifications=False,sms_notifications=False)
            db.session.add(volunteer); db.session.flush(); ids=[volunteer.id]
        for identity in ids:
            profile=db.session.scalar(db.select(VolunteerProfile).where(VolunteerProfile.organization_id==row.organization_id,VolunteerProfile.id==identity))
            if profile is None: raise invalid
            granted=db.session.scalar(db.select(ProfileAccess.id).where(ProfileAccess.user_id==user_id,ProfileAccess.volunteer_profile_id==identity))
            if granted is None:
                db.session.add(ProfileAccess(organization_id=row.organization_id,user_id=user_id,volunteer_profile_id=identity))
                db.session.add(ProfileAccessDecision(organization_id=row.organization_id,user_id=user_id,actor_id=row.created_by_user_id,volunteer_id=identity,action='grant'))
        db.session.commit(); return row
    except Exception: db.session.rollback(); raise
