"""Transactional workflow snapshots and organization-scoped recipient resolution."""
from uuid import uuid4, uuid5, NAMESPACE_URL

from ..extensions import db
from ..models import (Event, EventRole, VolunteerProfile, PublishedAssignment, SchedulingGroup,
                      SchedulingGroupMember, NotificationContext)
from ..security import APIError
from .notification_templates import invalid, object_payload


def scoped(model, org, identity):
    if not isinstance(identity, str) or len(identity) > 80:
        invalid({'reference': 'Choose an existing record in this organization.'})
    row = db.session.scalar(db.select(model).where(model.organization_id == org, model.id == identity))
    if row is None:
        raise APIError(404, 'not_found', 'Resource not found.')
    return row


def org_rows(model, org):
    return db.session.scalars(db.select(model).where(model.organization_id == org).execution_options(populate_existing=True)).all()


def assignment_values(org, event_ids=None):
    roles = {r.id: r.name for r in org_rows(EventRole, org)}
    return {(a.event_id, a.volunteer_id): roles[a.role_id] for a in org_rows(PublishedAssignment, org)
            if event_ids is None or a.event_id in event_ids}


def context_entries(org, previous, updated, *, changes=False):
    events = {e.id: e for e in org_rows(Event, org)}
    entries = []
    for event_id, volunteer_id in sorted(set(previous) | set(updated)):
        before, after = previous.get((event_id, volunteer_id)), updated.get((event_id, volunteer_id))
        if changes and before == after:
            continue
        e = events[event_id]
        entries.append({'event_id': event_id, 'volunteer_id': volunteer_id, 'event_name': e.name,
                        'event_date': e.date.isoformat(), 'event_time': f'{e.start_time:%H:%M}–{e.end_time:%H:%M} ({e.organization.timezone})',
                        'event_location': e.location, 'assigned_position': after or before,
                        'previous_assignment': before or 'No assignment', 'updated_assignment': after or 'No current assignment'})
    return entries


def publication_contexts(org, draft_id, previous, updated):
    """Called inside publication's existing transaction. Never sends anything."""
    result = []
    for kind, entries in [('assignment_confirmation', context_entries(org, {}, updated)),
                          ('schedule_change', context_entries(org, previous, updated, changes=True) if previous else [])]:
        if not entries:
            continue
        identity = str(uuid5(NAMESPACE_URL, f'notification:{org}:{draft_id}:{kind}'))
        db.session.add(NotificationContext(id=identity, organization_id=org, type=kind,
                                          title=f'{kind.replace("_", " ").title()} · published schedule', entries=entries))
        result.append(identity)
    return result


def cancellation_context(org, event_id):
    previous = assignment_values(org, {event_id})
    if not previous:
        return
    entries = context_entries(org, previous, {}, changes=True)
    event = scoped(Event, org, event_id)
    db.session.add(NotificationContext(id=str(uuid4()), organization_id=org, type='event_cancellation',
                                      title=f'Event cancelled · {event.name}'[:300], entries=entries))


