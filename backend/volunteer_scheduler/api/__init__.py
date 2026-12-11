"""Public health endpoint and authenticated API blueprints."""

from flask import Blueprint, jsonify

from .features import bp as features_bp
from .portal import bp as portal_bp
from .roster import bp as roster_bp
from .readiness import bp as readiness_bp
from .scheduling import bp as scheduling_bp
from .events import bp as events_bp
from .auth import bp as auth_bp
from .organizations import bp as organizations_bp
from .notifications import bp as notifications_bp
from .reports import bp as reports_bp

bp = Blueprint("api", __name__, url_prefix="/api")

bp.register_blueprint(features_bp)
bp.register_blueprint(portal_bp)
bp.register_blueprint(roster_bp)
bp.register_blueprint(readiness_bp)
bp.register_blueprint(scheduling_bp)
bp.register_blueprint(events_bp)
bp.register_blueprint(auth_bp)
bp.register_blueprint(organizations_bp)
bp.register_blueprint(notifications_bp)
bp.register_blueprint(reports_bp)


@bp.get("/health")
def health():
    return jsonify(status="ok", service="volunteer-desk-api")


@bp.get('/ready')
def ready():
    """Read-only dependency/schema check, with no credentials in responses or logs."""
    from flask import current_app
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from ..config import PROJECT_ROOT
    from ..extensions import db, limiter
    try:
        with db.engine.connect() as connection:
            connection.execute(db.text('SELECT 1'))
            current = set(MigrationContext.configure(connection).get_current_heads())
            expected = set(ScriptDirectory(str(PROJECT_ROOT / 'migrations')).get_heads())
            if current != expected or not limiter.storage.check():
                raise RuntimeError('Dependency or schema unavailable')
    except Exception:
        current_app.logger.warning('Readiness check failed: database, schema, or rate-limit store unavailable')
        return jsonify(status='unavailable'), 503
    return jsonify(status='ready')
