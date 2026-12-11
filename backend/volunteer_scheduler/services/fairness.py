"""Publication-only credit decisions, replayable balances, append-only corrections.

One outcome per volunteer/event prevents request churn and republication farming.
Replaying first-publication order lets later spending adjust when an earlier award
is reversed, without negative balances. All writes hold the organization lock.
"""
from collections import Counter, defaultdict
from ..extensions import db
from ..models import (Organization, CreditOutcome, CreditTransaction, VolunteerRequest,
                      PublishedAssignment, Event, VolunteerProfile)
from .scheduling import validate_assignments, validation_context

EXPLANATION = ('Earn one credit when an eligible event you requested is published without an assignment for you. '
               'An assignment at an eligible requested event spends one available credit. Credits never go below zero. '
               'Credits help choose between feasible schedules after event priority, staffing and requests. '
               'Requests do not guarantee assignments. Revisions, withdrawals and cancellations may correct credits.')


def balances(org):
    return dict(db.session.execute(db.select(CreditOutcome.volunteer_id, db.func.sum(CreditOutcome.applied_delta))
                .where(CreditOutcome.organization_id == org).group_by(CreditOutcome.volunteer_id)).all())


def eligible_request(org, event_id, volunteer_id, role_ids, selection, context, overrides=()):
    """Existence of an atomic applicable placement, independent of the final winners."""
    group = next((g for g in context['groups'] if volunteer_id in context['group_members'][g.id]),None)
    unit = sorted(context['group_members'][group.id]) if group else [volunteer_id]
    if group:
        for decision in overrides:
            if (decision.event_id==event_id and decision.group_id==group.id and decision.revoked_at is None
                    and sorted(decision.member_ids)==unit and volunteer_id in decision.present_volunteer_ids):
                unit=sorted(decision.present_volunteer_ids)
                break
    roles = sorted((r for r in context['roles'].values() if r.event_id == event_id), key=lambda r:r.id)
    options = {}
    for person in unit:
        options[person] = []
        for role in roles:
            if person == volunteer_id and role.id not in role_ids: continue
            a = dict(event_id=event_id, role_id=role.id, volunteer_id=person)
            if not any(i['code'] != 'group_separation' for i in validate_assignments(org, [a], selection, context=context,overrides=overrides)):
                options[person].append(a)
    if not all(options.values()) or len(unit) > 100: return False
    members = sorted(unit, key=lambda v:(len(options[v]), v)); visits = 0
    def search(index, values):
        nonlocal visits
        visits += 1
        if visits > 5000: return False
        if index == len(members): return not validate_assignments(org, values, selection, context=context,overrides=overrides)
        for a in options[members[index]]:
            next_values = values + [a]
            if not any(i['code'] != 'group_separation' for i in validate_assignments(org,next_values,selection,context=context,overrides=overrides)):
                if search(index+1,next_values): return True
        return False
    return search(0, [])


def apply_publication(org, draft, event_ids, assignments):
    if not db.session.get(Organization, org).fairness_enabled:
        # Disabled means no new awards/spending. Changes to previously evaluated
        # assignments still invalidate their old outcomes, preserving audit integrity.
        context=validation_context(org,event_ids)
        from .workflow import decisions
        overrides=decisions(draft)
        assigned={(a['event_id'],a['volunteer_id']) for a in assignments}
        requests=defaultdict(set)
        for r in db.session.scalars(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==org,VolunteerRequest.status=='requested',VolunteerRequest.event_id.in_(event_ids))):
            requests[r.event_id,r.volunteer_id].add(r.role_id)
        for outcome in db.session.scalars(db.select(CreditOutcome).where(CreditOutcome.organization_id==org,CreditOutcome.event_id.in_(event_ids))):
            key=(outcome.event_id,outcome.volunteer_id)
            still_eligible=bool(requests[key]) and eligible_request(org,*key,requests[key],event_ids,context,overrides)
            was_assigned=outcome.outcome=='assigned'
            if not still_eligible or (outcome.outcome!='void' and was_assigned!=(key in assigned)):
                outcome.outcome='void'
        db.session.flush()
        reconcile(org,'Schedule revision while fairness disabled')
        return
    context = validation_context(org, event_ids)
    from .workflow import decisions
    overrides=decisions(draft)
    requests = defaultdict(set)
    for r in db.session.scalars(db.select(VolunteerRequest).where(VolunteerRequest.organization_id==org,
            VolunteerRequest.event_id.in_(event_ids), VolunteerRequest.status=='requested')):
        requests[r.event_id,r.volunteer_id].add(r.role_id)
    assigned = {(a['event_id'],a['volunteer_id']) for a in assignments}
    old = {(r.event_id,r.volunteer_id):r for r in db.session.scalars(db.select(CreditOutcome).where(CreditOutcome.organization_id==org,CreditOutcome.event_id.in_(event_ids)))}
    for key in sorted(requests.keys() | old.keys()):
        event_id, volunteer_id = key
        eligible = bool(requests.get(key)) and eligible_request(org,event_id,volunteer_id,requests[key],event_ids,context,overrides)
        outcome = ('assigned' if key in assigned else 'earned') if eligible else 'void'
        evidence = {'eligible':eligible, 'requested_role_ids':sorted(requests.get(key,())),
                    'reason':'Eligible atomic placement exists against publication inputs and outside commitments.' if eligible else 'An active eligible request was not established within the validation limits.',
                    'input_fingerprint':draft.input_fingerprint,'authorized_group_overrides':[d.id for d in overrides if d.event_id==event_id and volunteer_id in d.present_volunteer_ids]}
        row = old.get(key)
        if row is None:
            row = CreditOutcome(organization_id=org,event_id=event_id,volunteer_id=volunteer_id,applied_delta=0)
            db.session.add(row)
        row.outcome=outcome; row.eligibility=evidence; row.source_draft_id=draft.id
    db.session.flush()
    reconcile(org, 'Published schedule revision' if old else 'Schedule published')


