"""Organization-serialized generation, explicit edits, and atomic publication."""
from datetime import datetime
from uuid import UUID, uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo
from ..extensions import db
from ..models import (Organization, Event, EventRole, VolunteerProfile, SchedulingGroupMember, ScheduleDraft,
    ScheduleDraftEvent, ProposedAssignment, PublishedAssignment, GroupSeparationOverride, SchedulingGroup, EventExclusion, VolunteerRequest)
from ..models.common import utc_now
from ..security import APIError
from .scheduling import (lock_inputs, coordinator_actor, get_draft, input_snapshot, fingerprint, draft_is_stale,
    validate_assignments, publication_context, save_proposal, validation_context)
from .readiness import revision_payload
from .optimizer import optimize
from flask import current_app


def rows(model,org):
    return db.session.scalars(db.select(model).where(model.organization_id==org).execution_options(populate_existing=True)).all()


def placements(records):
    return [{key:getattr(row,key) for key in ('event_id','role_id','volunteer_id')} for row in records]


def selected(row):
    return sorted(item.event_id for item in rows(ScheduleDraftEvent,row.organization_id) if item.draft_id==row.id)


def eligible(org):
    now=utc_now().astimezone(ZoneInfo(db.session.get(Organization,org).timezone)).replace(tzinfo=None)
    return [row for row in rows(Event,org) if row.status=='open' and datetime.combine(row.date,row.end_time)>now and row.roles]


def event_data(row):
    return {'id':row.id,'name':row.name,'date':row.date.isoformat(),'start_time':row.start_time.isoformat(),'priority':row.priority,
        'roles':[{'id':role.id,'name':role.name,'required_count':role.required_count} for role in sorted(row.roles,key=lambda role:(role.name.casefold(),role.id))]}


def decisions(row):
    return [item for item in rows(GroupSeparationOverride,row.organization_id) if item.draft_id==row.id and item.stage=='draft' and item.revoked_at is None]


def check(row,revision):
    if type(revision) is not int or not 1<=revision<=2147483646:
        raise APIError(422,'validation_error','Provide the current draft revision.')
    if row.revision!=revision: raise APIError(409,'stale_revision','This schedule changed. Reload before continuing.')
    if row.status!='draft' or draft_is_stale(row): raise APIError(409,'stale_inputs','Inputs changed. Generate a new draft before continuing.')
    if not set(selected(row)) <= {event.id for event in eligible(row.organization_id)}:
        raise APIError(409,'event_finished','A selected event is no longer upcoming and Open.')


def draft_data(row):
    org=row.organization_id;ids=selected(row)
    proposed=[item for item in rows(ProposedAssignment,org) if item.draft_id==row.id]
    values=placements(proposed)
    issues=validate_assignments(org,values,ids,overrides=decisions(row)) if row.status=='draft' else []
    if row.status=='draft' and not set(ids)<={e.id for e in eligible(org)}:
        issues.append({'code':'event_finished','message':'A selected event is no longer upcoming and Open. Regenerate with eligible events.'})
    from ..models import NotificationContext
    from uuid import uuid5, NAMESPACE_URL
    context_ids = [str(uuid5(NAMESPACE_URL, f'notification:{org}:{row.id}:{kind}')) for kind in ['assignment_confirmation', 'schedule_change']]
    contexts = db.session.scalars(db.select(NotificationContext).where(NotificationContext.organization_id == org, NotificationContext.id.in_(context_ids))).all()
    return {'notification_contexts': [{'id': c.id, 'type': c.type, 'title': c.title} for c in contexts],
        'id':row.id,'revision':row.revision,'status':row.status,'stale':draft_is_stale(row),'created_at':row.created_at.isoformat(),
        'optimizer':row.optimizer_metadata,'created_by_user_id':row.created_by_user_id,'published_at':row.published_at.isoformat() if row.published_at else None,
        'reviewed_by_user_id':row.reviewed_by_user_id,'events':[event_data(e) for e in rows(Event,org) if e.id in ids],
        'assignments':[dict(value,id=item.id) for item,value in zip(proposed,values)],'issues':issues,
        'overrides':[{'id':item.id,'event_id':item.event_id,'group_id':item.group_id,'reason':item.reason,'member_ids':item.member_ids,'present_volunteer_ids':item.present_volunteer_ids,'acknowledged_by_user_id':item.acknowledged_by_user_id} for item in decisions(row)],
        'volunteers':[{'id':v.id,'name':v.name,'priority_credits':(row.optimizer_metadata or {}).get('credit_balances',{}).get(v.id,0)} for v in rows(VolunteerProfile,org)]}


