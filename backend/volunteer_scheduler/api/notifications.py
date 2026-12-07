"""Coordinator-only, organization-scoped communication management."""
from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user

from ..extensions import db, limiter
from ..models import Notification, NotificationTemplate, NotificationContext, NotificationDelivery, SchedulingGroup, Event
from ..services.authorization import require_coordinator
from ..services.scheduling_inputs import lock_inputs
from ..services.notification_sources import scoped, org_rows
from ..services.notification_templates import TYPES, PLACEHOLDERS, builtin_templates, object_payload, invalid
from ..services.notification_delivery import capabilities, sms_status
from ..services import notifications as service

bp = Blueprint('notifications', __name__, url_prefix='/organizations/<organization_id>/notifications')
delivery_limit = limiter.shared_limit(lambda: current_app.config['NOTIFICATION_RATE_LIMIT'], scope='notification_delivery',
    key_func=lambda: f'{current_user.get_id()}:{request.view_args.get("organization_id")}')


@bp.get('/options')
@require_coordinator
def options(organization_id):
    contexts = db.session.scalars(db.select(NotificationContext).where(NotificationContext.organization_id == organization_id).order_by(NotificationContext.created_at.desc()).limit(100)).all()
    return jsonify(types=TYPES, placeholders=PLACEHOLDERS, providers=capabilities(), settings=service.settings(organization_id),
        templates=builtin_templates() + [service.template_data(t) for t in org_rows(NotificationTemplate, organization_id)],
        groups=[{'id': g.id, 'name': g.name} for g in org_rows(SchedulingGroup, organization_id) if g.archived_at is None],
        events=[{'id': e.id, 'name': e.name, 'status': e.status, 'date': e.date.isoformat(),
                 'roles': [{'id': r.id, 'name': r.name} for r in e.roles]} for e in org_rows(Event, organization_id)],
        contexts=[{'id': c.id, 'type': c.type, 'title': c.title, 'created_at': c.created_at.isoformat()} for c in contexts])


@bp.route('', methods=['GET', 'POST'])
@require_coordinator
def collection(organization_id):
    if request.method == 'GET':
        return jsonify(service.history(organization_id, request.args))
    row = service.save_draft(organization_id, current_user.id, request.get_json(silent=True), request.headers.get('Idempotency-Key'))
    return jsonify(notification=service.detail(organization_id, row.id)), 201


@bp.post('/preview')
@require_coordinator
@limiter.limit('60 per minute')
def preview(organization_id):
    return jsonify(service.preview(organization_id, current_user.id, request.get_json(silent=True)))


@bp.route('/<identity>', methods=['GET', 'PATCH', 'DELETE'])
@require_coordinator
def notification(organization_id, identity):
    if request.method == 'PATCH':
        service.save_draft(organization_id, current_user.id, request.get_json(silent=True), identity=identity)
    elif request.method == 'DELETE':
        payload = request.get_json(silent=True)
        object_payload(payload, {'revision', 'confirm'})
        try:
            lock_inputs(organization_id)
            row = scoped(Notification, organization_id, identity)
            service.check_revision(row, payload.get('revision'))
            if row.status != 'draft' or payload.get('confirm') is not True:
                invalid({'confirm': 'Confirm deletion of an unsent draft.'})
            db.session.delete(row); db.session.commit()
            return '', 204
        except Exception:
            db.session.rollback(); raise
    return jsonify(notification=service.detail(organization_id, identity))


@bp.post('/<identity>/<action>')
@require_coordinator
@delivery_limit
def operation(organization_id, identity, action):
    if action in {'send', 'retry'}:
        service.authorize(organization_id, current_user.id, identity, request.get_json(silent=True),
                          request.headers.get('Idempotency-Key'), retry=action == 'retry')
        service.process_pending(organization_id, identity)
    elif action == 'process':
        service.recover_interrupted(organization_id, identity)
        service.process_pending(organization_id, identity)
    elif action == 'cancel':
        payload = request.get_json(silent=True)
        object_payload(payload, {'revision', 'confirm'})
        try:
            lock_inputs(organization_id)
            row = scoped(Notification, organization_id, identity)
            service.check_revision(row, payload.get('revision'))
            if payload.get('confirm') is not True:
                invalid({'confirm': 'Confirm cancellation of pending deliveries.'})
            for delivery in service.deliveries(organization_id, identity):
                if delivery.status == 'pending':
                    delivery.status, delivery.detail = 'cancelled', 'Cancelled before delivery.'
                    delivery.completed_at = service.utc_now()
            db.session.flush(); service.refresh(organization_id, identity); row.revision += 1; db.session.commit()
        except Exception:
            db.session.rollback(); raise
    elif action == 'refresh-status':
        # Provider GETs only. No resend; SMTP acceptance has no delivery receipt.
        scoped(Notification, organization_id, identity)
        candidates = db.session.scalars(db.select(NotificationDelivery).where(NotificationDelivery.organization_id == organization_id,
            NotificationDelivery.notification_id == identity, NotificationDelivery.channel == 'sms',
            NotificationDelivery.mode == 'live', NotificationDelivery.status == 'accepted').order_by(NotificationDelivery.updated_at).limit(3)).all()
        for delivery in candidates:
            provider_id = delivery.provider_id
            result = sms_status(provider_id)
            lock_inputs(organization_id)
            row = scoped(NotificationDelivery, organization_id, delivery.id)
            db.session.refresh(row)
            if row.status == 'accepted' and row.provider_id == provider_id:
                row.updated_at = service.utc_now()
                if result:
                    row.status, row.detail = result['status'], result['detail']
                    row.completed_at = service.utc_now()
            db.session.flush(); service.refresh(organization_id, identity); db.session.commit()
    else:
        from ..security import APIError
        raise APIError(404, 'not_found', 'Resource not found.')
    return jsonify(notification=service.detail(organization_id, identity))


@bp.route('/templates', methods=['POST'])
@require_coordinator
def templates(organization_id):
    row = service.save_template(organization_id, current_user.id, request.get_json(silent=True))
    return jsonify(template=service.template_data(row)), 201


@bp.route('/templates/<identity>', methods=['PATCH', 'DELETE'])
@require_coordinator
def template(organization_id, identity):
    if request.method == 'PATCH':
        row = service.save_template(organization_id, current_user.id, request.get_json(silent=True), identity)
        return jsonify(template=service.template_data(row))
    payload = request.get_json(silent=True)
    object_payload(payload, {'revision', 'confirm'})
    try:
        lock_inputs(organization_id)
        row = scoped(NotificationTemplate, organization_id, identity)
        service.check_revision(row, payload.get('revision'))
        if payload.get('confirm') is not True:
            invalid({'confirm': 'Confirm template deletion.'})
        from ..models import NotificationSettings
        preferences = db.session.get(NotificationSettings, organization_id)
        if preferences:
            values = {**preferences.preferences}
            values['default_templates'] = {k: v for k, v in values.get('default_templates', {}).items() if v != identity}
            preferences.preferences = values; preferences.revision += 1
        db.session.delete(row); db.session.commit()
        return '', 204
    except Exception:
        db.session.rollback(); raise


@bp.patch('/settings')
@require_coordinator
def settings(organization_id):
    return jsonify(settings=service.save_settings(organization_id, current_user.id, request.get_json(silent=True)))