def reconcile(org, reason):
    outcomes = db.session.scalars(db.select(CreditOutcome).where(CreditOutcome.organization_id==org)
                    .order_by(CreditOutcome.created_at,CreditOutcome.event_id,CreditOutcome.id)).all()
    active = {(r.event_id,r.volunteer_id) for r in db.session.scalars(db.select(VolunteerRequest).where(
        VolunteerRequest.organization_id==org,VolunteerRequest.status=='requested'))}
    cancelled = set(db.session.scalars(db.select(Event.id).where(Event.organization_id==org,Event.status=='cancelled')))
    old = Counter(); new = Counter(); changes = defaultdict(list)
    for row in outcomes:
        v=row.volunteer_id; old[v] += row.applied_delta
        valid=(row.event_id,v) in active and row.event_id not in cancelled
        if not valid: row.outcome='void'
        delta=(1 if row.outcome=='earned' else -min(1,new[v]) if row.outcome=='assigned' else 0) if valid else 0
        new[v]+=delta
        if delta != row.applied_delta:
            changes[v].append(row)
            row.applied_delta=delta
    event_names=dict(db.session.execute(db.select(Event.id,Event.name).where(Event.organization_id==org,
        Event.id.in_({r.event_id for records in changes.values() for r in records}))).all()) if changes else {}
    for v, changed in changes.items():
        source=changed[-1]
        descriptions=[]
        for item in changed[:2]:
            explanation=('earned 1 for an eligible requested event without an assignment' if item.applied_delta==1 else
                         'spent 1 on an assigned requested event' if item.applied_delta==-1 else 'previous credit effect removed')
            descriptions.append(f"{event_names.get(item.event_id,'Event')[:80]}: {explanation}")
        detail='; '.join(descriptions)
        if len(changed)>2: detail+=f'; {len(changed)-2} other event decisions corrected'
        db.session.add(CreditTransaction(organization_id=org,volunteer_id=v,event_id=source.event_id,
            source_draft_id=source.source_draft_id,delta=new[v]-old[v],balance_after=new[v],
            reason=f'{reason}. {detail}.'[:500]))


def credit_data(org, volunteer_id=None, *, offset=0):
    query=db.select(VolunteerProfile).where(VolunteerProfile.organization_id==org)
    if volunteer_id: query=query.where(VolunteerProfile.id==volunteer_id)
    people=db.session.scalars(query.order_by(VolunteerProfile.name,VolunteerProfile.id).limit(1000)).all()
    amounts=balances(org)
    ledger=db.select(CreditTransaction).where(CreditTransaction.organization_id==org)
    if volunteer_id: ledger=ledger.where(CreditTransaction.volunteer_id==volunteer_id)
    total=db.session.scalar(db.select(db.func.count()).select_from(ledger.subquery()))
    entries=db.session.scalars(ledger.order_by(CreditTransaction.created_at.desc(),CreditTransaction.id).offset(offset).limit(100)).all()
    event_names=dict(db.session.execute(db.select(Event.id,Event.name).where(Event.organization_id==org,Event.id.in_({t.event_id for t in entries}))).all())
    return {'enabled':db.session.get(Organization,org).fairness_enabled,'explanation':EXPLANATION,
            'balances':[{'volunteer_id':p.id,'name':p.name,'balance':amounts.get(p.id,0)} for p in people],
            'transactions':[{'id':t.id,'volunteer_id':t.volunteer_id,'event_id':t.event_id,'delta':t.delta,
                'balance_after':t.balance_after,'reason':t.reason,'event_name':event_names.get(t.event_id,'Event'),'created_at':t.created_at.isoformat()} for t in entries],
            'page':{'offset':offset,'total':total,'has_more':offset+len(entries)<total}}


def optimization_balances(org,event_ids):
    """Replay only other opportunities published before each event's first publication.

    New events use all existing outcomes. No credit from a proposal is assumed.
    Replaying (rather than subtracting a delta) also undoes dependent spending.
    """
    from ..models import ScheduleDraft,ScheduleDraftEvent
    rows=db.session.scalars(db.select(CreditOutcome).where(CreditOutcome.organization_id==org)
        .order_by(CreditOutcome.created_at,CreditOutcome.event_id,CreditOutcome.id)).all()
    first=dict(db.session.execute(db.select(ScheduleDraftEvent.event_id,db.func.min(ScheduleDraft.published_at))
        .join(ScheduleDraft,db.and_(ScheduleDraft.id==ScheduleDraftEvent.draft_id,ScheduleDraft.organization_id==org))
        .where(ScheduleDraftEvent.organization_id==org,ScheduleDraft.status=='published')
        .group_by(ScheduleDraftEvent.event_id)).all())
    result={}
    for event in event_ids:
        amounts=Counter();cutoff=first.get(event)
        for row in rows:
            # Outcomes are inserted before their draft's published_at is saved.
            # Compare publication timestamps so events in one batch cannot feed
            # each other's regeneration with credits absent from that proposal.
            published_at=first.get(row.event_id,row.created_at)
            if row.event_id==event or (cutoff is not None and published_at>=cutoff):continue
            if row.outcome=='earned':amounts[row.volunteer_id]+=1
            elif row.outcome=='assigned':amounts[row.volunteer_id]-=min(1,amounts[row.volunteer_id])
        result[event]=dict(amounts)
    return result
