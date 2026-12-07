"""Validated drafts, review snapshots, durable outbox and safe delivery transitions."""
import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from uuid import UUID, uuid5, NAMESPACE_URL

from ..extensions import db
from ..models import (Notification, NotificationDelivery, NotificationAttempt, NotificationAction,
                      NotificationSettings, NotificationTemplate, NotificationContext,
                      Organization, VolunteerProfile, User)
from ..models.common import utc_now
from ..security import APIError
from .idempotency import creation_identity
from .scheduling_inputs import lock_inputs
from .scheduling import coordinator_actor
from .notification_templates import TYPES, builtin_templates, validate_content, render, invalid, object_payload, text
from .notification_sources import resolve, personalization, scoped, assignment_values
from .notification_delivery import capabilities, valid_email, PHONE, deliver

DEFAULT_SETTINGS = {'default_channel': 'email', 'offer_publication': True, 'offer_changes': True,
                    'offer_cancellation': True, 'default_templates': {}}
PAYLOAD_FIELDS = {'type', 'subject', 'message', 'channels', 'recipients', 'event_id', 'role_id', 'context_id'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


def check_revision(row, value):
    if type(value) is not int or value < 1:
        invalid({'revision': 'Provide the current revision.'})
    if row.revision != value:
        raise APIError(409, 'stale_revision', 'This record changed. Reload it before saving or sending.')


def settings(org):
    row = db.session.get(NotificationSettings, org)
    return {'revision': row.revision if row else 0, **DEFAULT_SETTINGS, **(row.preferences if row else {})}


def template_data(row):
    return {key: getattr(row, key) for key in ['id', 'name', 'type', 'subject', 'message', 'revision']}


def save_template(org, actor, payload, identity=None):
    object_payload(payload, {'name', 'type', 'subject', 'message', 'revision'})
    if not isinstance(payload.get('type'), str) or payload['type'] not in TYPES:
        invalid({'type': 'Choose a supported notification type.'})
    name = text(payload.get('name'), 'name', 200)
    subject, message = validate_content(payload.get('subject'), payload.get('message'))
    try:
        lock_inputs(org); coordinator_actor(org, actor)
        row = scoped(NotificationTemplate, org, identity) if identity else NotificationTemplate(organization_id=org)
        if identity:
            check_revision(row, payload.get('revision'))
            row.revision += 1
        row.name, row.type, row.subject, row.message = name, payload['type'], subject, message
        db.session.add(row); db.session.commit()
        return row
    except Exception:
        db.session.rollback(); raise


def save_settings(org, actor, payload):
    object_payload(payload, set(DEFAULT_SETTINGS) | {'revision'})
    values = {**DEFAULT_SETTINGS, **{key: value for key, value in payload.items() if key != 'revision'}}
    if not isinstance(values['default_channel'], str) or values['default_channel'] not in {'email', 'sms', 'both'}:
        invalid({'default_channel': 'Choose email, sms, or both.'})
    for key in ['offer_publication', 'offer_changes', 'offer_cancellation']:
        if type(values[key]) is not bool:
            invalid({key: 'Choose true or false.'})
    if not isinstance(values['default_templates'], dict) or values['default_templates'].keys() - TYPES.keys():
        invalid({'default_templates': 'Choose defaults for supported notification types.'})
    builtins = {t['id']: t for t in builtin_templates()}
    try:
        lock_inputs(org); coordinator_actor(org, actor)
        for kind, identity in values['default_templates'].items():
            template = builtins.get(identity) if isinstance(identity, str) else None
            if not template:
                template = template_data(scoped(NotificationTemplate, org, identity))
            if template['type'] != kind:
                invalid({'default_templates': 'Choose a template of the same notification type.'})
        row = db.session.get(NotificationSettings, org)
        if row:
            if payload.get('revision') == 0:
                raise APIError(409, 'stale_revision', 'Reload notification settings before saving.')
            check_revision(row, payload.get('revision')); row.revision += 1
        elif payload.get('revision') != 0 or type(payload.get('revision')) is not int:
            raise APIError(409, 'stale_revision', 'Reload notification settings.')
        else:
            row = NotificationSettings(organization_id=org, revision=1)
        row.preferences = values
        db.session.add(row); db.session.commit()
        return settings(org)
    except Exception:
        db.session.rollback(); raise


def validate_payload(payload):
    object_payload(payload, PAYLOAD_FIELDS)
    if not isinstance(payload.get('type'), str) or payload['type'] not in TYPES:
        invalid({'type': 'Choose a supported notification type.'})
    subject, message = validate_content(payload.get('subject'), payload.get('message'))
    channels = payload.get('channels')
    if not isinstance(channels, list) or not channels or any(c not in ['email', 'sms'] for c in channels) or len(channels) != len(set(channels)):
        invalid({'channels': 'Select email, SMS, or both.'})
    if not isinstance(payload.get('recipients'), dict):
        invalid({'recipients': 'Choose recipient criteria.'})
    for key in ['event_id', 'role_id', 'context_id']:
        if payload.get(key) is not None and (not isinstance(payload[key], str) or len(payload[key]) > 36):
            invalid({key: 'Choose a valid record.'})
    return {**payload, 'subject': subject, 'message': message, 'channels': sorted(channels)}


def recipient_problem(volunteer, channel):
    if volunteer.status != 'active':
        return 'Inactive volunteer.'
    if not getattr(volunteer, f'{channel}_notifications'):
        return 'Email is opted out.' if channel == 'email' else 'SMS consent has not been granted or was withdrawn.'
    destination = volunteer.email if channel == 'email' else volunteer.phone
    if not destination:
        return f'Missing {"email address" if channel == "email" else "phone number"} on the volunteer profile.'
    if not (valid_email(destination) if channel == 'email' else PHONE.fullmatch(destination)):
        return 'Invalid email address.' if channel == 'email' else 'Use an international phone number, such as +15550100100.'
    return None


def check_context(org, payload, context):
    if context:
        if context.type != payload['type']:
            invalid({'context_id': 'Use the notification type associated with this workflow.'})
        if context.type in {'assignment_confirmation', 'schedule_change'}:
            current = assignment_values(org)
            if any((current.get((e['event_id'], e['volunteer_id'])) or 'No current assignment') != e['updated_assignment'] for e in context.entries):
                raise APIError(409, 'stale_context', 'Assignments changed again. Use the latest workflow notification.')
        if context.type == 'event_cancellation':
            from ..models import Event
            if any(scoped(Event, org, e['event_id']).status != 'cancelled' for e in context.entries):
                raise APIError(409, 'stale_context', 'This event is no longer cancelled.')


def preview(org, actor, payload):
    payload = validate_payload(payload)
    volunteers, context = resolve(org, payload)
    check_context(org, payload, context)
    organization = db.session.get(Organization, org)
    coordinator = db.session.get(User, actor)
    providers = capabilities()
    recipients = []
    for volunteer in volunteers:
        values = {**personalization(org, volunteer, payload, context), 'volunteer_name': volunteer.name,
                  'organization_name': organization.name, 'coordinator_name': coordinator.display_name}
        subject, message = render(payload['subject'], values), render(payload['message'], values)
        if len(subject) > 500 or any(ord(c) < 32 or ord(c) == 127 for c in subject):
            invalid({'subject': 'Personalized subjects must fit 500 characters and contain no line breaks.'})
        if len(message) > 16000 or ('sms' in payload['channels'] and len(message) > 1600):
            invalid({'message': 'Use at most 1,600 personalized characters for SMS, or 16,000 for email.'})
        for channel in payload['channels']:
            problem = recipient_problem(volunteer, channel)
            recipients.append({'volunteer_id': volunteer.id, 'volunteer_name': volunteer.name, 'channel': channel,
                               'destination': volunteer.email if channel == 'email' else volunteer.phone,
                               'subject': subject, 'message': message, 'mode': providers[channel]['mode'],
                               'problem': problem, 'status': 'blocked' if problem else 'pending'})
    token = digest({'payload': payload, 'recipients': recipients, 'actor': actor})
    return {'recipients': recipients, 'recipient_count': len(volunteers), 'delivery_count': len(recipients),
            'blocked_count': sum(bool(r['problem']) for r in recipients), 'preview_token': token}


def save_draft(org, actor, payload, key=None, identity=None):
    revision = payload.get('revision') if isinstance(payload, dict) else None
    if isinstance(payload, dict):
        payload = {k: v for k, v in payload.items() if k != 'revision'}
    values = validate_payload(payload)
    # Resolve and validate references even when an incomplete draft cannot yet render.
    _, context = resolve(org, values, allow_empty=True)
    if not identity:
        key, fingerprint = creation_identity(values, key)
    try:
        lock_inputs(org); coordinator_actor(org, actor)
        if identity:
            row = scoped(Notification, org, identity)
            check_revision(row, revision)
            if row.status != 'draft':
                raise APIError(409, 'notification_locked', 'Only unsent drafts can be edited.')
            row.revision += 1
        else:
            row = db.session.scalar(db.select(Notification).where(Notification.organization_id == org, Notification.creation_key == key))
            if row:
                if row.creation_fingerprint != fingerprint:
                    raise APIError(409, 'idempotency_conflict', 'This request already saved a different draft.')
                db.session.commit(); return row
            row = Notification(organization_id=org, created_by_user_id=actor, creation_key=key, creation_fingerprint=fingerprint)
        row.payload, row.type, row.subject = values, values['type'], values['subject']
        row.related_event_ids = sorted(set(([values['event_id']] if values.get('event_id') else [])
            + values['recipients'].get('event_ids', []) + ([e['event_id'] for e in context.entries] if context else [])))
        db.session.add(row); db.session.commit()
        return row
    except Exception:
        db.session.rollback(); raise


def deliveries(org, identity):
    return db.session.scalars(db.select(NotificationDelivery).where(NotificationDelivery.organization_id == org,
        NotificationDelivery.notification_id == identity).order_by(NotificationDelivery.volunteer_name, NotificationDelivery.channel).execution_options(populate_existing=True)).all()


def aggregate_status(rows):
    statuses = {r.status for r in rows}
    if not statuses:
        return 'failed'
    if 'sending' in statuses:
        return 'sending'
    if 'pending' in statuses:
        return 'pending'
    if 'uncertain' in statuses:
        return 'uncertain'
    failures = statuses & {'failed', 'blocked'}
    if failures:
        return 'partially_failed' if statuses & {'accepted', 'delivered', 'simulated'} else 'failed'
    if statuses == {'simulated'}:
        return 'simulated'
    if statuses == {'delivered'}:
        return 'delivered'
    if statuses == {'cancelled'}:
        return 'cancelled'
    return 'accepted'


def refresh(org, identity):
    row = scoped(Notification, org, identity)
    if row.status != 'draft':
        row.status = aggregate_status(deliveries(org, identity))
    return row


def authorize(org, actor, identity, payload, key, retry=False):
    object_payload(payload, {'revision', 'confirm', 'preview_token'})
    if payload.get('confirm') is not True:
        invalid({'confirm': 'Explicitly confirm this notification.'})
    try:
        action_id = str(uuid5(NAMESPACE_URL, f'notification-action:{org}:{identity}:{UUID(key)}'))
    except (ValueError, TypeError, AttributeError):
        invalid({'idempotency_key': 'Provide a UUID Idempotency-Key.'})
    fingerprint = digest({'retry': retry, 'payload': payload, 'actor': actor})
    try:
        lock_inputs(org); coordinator_actor(org, actor)
        row = scoped(Notification, org, identity)
        action = db.session.get(NotificationAction, action_id)
        if action:
            if action.fingerprint != fingerprint:
                raise APIError(409, 'idempotency_conflict', 'This confirmation key was already used for another action.')
            db.session.commit(); return row
        check_revision(row, payload.get('revision'))
        if retry:
            if row.status == 'draft':
                invalid({'status': 'Send the draft before retrying failures.'})
            for delivery in deliveries(org, identity):
                if delivery.status != 'failed':
                    continue
                volunteer = scoped(VolunteerProfile, org, delivery.volunteer_id)
                problem = recipient_problem(volunteer, delivery.channel)
                destination = volunteer.email if delivery.channel == 'email' else volunteer.phone
                if problem or destination != delivery.destination:
                    delivery.status = 'blocked'; delivery.detail = problem or 'Contact address changed. Compose a new notification.'
                else:
                    delivery.status = 'pending'; delivery.detail = None
                    delivery.completed_at, delivery.provider_id = None, None
        else:
            if row.status != 'draft':
                raise APIError(409, 'notification_locked', 'This notification was already authorized. Open its delivery details.')
            reviewed = preview(org, actor, row.payload)
            if not isinstance(payload.get('preview_token'), str) or payload['preview_token'] != reviewed['preview_token']:
                raise APIError(409, 'preview_changed', 'Recipients, preferences, message, or delivery mode changed. Preview again before sending.')
            for recipient in reviewed['recipients']:
                values = {k: v for k, v in recipient.items() if k != 'problem'}
                db.session.add(NotificationDelivery(organization_id=org, notification_id=identity, detail=recipient['problem'],
                    completed_at=utc_now() if recipient['problem'] else None, **values))
            row.authorized_by_user_id, row.authorized_at = actor, utc_now()
            row.status = 'pending'
        row.revision += 1
        db.session.add(NotificationAction(id=action_id, organization_id=org, notification_id=identity, fingerprint=fingerprint))
        db.session.flush(); refresh(org, identity); db.session.commit()
        return row
    except Exception:
        db.session.rollback(); raise


def process_pending(org, identity, limit=3):
    """Claim before network I/O, never reclaim ambiguous sends or resend successes."""
    for _ in range(limit):
        try:
            lock_inputs(org)
            row = scoped(Notification, org, identity)
            if not row.authorized_at or row.status in {'draft', 'cancelled'}:
                db.session.rollback(); break
            # Revoked coordinators cannot leave queued work sending indefinitely.
            try:
                coordinator_actor(org, row.authorized_by_user_id)
            except APIError:
                for item in deliveries(org, identity):
                    if item.status == 'pending':
                        item.status, item.detail = 'blocked', 'The authorizing coordinator no longer has access.'
                        item.completed_at = utc_now()
                db.session.flush(); refresh(org, identity); db.session.commit(); break
            delivery = db.session.scalar(db.select(NotificationDelivery).where(NotificationDelivery.organization_id == org,
                NotificationDelivery.notification_id == identity, NotificationDelivery.status == 'pending').order_by(NotificationDelivery.id).limit(1))
            if delivery is None:
                db.session.commit(); break
            volunteer = scoped(VolunteerProfile, org, delivery.volunteer_id)
            problem = recipient_problem(volunteer, delivery.channel)
            destination = volunteer.email if delivery.channel == 'email' else volunteer.phone
            if not problem:
                try:
                    context = scoped(NotificationContext, org, row.payload['context_id']) if row.payload.get('context_id') else None
                    check_context(org, row.payload, context)
                    values = {**personalization(org, volunteer, row.payload, context), 'volunteer_name': volunteer.name,
                              'organization_name': db.session.get(Organization, org).name,
                              'coordinator_name': db.session.get(User, row.authorized_by_user_id).display_name}
                    if render(row.payload['subject'], values) != delivery.subject or render(row.payload['message'], values) != delivery.message:
                        problem = 'Personalized message details changed after confirmation. Compose and review a new notification.'
                except APIError:
                    problem = 'Workflow data changed after confirmation. Compose and review a new notification.'
            if problem or destination != delivery.destination:
                delivery.status, delivery.detail = 'blocked', problem or 'Contact address changed after confirmation.'
                delivery.completed_at = utc_now()
                db.session.flush(); refresh(org, identity); db.session.commit(); continue
            delivery.status, delivery.claimed_at = 'sending', utc_now()
            attempt = NotificationAttempt(organization_id=org, delivery_id=delivery.id, status='sending')
            db.session.add(attempt); db.session.flush()
            attempt_id, delivery_id = attempt.id, delivery.id
            from types import SimpleNamespace
            envelope = SimpleNamespace(**{k: getattr(delivery, k) for k in ['id', 'channel', 'mode', 'destination', 'subject', 'message']})
            row.status = 'sending'
            db.session.commit()
            # No transaction/organization lock spans external network operations.
            outcome = deliver(envelope)
            lock_inputs(org)
            delivery = scoped(NotificationDelivery, org, delivery_id)
            attempt = db.session.get(NotificationAttempt, attempt_id)
            for item in [delivery, attempt]:
                item.status, item.detail, item.provider_id, item.completed_at = outcome['status'], outcome['detail'], outcome['provider_id'], utc_now()
            if outcome['status'] == 'blocked' and delivery.channel == 'sms':
                scoped(VolunteerProfile, org, delivery.volunteer_id).sms_notifications = False
            db.session.flush(); refresh(org, identity); db.session.commit()
        except Exception:
            db.session.rollback()
            # An interrupted claim remains Sending. It is never automatically retried.
            raise
    return scoped(Notification, org, identity)


def recover_interrupted(org, identity):
    """Expose old interrupted attempts as uncertain, without any resend."""
    lock_inputs(org)
    changed = False
    for delivery in deliveries(org, identity):
        if delivery.status == 'sending' and delivery.claimed_at < utc_now() - timedelta(minutes=5):
            delivery.status, delivery.detail = 'uncertain', 'Processing was interrupted. Check provider records; this delivery will not be retried.'
            delivery.completed_at = utc_now()
            for attempt in db.session.scalars(db.select(NotificationAttempt).where(NotificationAttempt.delivery_id == delivery.id, NotificationAttempt.status == 'sending')):
                attempt.status, attempt.detail, attempt.completed_at = delivery.status, delivery.detail, utc_now()
            changed = True
    if changed:
        db.session.flush(); refresh(org, identity)
    db.session.commit()


def detail(org, identity):
    row = scoped(Notification, org, identity)
    result = {key: getattr(row, key) for key in ['id', 'type', 'subject', 'status', 'revision', 'payload']}
    result.update(created_at=row.created_at.isoformat(), authorized_at=row.authorized_at.isoformat() if row.authorized_at else None)
    rows = deliveries(org, identity)
    result['recipients'] = []
    for delivery in rows:
        item = {key: getattr(delivery, key) for key in ['id', 'volunteer_id', 'volunteer_name', 'channel', 'destination', 'subject', 'message', 'mode', 'status', 'detail', 'provider_id']}
        item['completed_at'] = delivery.completed_at.isoformat() if delivery.completed_at else None
        item['attempts'] = [{**{k: getattr(a, k) for k in ['status', 'detail', 'provider_id']},
                             'created_at': a.created_at.isoformat(), 'completed_at': a.completed_at.isoformat() if a.completed_at else None}
                            for a in db.session.scalars(db.select(NotificationAttempt).where(NotificationAttempt.organization_id == org, NotificationAttempt.delivery_id == delivery.id).order_by(NotificationAttempt.created_at))]
        result['recipients'].append(item)
    result['recipient_count'] = len({r.volunteer_id for r in rows})
    result['delivery_counts'] = dict(Counter(r.status for r in rows))
    return result


def history(org, args):
    query = db.select(Notification).where(Notification.organization_id == org)
    q = args.get('q', '').strip()
    if len(q) > 200:
        invalid({'q': 'Use at most 200 characters.'})
    if q:
        query = query.where(Notification.subject.icontains(q, autoescape=True))
    for field, allowed in [('type', set(TYPES)), ('status', {'draft','pending','sending','accepted','delivered','partially_failed','failed','simulated','cancelled','uncertain'})]:
        value = args.get(field, '')
        if value:
            if value not in allowed:
                invalid({field: 'Choose a supported filter.'})
            query = query.where(getattr(Notification, field) == value)
    for field in ['event_id', 'channel']:
        value = args.get(field)
        if value:
            if field == 'channel' and value not in {'email', 'sms'}:
                invalid({field: 'Choose email or sms.'})
            if field == 'event_id':
                from ..models import Event
                scoped(Event, org, value)
                # JSON payload is portable across SQLite/PostgreSQL.
                query = query.where(Notification.related_event_ids.cast(db.Text).contains(value, autoescape=True))
            else:
                query = query.where(Notification.id.in_(db.select(NotificationDelivery.notification_id).where(NotificationDelivery.organization_id == org, NotificationDelivery.channel == value)) |
                                    (Notification.payload['channels'].cast(db.Text).contains(f'"{value}"')))
    for key, comparison in [('date_from', 'from'), ('date_to', 'to')]:
        if args.get(key):
            try:
                day = date.fromisoformat(args[key])
            except (ValueError, TypeError):
                invalid({key: 'Use a valid YYYY-MM-DD date.'})
            from datetime import datetime, timezone
            boundary = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
            query = query.where(Notification.created_at >= boundary) if comparison == 'from' else query.where(Notification.created_at < boundary + timedelta(days=1))
    sort = args.get('sort', 'newest')
    if sort not in {'newest', 'oldest', 'subject', 'status'}:
        invalid({'sort': 'Choose a supported sort order.'})
    try:
        offset, limit = int(args.get('offset', 0)), int(args.get('limit', 25))
        if not 0 <= offset <= 1000000 or not 1 <= limit <= 100:
            raise ValueError
    except (TypeError, ValueError):
        invalid({'page': 'Use limit 1–100 and a nonnegative offset.'})
    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    ordering = {'newest': Notification.created_at.desc(), 'oldest': Notification.created_at.asc(), 'subject': Notification.subject, 'status': Notification.status}[sort]
    rows = db.session.scalars(query.order_by(ordering, Notification.id).offset(offset).limit(limit)).all()
    counts = dict(db.session.execute(db.select(Notification.status, db.func.count()).where(Notification.organization_id == org).group_by(Notification.status)).all())
    sent_count = db.session.scalar(db.select(db.func.count(db.distinct(NotificationDelivery.notification_id))).where(NotificationDelivery.organization_id == org, NotificationDelivery.status.in_(['accepted','delivered'])))
    simulated_count = db.session.scalar(db.select(db.func.count(db.distinct(NotificationDelivery.notification_id))).where(NotificationDelivery.organization_id == org, NotificationDelivery.status == 'simulated'))
    return {'notifications': [{**{k: getattr(n, k) for k in ['id', 'subject', 'type', 'status', 'revision']},
                              'created_at': n.created_at.isoformat(), 'channels': n.payload['channels'],
                              'modes': sorted({r.mode for r in deliveries(org, n.id)}),
                              'recipient_count': len({r.volunteer_id for r in deliveries(org, n.id)}) if n.status != 'draft' else None}
                             for n in rows], 'summary': {'sent': sent_count,
                             'pending': counts.get('pending', 0) + counts.get('sending', 0),
                             'failed': counts.get('failed', 0) + counts.get('partially_failed', 0) + counts.get('uncertain', 0),
                             'drafts': counts.get('draft', 0), 'simulated': simulated_count},
            'page': {'offset': offset, 'limit': limit, 'total': total, 'has_more': offset + limit < total}}
