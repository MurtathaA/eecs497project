"""Read-only reporting from operational records. No scheduling or delivery mutations."""
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from statistics import mean, median
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from ..extensions import db
from ..models import (Organization, Event, EventRole, VolunteerProfile, SchedulingGroup,
    SchedulingGroupMember, PublishedAssignment, ScheduleDraft, ScheduleDraftEvent, VolunteerRequest,
    GroupSeparationOverride, AvailabilityDay, AvailabilityInterval, Qualification,
    VolunteerQualification, RoleQualification, Notification, NotificationDelivery,
    NotificationAttempt, NotificationContext, CreditOutcome, CreditTransaction)
from ..models.common import utc_now
from ..security import APIError
from .evaluation import availability_for, qualifications_for
from .notification_templates import TYPES

REPORTS = {'overview', 'events', 'volunteers', 'fairness', 'notifications'}
STATUSES = {'draft','pending','sending','accepted','delivered','partially_failed','failed','simulated','cancelled','uncertain','blocked'}
MAX_ROWS = 20000
MAX_TOTAL_ROWS = 100000
FILTER_KEYS = {'period','date_from','date_to','event_id','event_status','group_id','volunteer_id',
               'volunteer_status','role_id','event_q','volunteer_q','notification_q','notification_type','channel','delivery_status'}
SORTS = {'overview': {'date','name','unfilled','coverage'}, 'events': {'date','name','unfilled','coverage'},
         'volunteers': {'name','assignments','upcoming','scheduled_hours'},
         'fairness': {'name','assignments','upcoming','scheduled_hours'},
         'notifications': {'newest','oldest','subject','attempts'}}
DEFAULT_SORT = {'overview':'unfilled','events':'date','volunteers':'name','fairness':'assignments','notifications':'newest'}


def invalid(field, message):
    raise APIError(422, 'validation_error', 'Check the report filters.', {field: message})


def reference(model, org, identity):
    if not isinstance(identity, str) or not 1 <= len(identity) <= 36 or '\x00' in identity:
        invalid('reference', 'Choose a record in this organization.')
    row = db.session.scalar(db.select(model).where(model.organization_id == org, model.id == identity))
    if row is None:
        raise APIError(404, 'not_found', 'Resource not found.')
    return row


def parse_filters(org, args, kind, *, full=False, identity=None):
    allowed = FILTER_KEYS | {'sort'} | (set() if full else {'offset','limit'})
    if set(args) - allowed:
        invalid('filters', 'Unsupported report parameter.')
    if hasattr(args, 'getlist') and any(len(args.getlist(key)) != 1 for key in args):
        invalid('filters', 'Provide each filter only once.')
    values = {key: args.get(key, '') for key in sorted(FILTER_KEYS)}
    values['period'] = values['period'] or 'all'
    if values['period'] not in {'7','30','90','all','custom'}:
        invalid('period', 'Choose 7, 30, 90, all, or custom.')
    now = utc_now()
    today = now.astimezone(ZoneInfo(org.timezone)).date()
    start = end = None
    if values['period'] == 'custom':
        for key in ['date_from','date_to']:
            try:
                parsed = date.fromisoformat(values[key])
                if parsed.isoformat() != values[key]:
                    raise ValueError
            except (ValueError, TypeError):
                invalid(key, 'Use a valid YYYY-MM-DD date.')
            if key == 'date_from': start = parsed
            else: end = parsed
        if start > end or end == date.max:
            invalid('date_to', 'The end date must follow or equal the start date and be before 9999-12-31.')
    else:
        if values['date_from'] or values['date_to']:
            invalid('period', 'Choose Custom date range when supplying dates.')
        if values['period'] != 'all':
            start, end = today - timedelta(days=int(values['period']) - 1), today
    for key, choices in [('event_status', {'draft','open','cancelled'}), ('volunteer_status', {'active','inactive'}),
                         ('notification_type', set(TYPES)), ('channel', {'email','sms'}), ('delivery_status', STATUSES - {'draft','partially_failed'})]:
        if values[key] and values[key] not in choices:
            invalid(key, 'Choose a supported filter value.')
    for key in ['event_q','volunteer_q','notification_q']:
        values[key] = values[key].strip()
        if len(values[key]) > 200 or '\x00' in values[key]:
            invalid(key, 'Use at most 200 characters without null characters.')
    refs = {}
    for key, model in [('event_id',Event),('volunteer_id',VolunteerProfile),('group_id',SchedulingGroup),('role_id',EventRole)]:
        if values[key]: refs[key] = reference(model, org.id, values[key])
    if identity:
        key = 'event_id' if kind == 'events' else 'volunteer_id'
        model = Event if kind == 'events' else VolunteerProfile
        selected = reference(model, org.id, identity)
        if values[key] and values[key] != identity:
            invalid(key, 'The selected identifier conflicts with the detailed report.')
        values[key], refs[key] = identity, selected
    if 'role_id' in refs:
        if values['event_id'] and refs['role_id'].event_id != values['event_id']:
            invalid('role_id', 'Choose a position in the selected event.')
        if not values['event_id']:
            values['event_id'] = refs['role_id'].event_id
            refs['event_id'] = reference(Event, org.id, values['event_id'])
    sort = args.get('sort') or DEFAULT_SORT[kind]
    if sort not in SORTS[kind]: invalid('sort', 'Choose a supported sort order for this report.')
    try:
        offset, limit = (0, MAX_ROWS) if full else (int(args.get('offset',0)), int(args.get('limit',25)))
        if not 0 <= offset <= 1000000 or not 1 <= limit <= (MAX_ROWS if full else 100): raise ValueError
    except (TypeError, ValueError):
        invalid('page', 'Use limit 1–100 and a nonnegative offset.')
    zone = ZoneInfo(org.timezone)
    try:
        utc_start=datetime.combine(start,time.min,tzinfo=zone).astimezone(timezone.utc) if start else None
        utc_end=datetime.combine(end+timedelta(days=1),time.min,tzinfo=zone).astimezone(timezone.utc) if end else None
    except (ValueError, OverflowError):
        invalid('date_from', 'Choose dates whose local day boundaries can be represented in UTC.')
    return SimpleNamespace(values=values, start=start, end=end, now=now, today=today, refs=refs,
        utc_start=utc_start, utc_end=utc_end,
        sort=sort, offset=offset, limit=limit, full=full)


