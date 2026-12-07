"""Read-only coordinator reports and exports; no operational writes or messaging."""
from flask import Blueprint, current_app, jsonify, request, Response
from flask_login import current_user

from ..extensions import db, limiter
from ..models import Organization, Event, EventRole, VolunteerProfile, SchedulingGroup
from ..services.authorization import require_coordinator
from ..services.reporting import build_report, reference, invalid
from ..services.report_exports import csv_report
from ..services.notification_templates import TYPES

bp=Blueprint('reports',__name__,url_prefix='/organizations/<organization_id>/reports')
report_limit=limiter.shared_limit(lambda:current_app.config['REPORT_RATE_LIMIT'],scope='reports',
    key_func=lambda:f'{current_user.get_id()}:{request.view_args.get("organization_id")}')
export_limit=limiter.shared_limit('10 per minute;60 per hour',scope='report_exports',
    key_func=lambda:f'{current_user.get_id()}:{request.view_args.get("organization_id")}')


@bp.get('/options')
@require_coordinator
@report_limit
def options(organization_id):
    allowed={'event_q','volunteer_q','event_id','volunteer_id','group_q','group_id'}
    if request.args.keys()-allowed:invalid('filters','Unsupported lookup parameter.')
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        invalid('filters','Provide each filter only once.')
    def lookup(model,search_key,identity_key):
        q=request.args.get(search_key,'').strip()
        if len(q)>200 or '\x00' in q:invalid(search_key,'Use at most 200 characters without null characters.')
        query=db.select(model).where(model.organization_id==organization_id)
        if q:query=query.where(model.name.icontains(q,autoescape=True))
        rows=db.session.scalars(query.order_by(model.name,model.id).limit(101)).all()
        more=len(rows)>100;rows=rows[:100]
        identity=request.args.get(identity_key)
        if identity and identity not in {r.id for r in rows}:rows.append(reference(model,organization_id,identity))
        return rows,more
    events,more_events=lookup(Event,'event_q','event_id')
    volunteers,more_volunteers=lookup(VolunteerProfile,'volunteer_q','volunteer_id')
    roles=db.session.scalars(db.select(EventRole).where(EventRole.organization_id==organization_id,EventRole.event_id==request.args.get('event_id')).order_by(EventRole.name,EventRole.id)).all()
    groups,more_groups=lookup(SchedulingGroup,'group_q','group_id')
    return jsonify(events=[{'id':r.id,'name':r.name,'date':r.date.isoformat()} for r in events],
        volunteers=[{'id':r.id,'name':r.name,'status':r.status} for r in volunteers],
        groups=[{'id':r.id,'name':r.name,'archived':r.archived_at is not None} for r in groups],
        roles=[{'id':r.id,'name':r.name} for r in roles],notification_types=TYPES,
        has_more_events=more_events,has_more_volunteers=more_volunteers,has_more_groups=more_groups)


def render(organization_id,kind,identity=None,format='json'):
    report=build_report(organization_id,kind,request.args,identity=identity,full=format!='json')
    if format=='csv':
        body,filename=csv_report(report)
        response=Response(body,content_type='text/csv; charset=utf-8')
        response.headers['Content-Disposition']=f'attachment; filename="{filename}"'
        return response
    return jsonify(report)


@bp.get('/<kind>')
@bp.get('/<kind>/<identity>')
@require_coordinator
@report_limit
def report(organization_id,kind,identity=None):
    return render(organization_id,kind,identity)


@bp.get('/<kind>/export.csv')
@bp.get('/<kind>/<identity>/export.csv')
@require_coordinator
@export_limit
def export(organization_id,kind,identity=None):
    return render(organization_id,kind,identity,'csv')


@bp.get('/<kind>/print')
@bp.get('/<kind>/<identity>/print')
@require_coordinator
@export_limit
def print_report(organization_id,kind,identity=None):
    return render(organization_id,kind,identity,'print')
