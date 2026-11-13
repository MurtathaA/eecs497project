"""Coordinator-only availability, qualification catalog, and eligibility previews."""
from flask import Blueprint, jsonify, request
from flask_login import current_user
from ..extensions import db
from ..models import Qualification
from ..security import APIError
from ..services.authorization import require_coordinator
from ..services.events import get_event
from ..services.readiness import (availability_snapshot, update_availability, volunteer_qualifications,
    update_volunteer_qualifications, save_qualification, qualification_data, eligibility_preview, invalid)

bp = Blueprint("readiness", __name__, url_prefix="/organizations/<organization_id>")


@bp.route("/volunteers/<volunteer_id>/availability", methods=["GET", "PATCH"])
@require_coordinator
def availability(organization_id, volunteer_id):
    result = availability_snapshot(organization_id, volunteer_id) if request.method == "GET" else update_availability(organization_id, volunteer_id, request.get_json(silent=True))
    return jsonify(result)


@bp.route("/volunteers/<volunteer_id>/qualifications", methods=["GET", "PATCH"])
@require_coordinator
def volunteer_quals(organization_id, volunteer_id):
    result = volunteer_qualifications(organization_id, volunteer_id) if request.method == "GET" else update_volunteer_qualifications(organization_id, volunteer_id, request.get_json(silent=True))
    return jsonify(result)


@bp.route("/qualifications", methods=["GET", "POST"])
@require_coordinator
def catalog(organization_id):
    if request.method == "POST":
        row, created = save_qualification(organization_id, current_user.id, request.get_json(silent=True), request.headers.get("Idempotency-Key"))
        return jsonify(qualification=qualification_data(row)), 201 if created else 200
    try:
        limit, offset = int(request.args.get("limit", 50)), int(request.args.get("offset", 0))
        if not 1 <= limit <= 100 or not 0 <= offset <= 1000000:
            raise ValueError
    except ValueError:
        invalid({"page": "Use limit 1–100 and offset 0–1000000."})
    query = db.select(Qualification).where(Qualification.organization_id == organization_id)
    q = request.args.get("q", "").strip()
    if len(q) > 200:
        invalid({"q": "Use at most 200 characters."})
    if q:
        query = query.where(Qualification.normalized_name.contains(" ".join(q.split()).casefold(), autoescape=True))
    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    rows = db.session.scalars(query.order_by(Qualification.normalized_name, Qualification.id).offset(offset).limit(limit)).all()
    return jsonify(qualifications=[qualification_data(row) for row in rows], page={"limit": limit, "offset": offset, "total": total, "has_more": offset + len(rows) < total})


@bp.route("/qualifications/<qualification_id>", methods=["GET", "PATCH"])
@require_coordinator
def qualification(organization_id, qualification_id):
    if request.method == "PATCH":
        row, _ = save_qualification(organization_id, current_user.id, request.get_json(silent=True), record_id=qualification_id)
    else:
        row = db.session.scalar(db.select(Qualification).where(Qualification.id == qualification_id, Qualification.organization_id == organization_id))
        if row is None:
            raise APIError(404, "not_found", "Resource not found.")
    return jsonify(qualification=qualification_data(row))


@bp.get("/events/<event_id>/roles/<role_id>/requirements")
@require_coordinator
def requirements(organization_id, event_id, role_id):
    from .events import serialize
    event = serialize(get_event(organization_id, event_id))
    role = next((role for role in event["roles"] if role["id"] == role_id), None)
    if role is None:
        raise APIError(404, "not_found", "Resource not found.")
    return jsonify(event_revision=event["revision"], role=role)


@bp.get("/volunteers/<volunteer_id>/eligibility")
@require_coordinator
def preview(organization_id, volunteer_id):
    return jsonify(eligibility_preview(organization_id, volunteer_id, request.args.get("event_id"), request.args.get("role_id")))
