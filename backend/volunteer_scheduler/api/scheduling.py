"""Coordinator group management and read-only scheduling readiness."""
from flask import Blueprint, jsonify, request
from flask_login import current_user

from ..extensions import db
from ..models import SchedulingGroup, SchedulingGroupMember
from ..services.authorization import require_coordinator
from ..services.groups import get_group, serialize_group, save_group, archive_group, invalid
from ..services.roster import scoped_record
from ..services.scheduling import foundation_status

bp = Blueprint("scheduling", __name__, url_prefix="/organizations/<organization_id>")


@bp.route("/groups", methods=["GET", "POST"])
@require_coordinator
def groups(organization_id):
    if request.method == "POST":
        row, created = save_group(organization_id, current_user.id, request.get_json(silent=True), key=request.headers.get("Idempotency-Key"))
        return jsonify(group=serialize_group(row)), 201 if created else 200
    try:
        limit, offset = int(request.args.get("limit", 50)), int(request.args.get("offset", 0))
        if not 1 <= limit <= 100 or not 0 <= offset <= 1000000:
            raise ValueError
    except ValueError:
        invalid({"page": "Use limit 1–100 and offset 0–1000000."})
    query = db.select(SchedulingGroup).where(SchedulingGroup.organization_id == organization_id, SchedulingGroup.archived_at.is_(None))
    q = request.args.get("q", "").strip()
    if len(q) > 200:
        invalid({"q": "Use at most 200 characters."})
    if q:
        query = query.where(SchedulingGroup.name.icontains(q, autoescape=True))
    if "volunteer_id" in request.args:
        volunteer = scoped_record("volunteers", organization_id, request.args["volunteer_id"])
        query = query.join(SchedulingGroupMember, db.and_(SchedulingGroupMember.group_id == SchedulingGroup.id,
            SchedulingGroupMember.organization_id == organization_id)).where(SchedulingGroupMember.volunteer_id == volunteer.id)
    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    rows = db.session.scalars(query.order_by(db.func.lower(SchedulingGroup.name), SchedulingGroup.id).offset(offset).limit(limit)).all()
    return jsonify(groups=[serialize_group(row) for row in rows], page={"limit": limit, "offset": offset, "total": total, "has_more": offset + len(rows) < total})


@bp.route("/groups/<group_id>", methods=["GET", "PATCH", "DELETE"])
@require_coordinator
def group(organization_id, group_id):
    if request.method == "DELETE":
        archive_group(organization_id, group_id, request.get_json(silent=True))
        return "", 204
    if request.method == "PATCH":
        row, _ = save_group(organization_id, current_user.id, request.get_json(silent=True), identity=group_id)
    else:
        row = get_group(organization_id, group_id)
    return jsonify(group=serialize_group(row))


@bp.get("/scheduling")
@require_coordinator
def scheduling(organization_id):
    return jsonify(foundation_status(organization_id))
