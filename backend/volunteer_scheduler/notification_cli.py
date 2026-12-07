"""Drain only persisted, explicitly authorized outbox work; no reminder scheduler."""
import click
from flask.cli import with_appcontext
from .extensions import db
from .models import NotificationDelivery
from .services.notifications import process_pending, recover_interrupted


@click.group('notifications')
def notifications_cli():
    """Process the authorized notification outbox."""


@notifications_cli.command('deliver-pending')
@click.option('--limit', type=click.IntRange(1, 1000), default=100)
@with_appcontext
def deliver_pending(limit):
    """Process a bounded batch. Never creates notifications or retries uncertain work."""
    pairs = db.session.execute(db.select(NotificationDelivery.organization_id, NotificationDelivery.notification_id)
        .where(NotificationDelivery.status.in_(['pending', 'sending'])).distinct().limit(limit)).all()
    remaining = limit
    for org, identity in pairs:
        if remaining <= 0:
            break
        recover_interrupted(org, identity)
        pending = db.session.scalar(db.select(db.func.count()).select_from(NotificationDelivery).where(
            NotificationDelivery.organization_id == org, NotificationDelivery.notification_id == identity, NotificationDelivery.status == 'pending'))
        batch = min(remaining, pending)
        process_pending(org, identity, limit=batch)
        remaining -= batch
    click.echo('Authorized outbox batch processed. Inspect notification history for results.')
