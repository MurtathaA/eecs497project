"""Public health endpoint and authenticated API blueprints."""

from flask import Blueprint, jsonify

from .portal import bp as portal_bp
from .roster import bp as roster_bp
from .readiness import bp as readiness_bp
from .scheduling import bp as scheduling_bp
from .events import bp as events_bp
from .auth import bp as auth_bp
from .organizations import bp as organizations_bp

bp = Blueprint("api", __name__, url_prefix="/api")

bp.register_blueprint(portal_bp)
bp.register_blueprint(roster_bp)
bp.register_blueprint(readiness_bp)
bp.register_blueprint(scheduling_bp)
bp.register_blueprint(events_bp)
bp.register_blueprint(auth_bp)
bp.register_blueprint(organizations_bp)


@bp.get("/health")
def health():
    return jsonify(status="ok", service="volunteer-desk-api")