def percentage(numerator, denominator):
    return round(100 * numerator / denominator, 2) if denominator else None


def preference(assignment, snapshots):
    """Evaluate only requests preserved in the source publication's input snapshot."""
    requests = snapshots.get(assignment.source_draft_id)
    if not isinstance(requests, list): return None
    roles = {r[2] for r in requests if isinstance(r,list) and len(r) >= 6 and
             r[1] == assignment.event_id and r[3] == assignment.volunteer_id and r[4] == 'requested'}
    return assignment.role_id in roles if roles else None


def pref_summary(assignments, snapshots):
    evaluated = [result for a in assignments if (result := preference(a,snapshots)) is not None]
    return {'matched': sum(evaluated), 'evaluable': len(evaluated), 'percentage': percentage(sum(evaluated),len(evaluated))}


class ReportData:
    def __init__(self, org, filters, *, scheduling=True):
        self.org, self.f, self.loaded = org, filters, 0
        self.intervals = {}
        self.volunteers = {v.id:v for v in self.select(VolunteerProfile,'id','organization_id','name','status','email_notifications','sms_notifications')}
        self.groups = {g.id:g for g in self.select(SchedulingGroup,'id','name','archived_at','archived_member_ids')}
        self.members = self.select(SchedulingGroupMember,'group_id','volunteer_id')
        self.group_by_person = {m.volunteer_id:self.groups[m.group_id] for m in self.members if m.group_id in self.groups and self.groups[m.group_id].archived_at is None}
        members = set()
        if filters.values['group_id']:
            group = self.groups[filters.values['group_id']]
            members = set(group.archived_member_ids or []) if group.archived_at else {m.volunteer_id for m in self.members if m.group_id == group.id}
        v = filters.values
        self.cohort = {i:p for i,p in self.volunteers.items() if
            (not v['volunteer_id'] or i == v['volunteer_id']) and (not v['volunteer_status'] or p.status == v['volunteer_status'])
            and (not v['group_id'] or i in members) and (not v['volunteer_q'] or v['volunteer_q'].casefold() in p.name.casefold())}
        self.cohort_filtered = any(v[k] for k in ['volunteer_id','volunteer_status','group_id','volunteer_q'])
        query = db.select(Event).where(Event.organization_id == org.id)
        if v['event_id']: query = query.where(Event.id == v['event_id'])
        if v['event_status']: query = query.where(Event.status == v['event_status'])
        if v['event_q']: query = query.where(Event.name.icontains(v['event_q'], autoescape=True))
        self.event_dimension = {e.id:e for e in self.fetch(query)}
        self.events = {i:e for i,e in self.event_dimension.items() if self.in_dates(e.date)}
        if not scheduling:return
        role_query = db.select(EventRole).where(EventRole.organization_id == org.id, EventRole.event_id.in_(self.events))
        if v['role_id']: role_query = role_query.where(EventRole.id == v['role_id'])
        self.roles = {r.id:r for r in self.fetch(role_query)}
        self.roles_by_event = defaultdict(list)
        for role in self.roles.values(): self.roles_by_event[role.event_id].append(role)
        self.assignments = self.select(PublishedAssignment,'id','event_id','role_id','volunteer_id','source_draft_id','published_at',
            where=(PublishedAssignment.event_id.in_(self.events), PublishedAssignment.role_id.in_(self.roles)))
        self.assignments = [a for a in self.assignments if a.volunteer_id in self.volunteers and self.roles[a.role_id].event_id == a.event_id]
        self.official = [a for a in self.assignments if self.events[a.event_id].status != 'cancelled']
        self.selected_assignments = [a for a in self.official if a.volunteer_id in self.cohort]
        self.by_event, self.by_role, self.by_volunteer = defaultdict(list), defaultdict(list), defaultdict(list)
        for a in self.official:
            self.by_event[a.event_id].append(a); self.by_role[a.role_id].append(a); self.by_volunteer[a.volunteer_id].append(a)
        ids = {a.source_draft_id for a in self.official}
        snapshot_query = db.select(ScheduleDraft.id,ScheduleDraft.input_snapshot['volunteer_requests'].label('requests_snapshot')).where(ScheduleDraft.organization_id == org.id,ScheduleDraft.id.in_(ids))
        self.snapshots = {r.id:r.requests_snapshot for r in self.fetch(snapshot_query, mappings=True)}
        publication_query = db.select(ScheduleDraftEvent.event_id,ScheduleDraft.id,ScheduleDraft.status,ScheduleDraft.created_at,ScheduleDraft.published_at).join(ScheduleDraft,
            db.and_(ScheduleDraft.id == ScheduleDraftEvent.draft_id,ScheduleDraft.organization_id == ScheduleDraftEvent.organization_id)).where(ScheduleDraftEvent.organization_id == org.id,ScheduleDraftEvent.event_id.in_(self.events))
        self.publications = defaultdict(list)
        for row in self.fetch(publication_query,mappings=True): self.publications[row.event_id].append(row)
        self.requests = self.select(VolunteerRequest,'id','event_id','role_id','volunteer_id','status','created_at','withdrawn_at',
            where=(VolunteerRequest.event_id.in_(self.events),VolunteerRequest.role_id.in_(self.roles)))
        self.request_by_person = defaultdict(list)
        for r in self.requests: self.request_by_person[r.volunteer_id].append(r)
        self._readiness = None

    def fetch(self, query, *, mappings=False):
        result = db.session.execute(query.limit(MAX_ROWS+1))
        rows = [SimpleNamespace(**r) for r in result.mappings()] if mappings else result.scalars().all()
        self.loaded += len(rows)
        if len(rows) > MAX_ROWS or self.loaded > MAX_TOTAL_ROWS:
            raise APIError(422,'report_too_large','This report is too large. Narrow the date range, event, or volunteer filters.')
        return rows

    def select(self, model, *fields, where=()):
        return self.fetch(db.select(*(getattr(model,k) for k in fields)).where(model.organization_id == self.org.id,*where),mappings=True)

    def in_dates(self, value):
        return (self.f.start is None or value >= self.f.start) and (self.f.end is None or value <= self.f.end)

    def in_time(self, value):
        return bool(value is not None and (self.f.utc_start is None or value >= self.f.utc_start) and (self.f.utc_end is None or value < self.f.utc_end))

    def time_condition(self, column):
        terms=([column >= self.f.utc_start] if self.f.utc_start else []) + ([column < self.f.utc_end] if self.f.utc_end else [])
        return db.and_(*terms) if terms else db.true()

    def event_end(self, event):
        return self.event_interval(event)[1]

    def event_start(self, event):
        return self.event_interval(event)[0]

    def event_interval(self, event):
        if event.id not in self.intervals:self.intervals[event.id] = event.utc_interval()
        return self.intervals[event.id]

    def hours(self, event):
        return round((self.event_end(event)-self.event_start(event)).total_seconds()/3600,4)

    def event_rows(self):
        rows=[]
        for e in self.events.values():
            roles=self.roles_by_event[e.id]
            assigned=self.by_event[e.id]
            required=sum(r.required_count for r in roles)
            filled=sum(min(r.required_count,len({a.volunteer_id for a in self.by_role[r.id]})) for r in roles)
            if e.status == 'cancelled': filled=0
            published=[p for p in self.publications[e.id] if p.status == 'published']
            latest=max((p.published_at for p in published if p.published_at),default=None)
            pub_status='published' if published or assigned else 'draft_only' if self.publications[e.id] else 'not_published'
            rows.append({'id':e.id,'name':e.name,'date':e.date.isoformat(),'start_time':e.start_time.isoformat(),'end_time':e.end_time.isoformat(),
                'status':e.status,'priority':e.priority,'publication_status':pub_status,'latest_publication_at':latest.isoformat() if latest else None,
                'newer_draft':any(p.status == 'draft' and (latest is None or p.created_at > latest) for p in self.publications[e.id]),
                'required':required,'assigned':len(assigned),'filled':filled,'unfilled':max(0,required-filled) if e.status != 'cancelled' else None,
                'coverage':percentage(filled,required) if e.status != 'cancelled' else None,
                'over_capacity':sum(max(0,len(self.by_role[r.id])-r.required_count) for r in roles),
                'selected_assignments':sum(a.volunteer_id in self.cohort for a in assigned),
                'understaffed':e.status != 'cancelled' and filled < required,'preferences':pref_summary(assigned,self.snapshots)})
        return rows

    def overview(self, rows):
        normal=[r for r in rows if r['status'] != 'cancelled']
        required,filled=sum(r['required'] for r in normal),sum(r['filled'] for r in normal)
        counts=Counter(v.status for v in self.cohort.values())
        demand=self.demand_report()
        return {'snapshot':{'total_volunteers':len(self.cohort),'active_volunteers':counts['active'],'inactive_volunteers':counts['inactive'],
                'upcoming_events':sum(e.status != 'cancelled' and self.event_start(e) >= self.f.now for e in self.event_dimension.values())},
            'period':{'events':len(rows),'past_events':sum(self.event_end(self.events[r['id']]) < self.f.now for r in rows),
                'cancelled_events':sum(r['status'] == 'cancelled' for r in rows),'required_positions':required,'filled_positions':filled,
                'unfilled_positions':max(0,required-filled),'coverage':percentage(filled,required),'assignments':len(self.selected_assignments),
                'unique_volunteers_assigned':len({a.volunteer_id for a in self.selected_assignments}),
                'understaffed_events':sum(r['understaffed'] for r in rows),'scheduled_hours':round(sum(self.hours(self.events[a.event_id]) for a in self.selected_assignments),2),
                'preferences':pref_summary(self.selected_assignments,self.snapshots),
                'event_staffing_completion_rate':percentage(sum(r['required']>0 and r['filled']>=r['required'] for r in normal),sum(r['required']>0 for r in normal)),
                'average_assignments_per_active_volunteer':round(sum(a.volunteer_id in self.cohort and self.cohort[a.volunteer_id].status=='active' for a in self.selected_assignments)/counts['active'],2) if counts['active'] else None},
            'demand':demand,
            'by_priority':[{'priority':priority,'required':sum(r['required'] for r in normal if r['priority']==priority),'filled':sum(r['filled'] for r in normal if r['priority']==priority)} for priority in ['high','medium','low']]}

    def demand_report(self):
        demand=Counter();qualified=Counter()
        qualifications={q.id:q.name for q in self.select(Qualification,'id','name')}
        links=self.select(RoleQualification,'role_id','qualification_id',where=(RoleQualification.role_id.in_(self.roles),))
        for link in links:
            role=self.roles[link.role_id]
            if self.events[role.event_id].status!='cancelled':demand[link.qualification_id]+=role.required_count
        held=self.select(VolunteerQualification,'volunteer_id','qualification_id',where=(VolunteerQualification.volunteer_id.in_(self.cohort),))
        for link in held:
            if self.cohort[link.volunteer_id].status=='active':qualified[link.qualification_id]+=1
        requested=defaultdict(set)
        for r in self.requests:
            if r.status=='requested' and r.volunteer_id in self.cohort and self.events[r.event_id].status!='cancelled':requested[r.event_id].add(r.volunteer_id)
        return {'qualifications':[{'name':qualifications[q],'required_positions':n,'active_volunteers_with_qualification':qualified[q]} for q,n in sorted(demand.items()) if q in qualifications],
            'roles':[{'id':r.id,'name':r.name,'event_name':self.events[r.event_id].name,'required_positions':r.required_count,
                      'filled_positions':min(r.required_count,len(self.by_role[r.id]))} for r in sorted(self.roles.values(),key=lambda r:(r.name.casefold(),r.id)) if self.events[r.event_id].status!='cancelled'],
            'most_requested_events':[{'id':e,'name':self.events[e].name,'requesting_volunteers':len(v)} for e,v in sorted(requested.items(),key=lambda pair:(-len(pair[1]),pair[0]))]}

    def trends(self, event_rows):
        buckets=defaultdict(lambda:{'events':0,'filled':0,'unfilled':0,'required':0,'assignments':0})
        daily=self.f.start is not None and (self.f.end-self.f.start).days < 90
        for row in event_rows:
            bucket=buckets[row['date'] if daily else row['date'][:7]];bucket['events']+=1
            if row['status'] != 'cancelled':
                for key in ['filled','unfilled','required']:bucket[key]+=row[key]
                bucket['assignments']+=row['selected_assignments']
        if daily and buckets:
            for offset in range((self.f.end-self.f.start).days+1):buckets[(self.f.start+timedelta(days=offset)).isoformat()]
        return [{'month':month,**value,'coverage':percentage(value['filled'],value['required'])} for month,value in sorted(buckets.items())]

    def readiness(self):
        if self._readiness is not None: return self._readiness
        days=self.select(AvailabilityDay,'id','organization_id','volunteer_id','weekday','date',where=(AvailabilityDay.volunteer_id.in_(self.cohort),))
        intervals=self.select(AvailabilityInterval,'day_id','start_time','end_time',where=(AvailabilityInterval.day_id.in_([d.id for d in days]),))
        by_day=defaultdict(list)
        for interval in intervals:by_day[interval.day_id].append(interval)
        by_person=defaultdict(list)
        for day in days:
            day.intervals=by_day[day.id];by_person[day.volunteer_id].append(day)
        qualifications={q.id:q for q in self.select(Qualification,'id','organization_id','name')}
        held=defaultdict(set)
        for row in self.select(VolunteerQualification,'volunteer_id','qualification_id',where=(VolunteerQualification.volunteer_id.in_(self.cohort),)):
            held[row.volunteer_id].add(row.qualification_id)
        required=defaultdict(list)
        for row in self.select(RoleQualification,'role_id','qualification_id',where=(RoleQualification.role_id.in_(self.roles),)):
            if row.qualification_id in qualifications:required[row.role_id].append(qualifications[row.qualification_id])
        self._readiness=(by_person,qualifications,held,required)
        return self._readiness

    def volunteer_rows(self):
        days,qualifications,held,required=self.readiness()
        normal=[e for e in self.events.values() if e.status != 'cancelled']
        affordable=len(self.cohort)*max(1,len(self.roles)) <= 250000
        credit_balances = self.credit_report()['balances']
        rows=[]
        assigned_pairs={(a.event_id,a.volunteer_id,a.role_id) for a in self.official}
        for v in self.cohort.values():
            assignments=self.by_volunteer[v.id];requests=self.request_by_person[v.id]
            rule_matches=None
            if affordable:
                rule_matches=sum(availability_for(v,e,days[v.id])['available'] and
                    any(qualifications_for(v,r,held[v.id],required[r.id])['qualified'] for r in self.roles_by_event[e.id]) for e in normal)
            group=self.group_by_person.get(v.id)
            matched=sum(r.status == 'requested' and (r.event_id,v.id,r.role_id) in assigned_pairs for r in requests)
            withdrawn=sum(r.status == 'withdrawn' for r in requests)
            pending=sum(r.status == 'requested' and (r.event_id,v.id,r.role_id) not in assigned_pairs and self.events[r.event_id].status != 'cancelled' and self.event_end(self.events[r.event_id]) >= self.f.now for r in requests)
            past_unmatched=sum(r.status == 'requested' and (r.event_id,v.id,r.role_id) not in assigned_pairs and self.events[r.event_id].status != 'cancelled' and self.event_end(self.events[r.event_id]) < self.f.now for r in requests)
            rows.append({'id':v.id,'name':v.name,'status':v.status,'group':group.name if group else None,'group_id':group.id if group else None,
                'assignments':len(assignments),'distinct_events':len({a.event_id for a in assignments}),
                'most_recent_event_date':max((self.events[a.event_id].date.isoformat() for a in assignments if self.events[a.event_id].date <= self.f.today),default=None),
                'latest_publication_at':max((a.published_at.isoformat() for a in assignments),default=None),
                'upcoming':sum(self.event_start(self.events[a.event_id]) >= self.f.now for a in assignments),
                'scheduled_hours':round(sum(self.hours(self.events[a.event_id]) for a in assignments),2),
                'current_rule_matches':rule_matches,'availability_definitions':len(days[v.id]),
                'qualifications':[qualifications[q].name for q in sorted(held[v.id]) if q in qualifications],
                'requests':len(requests),'currently_matched_requests':matched,'withdrawn_requests':withdrawn,
                'pending_unmatched_requests':pending,'past_unmatched_requests':past_unmatched,
                'cancelled_event_requests':sum(self.events[r.event_id].status == 'cancelled' for r in requests),
                'preferences':pref_summary(assignments,self.snapshots),'priority_credits':credit_balances.get(v.id,0)})
        return rows

    def fairness(self, rows):
        counts=[r['assignments'] for r in rows]
        eligible=[r for r in rows if r['current_rule_matches'] is not None and r['current_rule_matches'] > 0]
        distribution=lambda items:[{'assignments':key,'volunteers':value} for key,value in sorted(Counter(r['assignments'] for r in items).items())]
        return {'volunteers':len(rows),'average_assignments':round(mean(counts),2) if counts else None,
            'median_assignments':median(counts) if counts else None,'zero_assignments':counts.count(0),
            'distribution':distribution(rows),'current_rule_eligible_volunteers':len(eligible) if all(r['current_rule_matches'] is not None for r in rows) else None,
            'eligible_distribution':distribution(eligible),'preferences':pref_summary(self.selected_assignments,self.snapshots),
            'priority_credits':self.credit_report(),
            'request_outcomes':{key:sum(r[key] for r in rows) for key in ['requests','currently_matched_requests','withdrawn_requests','pending_unmatched_requests','past_unmatched_requests','cancelled_event_requests']},
            'group_participation':self.group_participation(rows)}

    def credit_report(self):
        if hasattr(self,'_credit_report'): return self._credit_report
        outcomes=self.select(CreditOutcome,'event_id','volunteer_id','outcome','applied_delta','eligibility',
                             where=(CreditOutcome.volunteer_id.in_(self.cohort),))
        amounts=Counter()
        for o in outcomes: amounts[o.volunteer_id]+=o.applied_delta
        selected=[o for o in outcomes if o.event_id in self.events and self.events[o.event_id].status!='cancelled'
                  and (not self.f.values['role_id'] or self.f.values['role_id'] in o.eligibility.get('requested_role_ids',[]))]
        ledger=self.select(CreditTransaction,'id','volunteer_id','event_id','delta','balance_after','reason','created_at',
                           where=(CreditTransaction.volunteer_id.in_(self.cohort),))
        history=[{'id':t.id,'volunteer_id':t.volunteer_id,'event_id':t.event_id,'delta':t.delta,
                  'balance_after':t.balance_after,'reason':t.reason,'created_at':t.created_at.isoformat()}
                 for t in ledger if t.event_id in self.events and self.in_time(t.created_at)]
        activity=defaultdict(lambda:{'earned':0,'spent':0,'corrections':0})
        for t in history:
            month=t['created_at'][:7]
            activity[month]['earned']+=max(0,t['delta']);activity[month]['spent']+=max(0,-t['delta'])
            activity[month]['corrections']+=('revision' in t['reason'].lower() or 'cancel' in t['reason'].lower() or 'withdraw' in t['reason'].lower())
        missed=Counter(o.volunteer_id for o in selected if o.outcome=='earned' and o.applied_delta>0)
        self._credit_report={'supported':True,'enabled':self.org.fairness_enabled,
            'balances':{v:amounts[v] for v in self.cohort},'history':history,
            'distribution':[{'credits':k,'volunteers':v} for k,v in sorted(Counter(amounts[v] for v in self.cohort).items())],
            'activity':[{'month':m,**v} for m,v in sorted(activity.items())],
            'effective_credits_earned':sum(max(0,o.applied_delta) for o in selected),
            'effective_credits_spent':sum(max(0,-o.applied_delta) for o in selected),
            'eligible_request_fulfillment_rate':percentage(sum(o.outcome=='assigned' for o in selected),sum(o.outcome in {'assigned','earned'} for o in selected)),
            'eligible_fulfilled':sum(o.outcome=='assigned' for o in selected),
            'eligible_unfulfilled':sum(o.outcome=='earned' and o.applied_delta>0 for o in selected),
            'repeatedly_missed':[{'volunteer_id':v,'name':self.cohort[v].name,'missed_events':n} for v,n in sorted(missed.items()) if n>=2],
            'reason':'Balances are current organization totals. Eligible request outcomes follow selected event dates; ledger activity follows transaction dates. Historical corrections can adjust balances. No outcomes are fabricated before fairness was enabled.'}
        return self._credit_report

    def group_participation(self, rows):
        grouped=defaultdict(lambda:{'volunteers':0,'assigned_volunteers':0,'assignments':0})
        for r in rows:
            group=grouped[(r['group_id'] or '',r['group'] or 'No current group')];group['volunteers']+=1
            group['assigned_volunteers']+=bool(r['assignments']);group['assignments']+=r['assignments']
        return [{'group_id':identity or None,'group':name,**counts} for (identity,name),counts in sorted(grouped.items())]

    def overrides(self):
        rows=self.select(GroupSeparationOverride,'id','event_id','group_id','draft_id','stage','reason','acknowledged_at','revoked_at','member_ids',
            where=(GroupSeparationOverride.event_id.in_(self.events),GroupSeparationOverride.stage == 'published'))
        return [{'id':r.id,'event_id':r.event_id,'group':self.groups[r.group_id].name if r.group_id in self.groups else 'Unknown group',
                 'draft_id':r.draft_id,'reason':r.reason,'acknowledged_at':r.acknowledged_at.isoformat(),
                 'revoked_at':r.revoked_at.isoformat() if r.revoked_at else None} for r in rows
                if (not self.f.values['group_id'] or r.group_id == self.f.values['group_id'])
                and (not self.cohort_filtered or set(r.member_ids or []) & self.cohort.keys())]

    def communication_report(self):
        f=self.f.values
        D,A,N=NotificationDelivery,NotificationAttempt,Notification
        delivery_terms=[D.organization_id == self.org.id]
        if self.cohort_filtered: delivery_terms.append(D.volunteer_id.in_(self.cohort))
        if f['channel']: delivery_terms.append(D.channel == f['channel'])
        if f['delivery_status']: delivery_terms.append(D.status == f['delivery_status'])
        parents=db.select(N.id,N.type,N.subject,N.status,N.related_event_ids,N.created_at,N.authorized_at,
            N.payload['channels'].label('channels')).where(N.organization_id == self.org.id)
        if f['notification_type']: parents=parents.where(N.type == f['notification_type'])
        if f['notification_q']: parents=parents.where(N.subject.icontains(f['notification_q'],autoescape=True))
        if self.cohort_filtered or f['delivery_status']:
            parents=parents.where(N.id.in_(db.select(D.notification_id).where(*delivery_terms)))
        if f['channel']:
            parents=parents.where(N.payload['channels'].cast(db.Text).contains(f'"{f["channel"]}"',autoescape=True))
        if self.f.utc_start:
            parents=parents.where(db.or_(self.time_condition(N.created_at),
                N.id.in_(db.select(D.notification_id).where(*delivery_terms,self.time_condition(D.created_at))),
                N.id.in_(db.select(D.notification_id).join(A,db.and_(A.delivery_id == D.id,A.organization_id == D.organization_id))
                    .where(*delivery_terms,self.time_condition(A.created_at)))))
        parent_rows=self.fetch(parents,mappings=True)
        if any(f[k] for k in ['event_id','event_status','event_q','role_id']):
            parent_rows=[n for n in parent_rows if set(n.related_event_ids or []) & self.event_dimension.keys()]
        parent_map={n.id:n for n in parent_rows}
        ds=self.fetch(db.select(D.id,D.notification_id,D.volunteer_id,D.channel,D.mode,D.status,D.created_at,D.completed_at)
            .where(*delivery_terms,D.notification_id.in_(parent_map),self.time_condition(D.created_at)),mappings=True)
        attempts=self.fetch(db.select(A.id,A.status,A.created_at,D.notification_id,D.volunteer_id,D.mode,D.channel)
            .join(D,db.and_(D.id == A.delivery_id,D.organization_id == A.organization_id)).where(A.organization_id == self.org.id,
                *delivery_terms,D.notification_id.in_(parent_map),self.time_condition(A.created_at)),mappings=True)
        created=[n for n in parent_rows if self.in_time(n.created_at)]
        recipient_pairs={(d.notification_id,d.volunteer_id) for d in ds}
        live_pairs={(d.notification_id,d.volunteer_id) for d in ds if d.mode == 'live'}
        successful={(d.notification_id,d.volunteer_id) for d in ds if d.mode == 'live' and d.status in {'accepted','delivered'}}
        confirmed={(d.notification_id,d.volunteer_id) for d in ds if d.mode == 'live' and d.status == 'delivered'}
        statuses=Counter(d.status for d in ds)
        summary={'notifications_created':len(created),'notification_recipients':len(recipient_pairs),
            'unique_volunteers':len({d.volunteer_id for d in ds}),'channel_deliveries':len(ds),'delivery_attempts':len(attempts),
            'live_attempts':sum(a.mode == 'live' for a in attempts),'simulated_attempts':sum(a.mode == 'simulation' for a in attempts),
            'pending':statuses['pending'],'sending':statuses['sending'],
            'provider_accepted':sum(d.mode == 'live' and d.status == 'accepted' for d in ds),
            'confirmed_deliveries':sum(d.mode == 'live' and d.status == 'delivered' for d in ds),
            'failed':statuses['failed'],'blocked':statuses['blocked'],'uncertain':statuses['uncertain'],
            'simulated':sum(d.mode == 'simulation' and d.status == 'simulated' for d in ds),
            'cancelled_deliveries':statuses['cancelled'],'cancelled_notifications':sum(n.status == 'cancelled' for n in created),
            'live_recipient_count':len(live_pairs),'live_successful_recipients':len(successful),'live_confirmed_recipients':len(confirmed),
            'recipient_acceptance_rate':percentage(len(successful),len(live_pairs)),
            'recipient_confirmation_rate':percentage(len(confirmed),len(live_pairs))}
        by_parent,attempts_by_parent=defaultdict(list),Counter(a.notification_id for a in attempts)
        for d in ds: by_parent[d.notification_id].append(d)
        rows=[]
        for n in parent_rows:
            deliveries=by_parent[n.id]
            rows.append({'id':n.id,'subject':n.subject,'type':n.type,'status':n.status,'created_at':n.created_at.isoformat(),
                'created_in_period':self.in_time(n.created_at),'channels':n.channels or [],
                'recipients':len({d.volunteer_id for d in deliveries}),'channel_deliveries':len(deliveries),'attempts':attempts_by_parent[n.id],
                'provider_accepted':sum(d.mode == 'live' and d.status == 'accepted' for d in deliveries),
                'confirmed_deliveries':sum(d.mode == 'live' and d.status == 'delivered' for d in deliveries),
                'failed':sum(d.status == 'failed' for d in deliveries),'simulated':sum(d.mode == 'simulation' and d.status == 'simulated' for d in deliveries),
                'pending':sum(d.status in {'pending','sending'} for d in deliveries),'blocked':sum(d.status == 'blocked' for d in deliveries),
                'event_ids':[i for i in (n.related_event_ids or []) if i in self.event_dimension]})
        activity=defaultdict(lambda:{'notifications_created':0,'deliveries_authorized':0,'attempts':0})
        daily=self.f.start is not None and (self.f.end-self.f.start).days < 90
        local_month=lambda value:value.astimezone(ZoneInfo(self.org.timezone)).strftime('%Y-%m-%d' if daily else '%Y-%m')
        for n in created: activity[local_month(n.created_at)]['notifications_created']+=1
        for d in ds: activity[local_month(d.created_at)]['deliveries_authorized']+=1
        for a in attempts: activity[local_month(a.created_at)]['attempts']+=1
        if daily and activity:
            for offset in range((self.f.end-self.f.start).days+1):activity[(self.f.start+timedelta(days=offset)).isoformat()]
        types=Counter(n.type for n in created)
        channels=Counter(d.channel for d in ds)
        events=defaultdict(lambda:{'notifications_created':0,'channel_deliveries':0,'attempts':0})
        for n in parent_rows:
            for identity in n.related_event_ids or []:
                if identity in self.event_dimension:
                    events[identity]['notifications_created']+=self.in_time(n.created_at)
                    events[identity]['channel_deliveries']+=len(by_parent[n.id])
                    events[identity]['attempts']+=attempts_by_parent[n.id]
        return {'summary':summary,'rows':rows,'activity':[{'month':m,**v} for m,v in sorted(activity.items())],
            'by_type':[{'type':key,'name':TYPES.get(key,key),'count':value} for key,value in sorted(types.items())],
            'by_channel':[{'channel':key,'count':value} for key,value in sorted(channels.items())],
            'by_status':[{'status':key,'count':value} for key,value in sorted(statuses.items())],
            'by_event':[{'event_id':key,'event_name':self.event_dimension[key].name,**value} for key,value in sorted(events.items())]}

    def event_detail(self, identity, rows):
        row=next((r for r in rows if r['id'] == identity),None)
        if row is None: return None
        event=self.events[identity]
        positions=[]
        for role in sorted(self.roles_by_event[identity],key=lambda r:(r.name.casefold(),r.id)):
            assigned=self.by_role[role.id]
            filled=min(role.required_count,len({a.volunteer_id for a in assigned}))
            positions.append({'id':role.id,'name':role.name,'required':role.required_count,'filled':filled,
                'unfilled':max(0,role.required_count-filled) if event.status != 'cancelled' else None,
                'coverage':percentage(filled,role.required_count) if event.status != 'cancelled' else None,
                'preferences':pref_summary(assigned,self.snapshots)})
        contexts=self.select(NotificationContext,'id','type','entries','created_at',where=(NotificationContext.type.in_(['schedule_change','event_cancellation']),))
        changes=[]
        for c in contexts:
            for entry in c.entries:
                if entry.get('event_id') == identity and (not self.cohort_filtered or entry.get('volunteer_id') in self.cohort):
                    person=self.volunteers.get(entry.get('volunteer_id'))
                    changes.append({'context_id':c.id,'type':c.type,'recorded_at':c.created_at.isoformat(),
                        'volunteer_id':entry.get('volunteer_id'),'volunteer_name':person.name if person else 'Unavailable profile',
                        'previous_assignment':entry.get('previous_assignment'),'updated_assignment':entry.get('updated_assignment')})
        return {**row,'description':event.description,'location':event.location,'positions':positions,
            'assignments':self.assignment_details(self.by_event[identity]),'changes':sorted(changes,key=lambda r:r['recorded_at'],reverse=True),
            'overrides':self.overrides(),'notifications':self.communication_report()}

    def assignment_details(self, assignments):
        return [{'id':a.id,'event_id':a.event_id,'event_name':self.events[a.event_id].name,'date':self.events[a.event_id].date.isoformat(),
            'start_time':self.events[a.event_id].start_time.isoformat(),'end_time':self.events[a.event_id].end_time.isoformat(),
            'role_id':a.role_id,'position':self.roles[a.role_id].name,'volunteer_id':a.volunteer_id,'volunteer_name':self.volunteers[a.volunteer_id].name,
            'group':self.group_by_person[a.volunteer_id].name if a.volunteer_id in self.group_by_person else None,
            'published_at':a.published_at.isoformat(),'source_draft_id':a.source_draft_id,
            'selected_volunteer':a.volunteer_id in self.cohort,'request_match_at_publication':preference(a,self.snapshots)}
            for a in sorted(assignments,key=lambda a:(self.events[a.event_id].date,self.volunteers[a.volunteer_id].name.casefold(),a.id))]

    def volunteer_detail(self, identity, rows):
        row=next((r for r in rows if r['id'] == identity),None)
        if row is None:return None
        days,qualifications,held,required=self.readiness()
        person=self.cohort[identity]
        current_pairs={(a.event_id,a.volunteer_id,a.role_id) for a in self.official}
        requests=[{'id':r.id,'event_id':r.event_id,'event_name':self.events[r.event_id].name,'date':self.events[r.event_id].date.isoformat(),
            'position':self.roles[r.role_id].name,'status':r.status,'created_at':r.created_at.isoformat(),
            'current_assignment_match':r.status == 'requested' and (r.event_id,r.volunteer_id,r.role_id) in current_pairs}
            for r in self.request_by_person[identity]]
        return {**row,'assignments_detail':self.assignment_details(self.by_volunteer[identity]),'request_details':requests,
            'availability':[{'weekday':d.weekday,'date':d.date.isoformat() if d.date else None,
                'intervals':[{'start_time':i.start_time.isoformat(),'end_time':i.end_time.isoformat()} for i in d.intervals]} for d in days[identity]],
            'communication_preferences':{'email_enabled':person.email_notifications,'sms_consent':person.sms_notifications}}


