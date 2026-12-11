"""Filtered CSV reports, UTF-8 Excel support and formula-injection protection."""
import csv
import io
import re


def cell(value):
    if value is None:return 'N/A'
    if isinstance(value,bool):return 'Yes' if value else 'No'
    if isinstance(value,(int,float)):return value
    value=str(value).replace('\x00','')
    probe=value.lstrip()
    while probe.startswith('\ufeff'):probe=probe[1:].lstrip()
    if probe.startswith(('=','+','-','@','＝','＋','－','＠')) or (probe and ord(probe[0]) < 32):
        return "'"+value
    return value


def export_rows(report):
    meta=report['meta'];kind=meta['report'];detail=report.get('detail')
    yield ['Organization',meta['organization']['name']]
    yield ['Report',kind + (' detail' if meta['detail_id'] else '')]
    yield ['Date range',meta['date_label']]
    yield ['Organization timezone',meta['organization']['timezone']]
    yield ['Generated at (UTC)',meta['generated_at']]
    for key,value in meta['filters'].items():
        if value and key not in {'period','date_from','date_to'}:
            yield ['Filter: '+key,meta['filter_labels'].get(key,value)]
    yield ['Important scope',meta['definitions']['volunteer_filters']]
    yield ['Assignments are not attendance',meta['definitions']['participation']]
    if kind in {'fairness','volunteers'}:
        yield ['Priority credits','Enabled' if report['summary']['priority_credits']['enabled'] else 'Disabled; historical balances preserved']
        yield ['Priority credit scope',report['summary']['priority_credits']['reason']]
        yield ['Role-request match definition',meta['definitions']['preferences']]
        for key in ['volunteers','average_assignments','median_assignments','zero_assignments','current_rule_eligible_volunteers','published_group_approvals']:
            yield ['Summary: '+key,report['summary'].get(key)]
    if kind == 'notifications':
        yield ['Notification time bases',meta['definitions']['notifications']]
        yield ['Recipient success definition',meta['definitions']['notification_success']]
        for key,value in report['summary'].items():yield ['Summary: '+key,value]
    yield []
    if kind == 'overview':
        yield ['Scope','Metric','Value']
        for scope in ['snapshot','period']:
            metrics=report['summary'][scope]
            for name,value in metrics.items():
                if isinstance(value,dict):
                    for sub,number in value.items():yield [scope,name+' '+sub,number]
                else:yield [scope,name,value]
        yield []
        yield ['Event priority','Required positions','Filled positions']
        for r in report['summary']['by_priority']: yield [r['priority'],r['required'],r['filled']]
        yield []
        yield ['Requested event','Distinct volunteers requesting']
        for r in report['summary']['demand']['most_requested_events']: yield [r['name'],r['requesting_volunteers']]
        yield []
        yield ['Qualification','Positions requiring qualification','Active volunteers with qualification']
        for r in report['summary']['demand']['qualifications']: yield [r['name'],r['required_positions'],r['active_volunteers_with_qualification']]
        yield []
        yield ['Role event','Role','Positions required','Positions filled']
        for r in report['summary']['demand']['roles']: yield [r['event_name'],r['name'],r['required_positions'],r['filled_positions']]
        yield []
        yield ['Understaffed event','Event date','Required slots','Filled slots','Unfilled slots','Coverage %']
        for r in report['rows']:yield [r['name'],r['date'],r['required'],r['filled'],r['unfilled'],r['coverage']]
    elif kind == 'events' and meta['detail_id']:
        if not detail:
            yield ['No event matches the selected filters'];return
        yield ['Event',detail['name'],'Date',detail['date'],'Status',detail['status']]
        yield ['Section','Position','Required slots','Filled slots','Unfilled slots','Coverage %','Volunteer','Published at (UTC)','Previous assignment','Updated assignment','Recorded at (UTC)']
        for r in detail['positions']:yield ['Staffing',r['name'],r['required'],r['filled'],r['unfilled'],r['coverage']]
        for a in detail['assignments']:yield ['Assignment',a['position'],'','','','',a['volunteer_name'],a['published_at']]
        for c in detail['changes']:yield ['Recorded '+c['type'],'','','','','',c['volunteer_name'],'',c['previous_assignment'],c['updated_assignment'],c['recorded_at']]
        yield []
        yield ['Notification subject','Type','Current notification status','Created at (UTC)','Recipients authorized in period','Attempts in period']
        for n in detail['notifications']['rows']:yield [n['subject'],n['type'],n['status'],n['created_at'],n['recipients'],n['attempts']]
    elif kind == 'events':
        yield ['Event','Event ID','Local date','Local start','Local end','Status','Publication status','Required slots','Published assignments','Filled slots','Unfilled slots','Coverage %','Selected volunteers assignments','Request matches at publication','Evaluable assignments','Role-request match %']
        for r in report['rows']:
            yield [r['name'],r['id'],r['date'],r['start_time'],r['end_time'],r['status'],r['publication_status'],r['required'],r['assigned'],r['filled'],r['unfilled'],r['coverage'],r['selected_assignments'],r['preferences']['matched'],r['preferences']['evaluable'],r['preferences']['percentage']]
    elif kind in {'volunteers','fairness'}:
        yield ['Volunteer','Volunteer ID','Current status','Current group','Published assignments','Distinct events','Most recent event through today','Upcoming assignments','Scheduled hours (not actual service)','Events matching current availability and qualifications','Recorded requests','Currently matched requests','Withdrawn requests','Pending unmatched requests','Past unmatched requests (not rejected)','Request matches at publication','Evaluable assignments','Role-request match %','Priority credits (current balance)']
        for r in report['rows']:
            yield [r['name'],r['id'],r['status'],r['group'],r['assignments'],r['distinct_events'],r['most_recent_event_date'],r['upcoming'],r['scheduled_hours'],r['current_rule_matches'],r['requests'],r['currently_matched_requests'],r['withdrawn_requests'],r['pending_unmatched_requests'],r['past_unmatched_requests'],r['preferences']['matched'],r['preferences']['evaluable'],r['preferences']['percentage'],r['priority_credits']]
        yield []
        yield ['Credit transaction date','Volunteer ID','Event ID','Credit change','Balance after','Reason']
        for t in report['summary']['priority_credits']['history']:
            yield [t['created_at'],t['volunteer_id'],t['event_id'],t['delta'],t['balance_after'],t['reason']]
        if detail:
            yield []
            yield ['Assigned event','Local date','Position','Published at (UTC)','Request match at publication']
            for a in detail['assignments_detail']:yield [a['event_name'],a['date'],a['position'],a['published_at'],a['request_match_at_publication']]
            yield []
            yield ['Requested event','Local event date','Requested position','Request status','Current assignment match']
            for r in detail['request_details']:yield [r['event_name'],r['date'],r['position'],r['status'],r['current_assignment_match']]
    else:
        yield ['Notification subject','Notification ID','Type','Current notification status','Created at (UTC)','Created in range','Channels','Recipients authorized in range (deduplicated across channels)','Channel deliveries authorized in range','Delivery attempts in range','Current provider accepted (live)','Current confirmed deliveries (live)','Failed','Blocked','Pending or sending','Simulated']
        for r in report['rows']:
            yield [r['subject'],r['id'],r['type'],r['status'],r['created_at'],r['created_in_period'],' + '.join(r['channels']),r['recipients'],r['channel_deliveries'],r['attempts'],r['provider_accepted'],r['confirmed_deliveries'],r['failed'],r['blocked'],r['pending'],r['simulated']]


def csv_report(report):
    output=io.StringIO(newline='')
    writer=csv.writer(output,lineterminator='\r\n')
    for row in export_rows(report):writer.writerow([cell(value) for value in row])
    meta=report['meta']
    period=f'{meta["date_from"]}_to_{meta["date_to"]}' if meta['date_from'] else 'all-time'
    identity='-'+re.sub(r'[^a-zA-Z0-9_-]','',meta['detail_id']) if meta['detail_id'] else ''
    filename=f'volunteer-desk-{meta["report"]}{identity}-{period}.csv'
    return ('\ufeff'+output.getvalue()).encode('utf-8'),filename
