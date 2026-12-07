"""Coordinator-only event aggregates; staffing requirements are not assignments."""
from flask import Blueprint, jsonify, request
from flask_login import current_user
from ..services.authorization import require_coordinator
from ..services.events import create_event, edit_event, get_event, list_events

bp = Blueprint("events", __name__, url_prefix="/organizations/<organization_id>/events")


def serialize(row, detail=True):
    result = {key: getattr(row, key) for key in ("id", "organization_id", "name", "description", "location", "status", "priority", "revision")}
    result.update(date=row.date.isoformat(), start_time=row.start_time.isoformat(), end_time=row.end_time.isoformat(),
                  timezone=row.organization.timezone, created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat(),
                  required_volunteers=sum(role.required_count for role in row.roles))
    if detail:
        from ..models import NotificationContext
        from ..extensions import db
        contexts = db.session.scalars(db.select(NotificationContext).where(NotificationContext.organization_id == row.organization_id,
            NotificationContext.type == 'event_cancellation').order_by(NotificationContext.created_at.desc())).all()
        result['notification_contexts'] = [{'id': c.id, 'type': c.type, 'title': c.title} for c in contexts if any(e['event_id'] == row.id for e in c.entries)][:1] if row.status == 'cancelled' else []
        from ..extensions import db
        from ..models import Qualification, RoleQualification
        result["roles"] = []
        for role in sorted(row.roles, key=lambda role: (role.name.casefold(), role.id)):
            required = db.session.scalars(db.select(Qualification).join(RoleQualification, (RoleQualification.qualification_id == Qualification.id) & (RoleQualification.organization_id == Qualification.organization_id)).where(RoleQualification.organization_id == row.organization_id, RoleQualification.role_id == role.id).order_by(Qualification.normalized_name)).all()
            result["roles"].append({**{key: getattr(role, key) for key in ("id", "name", "description", "required_count", "eligibility_description", "eligibility_reviewed")},
                "required_qualification_ids": [item.id for item in required], "required_qualifications": [{"id": item.id, "name": item.name} for item in required]})
    return result


@bp.route("", methods=["GET", "POST"])
@require_coordinator
def collection(organization_id):
    if request.method == "GET":
        rows, page = list_events(organization_id, request.args)
        return jsonify(events=[serialize(row, detail=False) for row in rows], page=page)
    row, created = create_event(organization_id, current_user.id, request.get_json(silent=True), request.headers.get("Idempotency-Key"))
    response = jsonify(event=serialize(row))
    response.status_code = 201 if created else 200
    response.headers["Location"] = f"/api/organizations/{organization_id}/events/{row.id}"
    return response


@bp.route("/<event_id>", methods=["GET", "PATCH"])
@require_coordinator
def detail(organization_id, event_id):
    row = get_event(organization_id, event_id) if request.method == "GET" else edit_event(organization_id, event_id, request.get_json(silent=True))
    return jsonify(event=serialize(row))