DEFINITIONS = {
    'coverage':'All current published volunteers in the selected events/positions fill staffing slots. Each position is capped at its required count; cancelled events and draft proposals are excluded. Zero required slots gives N/A.',
    'participation':'Assignments use current PublishedAssignment records and event dates, including currently inactive volunteers unless explicitly filtered. These are assignments, not attendance. Scheduled hours use current event durations, not actual service.',
    'volunteer_filters':'Group, volunteer, name, and volunteer-status filters select participation and communication recipients. Event-level coverage and request-match statistics use all published volunteers in the selected events/positions. The event table separately shows selected volunteers’ contributions.',
    'snapshots':'Volunteer status, group membership, availability, qualifications, and upcoming-event cards are current snapshots. Dates filter event/assignment activity. Historical membership and eligibility are not reconstructed.',
    'preferences':'Role-request match = matching assignments / assignments with active role requests preserved in their source publication snapshot. Missing snapshots or no recorded requests are not evaluable; N/A is not zero satisfaction.',
    'fairness':'Assignment counts are descriptive. Current rule matches reuse availability and qualification rules, not historical eligibility, full conflict/group validation, or a fairness score. Equal counts do not prove fair scheduling. The optimizer uses event priority, staffing, requests, enabled priority credits, workload balance and retained placements, in that order. Very large selections show N/A for rule-match analysis; narrow the event or period to calculate it.',
    'requests':'Requests show withdrawn, currently matched, pending unmatched, or past unmatched records. Current matches do not prove a historical request caused an assignment. Eligible event-level outcomes are recorded only for fairness-enabled publications; role request rows retain their own requested/withdrawn status.',
    'changes':'Only saved publication-change/cancellation contexts and published group-separation approvals are reported as recorded history. Position filters do not attribute free-text change snapshots to role IDs; that history remains event-level. A complete audit of manual placements, actual attendance, or replacement attribution is unavailable. Priority credit decisions and corrections have their own ledger.',
    'notifications':'Notification-created counts use creation timestamps; recipient/delivery counts use authorization timestamps; attempts use attempt timestamps. All use organization-local day boundaries. Delivery outcomes are current for the deliveries authorized in range. Older notifications with in-range activity can appear in the table.',
    'notification_success':'A recipient is one notification/volunteer pair across channels. Live acceptance and confirmation rates deduplicate that pair; retries add attempts, not recipients. Simulations are excluded from live success. Accepted is not Delivered.',
    'notification_filters':'Event filters use explicit notification event links, independently of event-date filters. Position filtering cannot attribute per-recipient message positions and does not narrow notification activity. Recipient filters use frozen delivery records; unresolved draft targets are excluded. Event breakdowns may overlap for messages about multiple events.',
}