def generate_draft(org,actor,payload,key):
    if not isinstance(payload,dict) or payload.keys()-{'event_ids','replace_draft_id','revision','confirm_discard'}:
        raise APIError(422,'validation_error','Provide an event selection and explicit regeneration confirmation.')
    ids=payload.get('event_ids')
    if not isinstance(ids,list) or not 1<=len(ids)<=500 or any(not isinstance(v,str) for v in ids) or len(set(ids))!=len(ids):
        raise APIError(422,'validation_error','Select 1–500 distinct upcoming Open events.')
    if 'replace_draft_id' in payload and not isinstance(payload['replace_draft_id'],str):
        raise APIError(422,'validation_error','Identify the draft to regenerate with its ID.')
    payload={**payload,'event_ids':sorted(ids)}
    try: identity=str(uuid5(NAMESPACE_URL,f'{org}:{actor}:{UUID(key)}'))
    except (ValueError,TypeError,AttributeError): raise APIError(422,'validation_error','Provide a UUID Idempotency-Key.') from None
    try:
        lock_inputs(org);coordinator_actor(org,actor)
        old=db.session.get(ScheduleDraft,identity)
        if old:
            if selected(old)!=sorted(ids) or old.input_snapshot.get('_request')!=payload: raise APIError(409,'idempotency_conflict','This request already generated a different event selection.')
            db.session.commit();return old
        if not set(ids)<={e.id for e in eligible(org)}: raise APIError(422,'validation_error','Select upcoming Open events with staffing roles.')
        if payload.get('replace_draft_id'):
            prior=get_draft(org,payload['replace_draft_id'])
            if payload.get('confirm_discard') is not True: raise APIError(422,'validation_error','Confirm discarding the previous draft adjustments.')
            if type(payload.get('revision')) is not int or prior.revision!=payload.get('revision') or prior.status!='draft': raise APIError(409,'stale_revision','The previous draft changed.')
            prior.status='superseded'
        snapshot=input_snapshot(org)
        signature=fingerprint(snapshot)
        snapshot['_request']=payload
        row=ScheduleDraft(id=identity,organization_id=org,created_by_user_id=actor,input_snapshot=snapshot,input_fingerprint=signature)
        db.session.add(row);db.session.flush()
        for event_id in ids:db.session.add(ScheduleDraftEvent(organization_id=org,draft_id=row.id,event_id=event_id))
        db.session.flush()
        members={}
        for member in rows(SchedulingGroupMember,org):members.setdefault(member.group_id,[]).append(member.volunteer_id)
        retained,_=publication_context(org,ids)
        context=validation_context(org,ids)
        validator=lambda values:validate_assignments(org,values,ids,context=context)
        event_rows=[e for e in eligible(org) if e.id in ids]
        conflicts=[(a.id,b.id) for i,a in enumerate(event_rows) for b in event_rows[i+1:]
                   if (a.date==b.date and a.start_time<b.end_time and b.start_time<a.end_time)
                   or frozenset((a.id,b.id)) in context['exclusions']]
        from .fairness import optimization_balances
        credit_balances=optimization_balances(org,ids) if db.session.get(Organization,org).fairness_enabled else {}
        result,metadata=optimize([event_data(e) for e in event_rows],
            [{'id':v.id,'name':v.name,'preferred_roles':v.preferred_roles} for v in rows(VolunteerProfile,org)],
            [members[g.id] for g in context['groups'] if g.id in members],
            placements(rows(PublishedAssignment,org)),placements(retained),validator,
            requests=placements([r for r in rows(VolunteerRequest,org) if r.status=='requested']),
            credits=credit_balances,conflict_pairs=conflicts,
            seconds=current_app.config['OPTIMIZER_SECONDS'],node_limit=current_app.config['OPTIMIZER_NODES'])
        issues=validator(result)
        if issues: raise APIError(422,'assignment_validation','A feasible proposal could not be generated.',{'assignments':issues})
        metadata['fairness_enabled']=db.session.get(Organization,org).fairness_enabled
        metadata['event_credit_balances']=credit_balances
        from .fairness import balances
        metadata['credit_balances']=balances(org) if db.session.get(Organization,org).fairness_enabled else {}
        db.session.execute(db.update(ScheduleDraft).where(ScheduleDraft.id==row.id).values(optimizer_metadata=metadata).execution_options(synchronize_session=False))
        db.session.expire(row,['optimizer_metadata'])
        for value in result:db.session.add(ProposedAssignment(organization_id=org,draft_id=row.id,**value))
        db.session.commit();return row
    except Exception:db.session.rollback();raise