def resolve(org, payload, *, allow_empty=False):
    selection = payload['recipients']
    object_payload(selection, {'volunteer_ids', 'group_ids', 'event_ids', 'role_ids', 'all_active', 'eligible_unassigned', 'exclude_ids', 'context'})
    selected = set()
    for flag in ['all_active', 'eligible_unassigned', 'context']:
        if flag in selection and type(selection[flag]) is not bool:
            invalid({'recipients': 'Recipient options must be true or false.'})
    for key, model in [('volunteer_ids', VolunteerProfile), ('exclude_ids', VolunteerProfile),
                       ('group_ids', SchedulingGroup), ('event_ids', Event), ('role_ids', EventRole)]:
        ids = selection.get(key, [])
        if not isinstance(ids, list) or len(ids) > 500 or any(not isinstance(i, str) for i in ids):
            invalid({'recipients': 'Select at most 500 identifiers per criterion.'})
        for identity in set(ids):
            scoped(model, org, identity)
        if key == 'volunteer_ids':
            selected.update(ids)
    if selection.get('all_active'):
        selected.update(v.id for v in org_rows(VolunteerProfile, org) if v.status == 'active')
    groups = set(selection.get('group_ids', []))
    if any(g.archived_at for g in org_rows(SchedulingGroup, org) if g.id in groups):
        invalid({'recipients': 'Choose active volunteer groups.'})
    selected.update(m.volunteer_id for m in org_rows(SchedulingGroupMember, org) if m.group_id in groups)
    assignments = org_rows(PublishedAssignment, org)
    selected.update(a.volunteer_id for a in assignments if a.event_id in selection.get('event_ids', []) or a.role_id in selection.get('role_ids', []))
    context = scoped(NotificationContext, org, payload['context_id']) if payload.get('context_id') else None
    if selection.get('context'):
        if context is None:
            invalid({'context_id': 'Choose a workflow notification.'})
        selected.update(e['volunteer_id'] for e in context.entries)
    if payload.get('event_id'):
        scoped(Event, org, payload['event_id'])
    if payload.get('role_id'):
        role = scoped(EventRole, org, payload['role_id'])
        if role.event_id != payload.get('event_id'):
            invalid({'role_id': 'Choose a position in the selected event.'})
    if selection.get('eligible_unassigned'):
        if not payload.get('event_id') or not payload.get('role_id'):
            invalid({'event_id': 'Choose an event and position to find eligible replacements.'})
        event = scoped(Event, org, payload['event_id'])
        from ..models.common import utc_now
        if event.status != 'open' or event.utc_interval()[1] <= utc_now():
            invalid({'event_id': 'Choose an upcoming Open event.'})
        from .scheduling import validate_assignments
        values = [{'event_id': a.event_id, 'role_id': a.role_id, 'volunteer_id': a.volunteer_id}
                  for a in assignments if a.event_id == event.id]
        assigned = {a.volunteer_id for a in assignments if a.event_id == event.id}
        for volunteer in org_rows(VolunteerProfile, org):
            if volunteer.id in assigned or volunteer.status != 'active':
                continue
            proposal = {'event_id': event.id, 'role_id': payload['role_id'], 'volunteer_id': volunteer.id}
            # Groups remain coordinator decisions; these are requests, never assignments.
            issues = validate_assignments(org, values + [proposal], [event.id])
            if not any(i['code'] != 'group_separation' for i in issues):
                selected.add(volunteer.id)
    selected.difference_update(selection.get('exclude_ids', []))
    if len(selected) > 500:
        invalid({'recipients': 'Send to at most 500 volunteers per notification.'})
    if not selected and not allow_empty:
        invalid({'recipients': 'Select at least one volunteer. No recipients matched your criteria.'})
    return sorted((scoped(VolunteerProfile, org, identity) for identity in selected), key=lambda v: (v.name.casefold(), v.id)), context


def personalization(org, volunteer, payload, context):
    if context:
        entries = [e for e in context.entries if e['volunteer_id'] == volunteer.id]
        if not entries:
            invalid({'recipients': 'This volunteer is not affected by the selected workflow change.'})
        # Multiple assignments are combined into one personalized message per volunteer/channel.
        return {key: '; '.join(dict.fromkeys(str(e.get(key) or '') for e in entries)) for key in
                ['event_name', 'event_date', 'event_time', 'event_location', 'assigned_position', 'previous_assignment', 'updated_assignment']}
    values = {}
    if payload.get('event_id'):
        e = scoped(Event, org, payload['event_id'])
        values = {'event_name': e.name, 'event_date': e.date.isoformat(), 'event_time': f'{e.start_time:%H:%M}–{e.end_time:%H:%M} ({e.organization.timezone})', 'event_location': e.location}
        positions = assignment_values(org, {e.id})
        values['assigned_position'] = positions.get((e.id, volunteer.id))
        if payload['type'] in {'event_reminder', 'assignment_confirmation'} and not values['assigned_position']:
            invalid({'recipients': 'Assignment confirmations and reminders require current assigned volunteers.'})
        if payload['type'] == 'event_reminder':
            from ..models.common import utc_now
            if e.status != 'open' or e.utc_interval()[1] <= utc_now():
                invalid({'event_id': 'Reminders require an upcoming Open event.'})
        if payload['type'] == 'event_cancellation' and e.status != 'cancelled':
            invalid({'event_id': 'Cancellation messages require a cancelled event.'})
    if payload.get('role_id'):
        values['position_name'] = scoped(EventRole, org, payload['role_id']).name
    return values