def metadata(data, kind, identity):
    f=data.f
    labels={key:getattr(row,'name',identity) for key,row in f.refs.items()}
    return {'organization':{'id':data.org.id,'name':data.org.name,'timezone':data.org.timezone},
        'report':kind,'detail_id':identity,'generated_at':f.now.isoformat(),
        'date_from':f.start.isoformat() if f.start else None,'date_to':f.end.isoformat() if f.end else None,
        'date_label':f'{f.start.isoformat()} through {f.end.isoformat()}' if f.start else 'All time',
        'trend_granularity':'day' if f.start is not None and (f.end-f.start).days < 90 else 'month',
        'filters':f.values,'filter_labels':labels,'cohort_filtered':data.cohort_filtered,'definitions':DEFINITIONS,
        'limitations':{'attendance':False,'actual_service_hours':False,'priority_credits':True,'historical_eligibility':False,
            'complete_manual_assignment_audit':False,'replacement_assignment_attribution':False}}


def build_report(organization_id, kind, args, *, identity=None, full=False):
    if kind not in REPORTS or (identity and kind not in {'events','volunteers'}):
        raise APIError(404,'not_found','Resource not found.')
    org=db.session.get(Organization,organization_id)
    filters=parse_filters(org,args,kind,full=full,identity=identity)
    data=ReportData(org,filters,scheduling=kind != 'notifications')
    result={'meta':metadata(data,kind,identity),'rows':[],'charts':{},'detail':None}
    event_rows=data.event_rows() if kind != 'notifications' else []
    if kind in {'overview','events'}:
        result['summary']=data.overview(event_rows)
        result['charts']['event_trends']=data.trends(event_rows)
        rows=[r for r in event_rows if r['understaffed']] if kind == 'overview' else event_rows
        if identity:result['detail']=data.event_detail(identity,event_rows)
    elif kind in {'volunteers','fairness'}:
        rows=data.volunteer_rows()
        result['summary']=data.fairness(rows)
        result['charts']={'distribution':result['summary']['distribution'],'eligible_distribution':result['summary']['eligible_distribution'],
            'group_participation':result['summary']['group_participation'],'assignment_trends':data.trends(event_rows)}
        overrides=data.overrides()
        result['summary']['published_group_approvals']=len(overrides)
        result['summary']['active_published_group_approvals']=sum(r['revoked_at'] is None for r in overrides)
        result['overrides']=overrides
        if identity:result['detail']=data.volunteer_detail(identity,rows)
    else:
        communication=data.communication_report();rows=communication.pop('rows')
        result.update(communication)
        result['charts']={'activity':communication['activity'],'statuses':communication['by_status']}
    sort=filters.sort
    if kind in {'overview','events'}:
        keys={'date':lambda r:(r['date'],r['start_time'],r['name'].casefold()),'name':lambda r:(r['name'].casefold(),r['id']),
              'unfilled':lambda r:(-(r['unfilled'] or 0),r['date'],r['id']),
              'coverage':lambda r:(r['coverage'] if r['coverage'] is not None else 101,r['date'],r['id'])}
    elif kind in {'volunteers','fairness'}:
        keys={'name':lambda r:(r['name'].casefold(),r['id']),'assignments':lambda r:(-r['assignments'],r['name'].casefold(),r['id']),
              'upcoming':lambda r:(-r['upcoming'],r['name'].casefold(),r['id']),'scheduled_hours':lambda r:(-r['scheduled_hours'],r['name'].casefold(),r['id'])}
    else:
        keys={'newest':lambda r:(-datetime.fromisoformat(r['created_at']).timestamp(),r['id']),
              'oldest':lambda r:(r['created_at'],r['id']),'subject':lambda r:(r['subject'].casefold(),r['id']),
              'attempts':lambda r:(-r['attempts'],r['id'])}
    rows.sort(key=keys[sort])
    result['rows']=rows[filters.offset:filters.offset+filters.limit]
    result['page']={'total':len(rows),'offset':filters.offset,'limit':filters.limit,'has_more':filters.offset+filters.limit < len(rows)}
    result['sort']=sort
    return result