def adjust(org,identity,actor,payload):
    revision=revision_payload(payload,{'assignments','acknowledge_groups','reason'})
    try:
        lock_inputs(org);coordinator_actor(org,actor);row=get_draft(org,identity);check(row,revision)
        values=payload.get('assignments');ids=selected(row)
        issues=validate_assignments(org,values,ids)
        hard=[issue for issue in issues if issue['code']!='group_separation']
        if hard:raise APIError(422,'assignment_validation','Hard constraints cannot be overridden.',{'assignments':hard})
        # Revoke obsolete decisions before validating replacement proposals. Never revive old rows.
        groups={g.id:g for g in rows(SchedulingGroup,org)}
        membership={}
        for member in rows(SchedulingGroupMember,org):membership.setdefault(member.group_id,[]).append(member.volunteer_id)
        for decision in decisions(row):
            present=sorted(v['volunteer_id'] for v in values if v['event_id']==decision.event_id and v['volunteer_id'] in membership.get(decision.group_id,[]))
            if present!=sorted(decision.present_volunteer_ids):decision.revoked_at=utc_now()
        db.session.flush()
        remaining=validate_assignments(org,values,ids,overrides=decisions(row))
        if remaining:
            reason=payload.get('reason')
            if payload.get('acknowledge_groups') is not True or not isinstance(reason,str) or not reason.strip() or len(reason)>5000:
                raise APIError(422,'group_acknowledgment_required','Confirm the exact group separations and provide a reason.',{'assignments':remaining})
            for issue in remaining:
                gid=issue['group_id'];event_id=issue['event_id'];members=sorted(membership[gid])
                db.session.add(GroupSeparationOverride(organization_id=org,draft_id=identity,event_id=event_id,group_id=gid,stage='draft',group_revision=groups[gid].revision,member_ids=members,present_volunteer_ids=sorted(v['volunteer_id'] for v in values if v['event_id']==event_id and v['volunteer_id'] in members),acknowledged_by_user_id=actor,reason=reason.strip()))
            db.session.flush()
        save_proposal(org,identity,revision,values,actor,commit=False)
        db.session.commit();return get_draft(org,identity)
    except Exception:db.session.rollback();raise


def publish(org,identity,actor,payload):
    revision=revision_payload(payload,{'approve'})
    if payload.get('approve') is not True:raise APIError(422,'approval_required','Explicitly approve publication.')
    try:
        lock_inputs(org);coordinator_actor(org,actor);row=get_draft(org,identity)
        if row.status=='published' and row.revision==revision+1:
            db.session.commit();return row
        check(row,revision);ids=selected(row)
        from .notification_sources import assignment_values, publication_contexts
        previous = assignment_values(org, set(ids))
        values=placements([a for a in rows(ProposedAssignment,org) if a.draft_id==identity])
        issues=validate_assignments(org,values,ids,overrides=decisions(row))
        if issues:raise APIError(422,'assignment_validation','Resolve the blocking conflicts before publication.',{'assignments':issues})
        from .fairness import apply_publication
        apply_publication(org,row,ids,values)
        now=utc_now()
        db.session.execute(db.update(GroupSeparationOverride).where(GroupSeparationOverride.organization_id==org,GroupSeparationOverride.stage=='published',GroupSeparationOverride.event_id.in_(ids),GroupSeparationOverride.revoked_at.is_(None)).values(revoked_at=now))
        db.session.execute(db.delete(PublishedAssignment).where(PublishedAssignment.organization_id==org,PublishedAssignment.event_id.in_(ids)))
        for value in values:db.session.add(PublishedAssignment(organization_id=org,source_draft_id=identity,published_by_user_id=actor,published_at=now,**value))
        for decision in decisions(row):
            db.session.add(GroupSeparationOverride(organization_id=org,draft_id=identity,event_id=decision.event_id,group_id=decision.group_id,stage='published',group_revision=decision.group_revision,member_ids=decision.member_ids,present_volunteer_ids=decision.present_volunteer_ids,acknowledged_by_user_id=decision.acknowledged_by_user_id,acknowledged_at=decision.acknowledged_at,reason=decision.reason))
        row.status='published';row.reviewed_by_user_id=actor;row.reviewed_at=now;row.published_at=now
        db.session.flush()
        publication_contexts(org, identity, previous, assignment_values(org, set(ids)))
        db.session.commit();return row
    except Exception:db.session.rollback();raise
