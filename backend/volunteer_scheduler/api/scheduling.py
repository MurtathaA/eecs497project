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


@bp.get('/scheduling/events')
@require_coordinator
def scheduling_events(organization_id):
    from ..services.workflow import eligible, event_data
    return jsonify(events=[event_data(row) for row in eligible(organization_id)])


@bp.post('/scheduling/drafts')
@require_coordinator
def generate_schedule(organization_id):
    from ..services.workflow import generate_draft, draft_data
    row=generate_draft(organization_id,current_user.id,request.get_json(silent=True),request.headers.get('Idempotency-Key'))
    return jsonify(draft=draft_data(row))


@bp.route('/scheduling/drafts/<draft_id>',methods=['GET','PATCH'])
@require_coordinator
def schedule_draft(organization_id,draft_id):
    from ..services.workflow import get_draft, adjust, draft_data
    row=adjust(organization_id,draft_id,current_user.id,request.get_json(silent=True)) if request.method=='PATCH' else get_draft(organization_id,draft_id)
    return jsonify(draft=draft_data(row))


@bp.post('/scheduling/drafts/<draft_id>/publish')
@require_coordinator
def publish_schedule(organization_id,draft_id):
    from ..services.workflow import publish, draft_data
    return jsonify(draft=draft_data(publish(organization_id,draft_id,current_user.id,request.get_json(silent=True))))


@bp.get('/scheduling/published')
@require_coordinator
def published_schedule(organization_id):
    from ..models import PublishedAssignment, GroupSeparationOverride, Event, VolunteerProfile
    from ..services.workflow import rows, placements, event_data
    values=rows(PublishedAssignment,organization_id)
    return jsonify(assignments=[dict(value,source_draft_id=row.source_draft_id,published_at=row.published_at.isoformat()) for row,value in zip(values,placements(values))],
        events=[event_data(e) for e in rows(Event,organization_id) if e.id in {a.event_id for a in values}],
        volunteers=[{'id':v.id,'name':v.name} for v in rows(VolunteerProfile,organization_id)],
        overrides=[{'event_id':d.event_id,'group_id':d.group_id,'reason':d.reason} for d in rows(GroupSeparationOverride,organization_id) if d.stage=='published' and d.revoked_at is None])


@bp.get('/scheduling/drafts/<draft_id>/candidates')
@require_coordinator
def schedule_candidates(organization_id,draft_id):
    from ..models import ProposedAssignment, VolunteerProfile
    from ..services.workflow import get_draft, selected, placements, rows, decisions
    from ..services.scheduling import validate_assignments, draft_is_stale
    row=get_draft(organization_id,draft_id)
    if row.status!='draft' or draft_is_stale(row):
        from ..security import APIError
        raise APIError(409,'stale_inputs','Generate a current draft before reviewing candidates.')
    event_id=request.args.get('event_id');role_id=request.args.get('role_id');replace=request.args.get('replace_id')
    values=placements([a for a in rows(ProposedAssignment,organization_id) if a.draft_id==draft_id and a.id!=replace])
    return jsonify(candidates=[{'id':v.id,'name':v.name,'issues':validate_assignments(organization_id,values+[{'event_id':event_id,'role_id':role_id,'volunteer_id':v.id}],selected(row),overrides=decisions(row))} for v in sorted(rows(VolunteerProfile,organization_id),key=lambda v:(v.name.casefold(),v.id))])


@bp.route('/scheduling/exclusions',methods=['GET','PATCH'])
@require_coordinator
def exclusions(organization_id):
    from ..models import EventExclusion, Organization, Event
    from ..services.workflow import rows, lock_inputs
    from ..services.readiness import revision_payload
    from ..security import APIError
    if request.method=='PATCH':
        payload=request.get_json(silent=True);revision=revision_payload(payload,{'pairs'})
        try:
            org=lock_inputs(organization_id)
            if org.revision!=revision:raise APIError(409,'stale_revision','Organization inputs changed. Reload exclusions.')
            pairs=payload.get('pairs');ids={e.id for e in rows(Event,organization_id)}
            if not isinstance(pairs,list) or len(pairs)>500 or any(not isinstance(p,list) or len(p)!=2 or any(not isinstance(v,str) or v not in ids for v in p) or p[0]==p[1] for p in pairs):
                raise APIError(422,'validation_error','Provide at most 500 distinct pairs of organization events.')
            normalized={tuple(sorted(p)) for p in pairs}
            if len(normalized)!=len(pairs):raise APIError(422,'validation_error','Remove duplicate exclusion pairs.')
            db.session.execute(db.delete(EventExclusion).where(EventExclusion.organization_id==organization_id))
            for first,second in sorted(normalized):db.session.add(EventExclusion(organization_id=organization_id,event_id=first,other_event_id=second))
            org.revision+=1;db.session.commit()
        except Exception:db.session.rollback();raise
    return jsonify(revision=db.session.get(Organization,organization_id).revision,pairs=[[v.event_id,v.other_event_id] for v in rows(EventExclusion,organization_id)])
