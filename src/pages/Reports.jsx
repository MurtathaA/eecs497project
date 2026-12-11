import { useEffect, useId, useRef, useState } from 'react';
import { Link, useOutletContext, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/Auth.jsx';
import { useResource, message } from '../api/resources.jsx';
import { PageHeading, Field, FormError, EmptyState } from '../components/UI.jsx';

const tabs = { overview: 'Overview', events: 'Events', volunteers: 'Volunteers', fairness: 'Fairness', notifications: 'Notifications' };
const keys = ['period','date_from','date_to','event_id','event_status','group_id','volunteer_id','volunteer_status','role_id','event_q','volunteer_q','notification_q','notification_type','channel','delivery_status'];
const defaults = { overview:'unfilled',events:'date',volunteers:'name',fairness:'assignments',notifications:'newest' };
const choices = { overview:[['unfilled','Most unfilled slots'],['date','Event date'],['name','Event name'],['coverage','Lowest coverage']],events:[['date','Event date'],['name','Event name'],['unfilled','Most unfilled slots'],['coverage','Lowest coverage']],volunteers:[['name','Volunteer name'],['assignments','Most assignments'],['upcoming','Most upcoming assignments'],['scheduled_hours','Most scheduled hours']],fairness:[['assignments','Most assignments'],['name','Volunteer name'],['upcoming','Most upcoming assignments'],['scheduled_hours','Most scheduled hours']],notifications:[['newest','Newest created'],['oldest','Oldest created'],['subject','Subject'],['attempts','Most attempts']]} ;
const filterNames = { event_id:'Event',event_status:'Event status',group_id:'Volunteer group',volunteer_id:'Volunteer',volunteer_status:'Volunteer status',role_id:'Position',event_q:'Event name contains',volunteer_q:'Volunteer name contains',notification_q:'Notification subject contains',notification_type:'Notification type',channel:'Channel',delivery_status:'Current delivery status' };
const statuses = ['pending','sending','accepted','delivered','failed','blocked','simulated','cancelled','uncertain'];
const statusLabel = value => ({accepted:'Provider accepted',delivered:'Confirmed delivery',simulated:'Simulated · no real delivery',draft_only:'Draft only',not_published:'Not published',partially_failed:'Partially failed'}[value] || (value ? value[0].toUpperCase()+value.slice(1).replaceAll('_',' ') : 'N/A'));
const number = value => value == null ? 'N/A' : new Intl.NumberFormat(undefined,{maximumFractionDigits:2}).format(value);
const percent = value => value == null ? 'N/A' : `${number(value)}%`;
const timestamp = value => value ? new Date(value).toLocaleString(undefined,{timeZone:'UTC',timeZoneName:'short'}) : 'N/A';
const errorText = error => error.status === 422 ? `${error.message} ${Object.values(error.fields || {}).join(' ')}` : error.status === 429 ? 'Too many report requests. Wait before trying again.' : message(error);
const initialFilters = params => Object.fromEntries(keys.map(key => [key,params.get(key) || (key === 'period' ? 'all' : '')]));
const queryOf = values => new URLSearchParams(Object.entries(values).filter(([,value]) => value !== '' && value != null)).toString();

export default function Reports() {
  const { organizationId } = useOutletContext(), { client } = useAuth();
  const base = `/organizations/${encodeURIComponent(organizationId)}`, api = `/api${base}/reports`;
  const [params,setParams] = useSearchParams(), view = params.toString();
  const tab = Object.hasOwn(tabs,params.get('tab')) ? params.get('tab') : 'overview', detail = params.get('detail');
  const active = initialFilters(params);
  const [form,setForm] = useState(() => initialFilters(params)), [lookup,setLookup] = useState({event_q:'',volunteer_q:'',group_q:''}), [groupSearch,setGroupSearch] = useState('');
  const [actionError,setActionError] = useState(''), [busy,setBusy] = useState(false), [printData,setPrintData] = useState(null);
  const pending = useRef(false);
  useEffect(() => { setForm(initialFilters(params)); setActionError(''); document.querySelector('.reports-page h1')?.focus(); },[view]);
  useEffect(() => { const timer=setTimeout(() => setLookup({event_q:form.event_q,volunteer_q:form.volunteer_q,group_q:groupSearch}),300); return () => clearTimeout(timer); },[form.event_q,form.volunteer_q,groupSearch]);
  const options = useResource(`${api}/options?${queryOf({...lookup,event_id:form.event_id,volunteer_id:form.volunteer_id,group_id:form.group_id})}`);
  const suffix = `${tab}${detail ? `/${encodeURIComponent(detail)}` : ''}`;
  const sort = params.get('sort') || defaults[tab], offset = Number(params.get('offset') || 0);
  const resource = useResource(`${api}/${suffix}?${queryOf({...active,sort,offset,limit:25})}`);
  useEffect(() => {
    if (!printData) return;
    const finished = () => setPrintData(null);
    window.addEventListener('afterprint',finished);
    const frame = requestAnimationFrame(() => window.print());
    return () => { cancelAnimationFrame(frame); window.removeEventListener('afterprint',finished); };
  },[printData]);
  function navigateTab(next) { setParams({...active,tab:next,sort:defaults[next]}); }
  function apply(event) {
    event.preventDefault();
    const next = {...form};
    if (next.period !== 'custom') { next.date_from=''; next.date_to=''; }
    const keepDetail = detail && (tab === 'events' ? next.event_id === detail : next.volunteer_id === detail);
    setParams({...next,tab,sort,...(keepDetail ? {detail} : {})});
  }
  async function exportReport(printing=false) {
    if (pending.current) return;
    pending.current=true;setBusy(true);setActionError('');
    try {
      const path = `${api}/${suffix}/${printing ? 'print' : 'export.csv'}?${queryOf({...active,sort})}`;
      if (printing) setPrintData(await client.request(path));
      else {
        const {blob,filename}=await client.download(path),url=URL.createObjectURL(blob);
        const anchor=document.createElement('a');anchor.href=url;anchor.download=filename;document.body.appendChild(anchor);anchor.click();anchor.remove();
        setTimeout(() => URL.revokeObjectURL(url),1000);
      }
    } catch (failure) { setActionError(errorText(failure)); }
    finally {pending.current=false;setBusy(false);}
  }
  return <div className="reports-page">
    <div className="report-screen">
      <PageHeading title="Reports and Statistics" eyebrow="YOUR ORGANIZATION" actions={<><button disabled={busy || !resource.data} onClick={() => exportReport()}>Download CSV</button><button disabled={busy || !resource.data} onClick={() => exportReport(true)}>Print / Save PDF</button></>}>Explore staffing, participation, recorded requests, and communication activity.</PageHeading>
      <nav className="actions report-tabs" aria-label="Report sections">{Object.entries(tabs).map(([key,label]) => <button key={key} type="button" className={key === tab ? 'primary' : ''} aria-current={key === tab ? 'page' : undefined} onClick={() => navigateTab(key)}>{label}</button>)}</nav>
      <form className="panel report-controls" onSubmit={apply}>
        <div className="section-heading"><h2>Report filters</h2><button type="button" onClick={() => {setGroupSearch('');setParams({tab,period:'all',sort:defaults[tab]});}}>Reset all filters</button></div>
        <div className="report-filter-grid">
          <Field label="Reporting period"><select value={form.period} onChange={event => setForm({...form,period:event.target.value})}>{[['7','Last 7 days'],['30','Last 30 days'],['90','Last 90 days'],['all','All time'],['custom','Custom date range']].map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
          {form.period === 'custom' && <>{['date_from','date_to'].map(key => <Field key={key} label={key === 'date_from' ? 'From date' : 'Through date'} required hint={resource.error?.fields?.[key]}><input type="date" required value={form[key]} aria-invalid={Boolean(resource.error?.fields?.[key])} onChange={event => setForm({...form,[key]:event.target.value})} /></Field>)}</>}
        </div>
        <details className="report-extra-filters"><summary>Event, volunteer, and communication filters</summary><div className="report-filter-grid">
          <Field label="Event name contains" hint="Also narrows event choices; apply to update the report."><input type="search" maxLength={200} value={form.event_q} onChange={event => setForm({...form,event_q:event.target.value})} /></Field>
          <Field label="Individual event"><select value={form.event_id} onChange={event => setForm({...form,event_id:event.target.value,role_id:''})}><option value="">All events</option>{options.data?.events.map(e => <option key={e.id} value={e.id}>{e.name} · {e.date}</option>)}</select></Field>
          <Field label="Event status"><select value={form.event_status} onChange={event => setForm({...form,event_status:event.target.value})}><option value="">All statuses</option>{['draft','open','cancelled'].map(s => <option key={s} value={s}>{statusLabel(s)}</option>)}</select></Field>
          <Field label="Position" hint="Choose an individual event to select one of its positions."><select value={form.role_id} disabled={!form.event_id} onChange={event => setForm({...form,role_id:event.target.value})}><option value="">All positions</option>{options.data?.roles.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>
          <Field label="Volunteer name contains" hint="Also narrows volunteer choices; apply to update the report."><input type="search" maxLength={200} value={form.volunteer_q} onChange={event => setForm({...form,volunteer_q:event.target.value})} /></Field>
          <Field label="Individual volunteer"><select value={form.volunteer_id} onChange={event => setForm({...form,volunteer_id:event.target.value})}><option value="">All volunteers</option>{options.data?.volunteers.map(v => <option key={v.id} value={v.id}>{v.name} · {v.status}</option>)}</select></Field>
          <Field label="Find a volunteer group" hint="Search group choices, then select a group below."><input type="search" maxLength={200} value={groupSearch} onChange={event => setGroupSearch(event.target.value)} /></Field>
          <Field label="Volunteer group"><select value={form.group_id} onChange={event => setForm({...form,group_id:event.target.value})}><option value="">All groups</option>{options.data?.groups.map(g => <option key={g.id} value={g.id}>{g.name}{g.archived ? ' · archived membership snapshot' : ''}</option>)}</select></Field>
          <Field label="Volunteer status"><select value={form.volunteer_status} onChange={event => setForm({...form,volunteer_status:event.target.value})}><option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select></Field>
          <Field label="Notification subject contains"><input type="search" maxLength={200} value={form.notification_q} onChange={event => setForm({...form,notification_q:event.target.value})} /></Field>
          <Field label="Notification type"><select value={form.notification_type} onChange={event => setForm({...form,notification_type:event.target.value})}><option value="">All types</option>{Object.entries(options.data?.notification_types || {}).map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
          <Field label="Notification channel"><select value={form.channel} onChange={event => setForm({...form,channel:event.target.value})}><option value="">All channels</option><option value="email">Email</option><option value="sms">SMS</option></select></Field>
          <Field label="Current delivery status"><select value={form.delivery_status} onChange={event => setForm({...form,delivery_status:event.target.value})}><option value="">All delivery statuses</option>{statuses.map(s => <option key={s} value={s}>{statusLabel(s)}</option>)}</select></Field>
        </div>{options.data?.has_more_events && <p>More events match. Refine the event name search to find them.</p>}{options.data?.has_more_volunteers && <p>More volunteers match. Refine the volunteer name search to find them.</p>}{options.data?.has_more_groups && <p>More groups match. Refine the group search to find them.</p>}</details>
        <button className="primary" type="submit">Apply report filters</button>
        {options.error && <p role="alert">Filter choices could not be loaded. <button type="button" onClick={options.retry}>Retry filter choices</button></p>}
      </form>
      <FormError error={actionError || (resource.error ? errorText(resource.error) : '')} />
      {resource.error ? <button onClick={resource.retry}>Retry report</button> : !resource.data ? <p role="status">Calculating report…</p> : <>
        <ReportHeader report={resource.data} />
        <div className="actions report-controls"><Field label="Sort report"><select value={sort} onChange={event => setParams({...active,tab,...(detail ? {detail} : {}),sort:event.target.value,offset:0})}>{choices[tab].map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></Field><button onClick={resource.retry}>Refresh report</button></div>
        <ReportContent report={resource.data} base={base} params={active} />
        <div className="actions report-controls"><button disabled={!resource.data.page.offset} onClick={() => setParams({...active,tab,sort,...(detail ? {detail} : {}),offset:Math.max(0,resource.data.page.offset-25)})}>Previous report page</button><span role="status">{resource.data.page.total} rows · {resource.data.page.total ? resource.data.page.offset+1 : 0}–{Math.min(resource.data.page.total,resource.data.page.offset+25)}</span><button disabled={!resource.data.page.has_more} onClick={() => setParams({...active,tab,sort,...(detail ? {detail} : {}),offset:resource.data.page.offset+25})}>Next report page</button></div>
      </>}
    </div>
    {printData && <div className="report-print"><style media="print">{'@page { size: landscape; margin: 12mm; }'}</style><ReportHeader report={printData} printing /><ReportContent report={printData} base={base} params={active} printing /></div>}
  </div>;
}

function ReportHeader({report,printing=false}) {
  const meta=report.meta;
  return <section className="report-heading panel"><h2>{meta.organization.name} · {tabs[meta.report]}{meta.detail_id ? ' detail report' : ' report'}</h2><p><strong>{meta.date_label}</strong> · Organization timezone: {meta.organization.timezone}</p><p>Generated {timestamp(meta.generated_at)} · UTC: {meta.generated_at}</p><p className="report-scope">{Object.entries(meta.filters).filter(([key,value]) => value && key in filterNames).map(([key,value]) => `${filterNames[key]}: ${meta.filter_labels[key] || value}`).join(' · ') || 'No additional filters'}</p><p>Published assignments are not attendance or actual service. Snapshot metrics describe current records; event and assignment activity follows event dates.</p>{!printing && <details><summary>Metric definitions and data limitations</summary><dl className="report-definitions">{Object.entries(meta.definitions).map(([key,value]) => <div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>{value}</dd></div>)}</dl></details>}</section>;
}

function Cards({title,items}) {
  return <section aria-label={title}><h2>{title}</h2><div className="stats-grid report-stats">{items.map(([label,value,hint]) => <article className="stat-card" key={label}><span>{label}</span><strong>{value}</strong>{hint && <small>{hint}</small>}</article>)}</div></section>;
}

function Bars({title,description,rows,label,series,printing=false,fixedMax,stacked=false}) {
  const id=useId();
  if (!rows.length) return <section className="panel"><h3>{title}</h3><p>No data in this selection.</p></section>;
  const max=fixedMax || Math.max(1,...rows.map(row => stacked ? series.reduce((total,s) => total+(Number(row[s.key]) || 0),0) : Math.max(...series.map(s => Number(row[s.key]) || 0))));
  return <figure className="panel report-chart" aria-labelledby={`${id}-title`}><figcaption><h3 id={`${id}-title`}>{title}</h3><p>{description}</p></figcaption><p className="report-legend">{series.map((s,index) => <span key={s.key}><i className={`report-swatch tone-${index}`} aria-hidden="true" />{s.label}</span>)}</p><p className="report-axis" aria-hidden="true"><span>0</span><span>{number(max)}{fixedMax === 100 ? '%' : ''}</span></p>
    {rows.map((row,index) => <div className="report-bar-row" key={row.id || row.group_id || index} tabIndex={0} role="img" aria-label={`${row[label]}: ${series.map(s => `${s.label} ${number(row[s.key])}`).join(', ')}`} title={series.map(s => `${s.label}: ${number(row[s.key])}`).join(' · ')}><span>{row[label]}</span><div className={`report-bar-track${stacked ? '' : ' grouped'}`} aria-hidden="true">{series.map((s,i) => <span key={s.key} className={`report-bar tone-${i}`} style={{width:`${100*(Number(row[s.key]) || 0)/max}%`}} />)}</div><strong>{series.map(s => number(row[s.key])).join(' / ')}</strong></div>)}
    <details open={printing || undefined}><summary>Chart data: {title}</summary><DataTable columns={[[label,'Category'],...series.map(s => [s.key,s.label])]} rows={rows} /></details>
  </figure>;
}

function DataTable({columns,rows,empty='No matching records.'}) {
  if (!rows.length) return <p>{empty}</p>;
  return <div className="table-scroll report-table"><table><thead><tr>{columns.map(([key,label]) => <th scope="col" key={key}>{label}</th>)}</tr></thead><tbody>{rows.map((row,index) => <tr key={row.id || index}>{columns.map(([key,label,render]) => <td key={key}>{render ? render(row[key],row) : row[key] == null ? 'N/A' : typeof row[key] === 'number' ? number(row[key]) : String(row[key])}</td>)}</tr>)}</tbody></table></div>;
}

function ReportContent({report,base,params,printing=false}) {
  const kind=report.meta.report, detail=report.detail;
  function detailLink(type,id) { return `?${queryOf({...params,tab:type,detail:id,[type === 'events' ? 'event_id' : 'volunteer_id']:id})}`; }
  if (kind === 'notifications') return <NotificationReport report={report} base={base} printing={printing} />;
  if (kind === 'events' && report.meta.detail_id) return detail ? <EventDetail report={report} base={base} printing={printing} /> : <EmptyState title="No event matches these filters">Reset the filters or choose another reporting period.</EmptyState>;
  if (kind === 'volunteers' && report.meta.detail_id) return detail ? <VolunteerDetail report={report} base={base} printing={printing} /> : <EmptyState title="No volunteer matches these filters">Reset the filters or choose another volunteer status.</EmptyState>;
  if (kind === 'overview' || kind === 'events') {
    const s=report.summary, p=s.period;
    return <>
      <Cards title="Current snapshot · date range does not apply" items={[["Total volunteers",number(s.snapshot.total_volunteers)],["Active volunteers",number(s.snapshot.active_volunteers)],["Inactive volunteers",number(s.snapshot.inactive_volunteers)],["Upcoming events",number(s.snapshot.upcoming_events),"Current matching events, including drafts"]]} />
      <Cards title="Selected event period" items={[["Required staffing slots",number(p.required_positions)],["Filled staffing slots",number(p.filled_positions)],["Event staffing completion",percent(p.event_staffing_completion_rate),"Events with demand that are fully staffed"],["Assignments per active volunteer",number(p.average_assignments_per_active_volunteer)],["Staffing coverage",percent(p.coverage),`${p.filled_positions} of ${p.required_positions} required slots`],["Unfilled staffing slots",number(p.unfilled_positions),"Cancelled events excluded"],["Published assignments",number(p.assignments),"Selected volunteer cohort"],["Unique volunteers assigned",number(p.unique_volunteers_assigned)],["Events in period",number(p.events)],["Past events",number(p.past_events),"By event end time; not attendance"],["Cancelled events",number(p.cancelled_events)],["Scheduled hours",number(p.scheduled_hours),"Current event durations, not hours served"]]} />
      <p className="notice">{report.meta.definitions.volunteer_filters}</p>
      <section className="panel"><h2>{kind === 'overview' ? 'Events needing volunteers' : 'Event staffing report'}</h2>{!report.rows.length ? <EmptyState title={p.events ? 'No understaffed events in this selection' : 'No events in this reporting period'} action={!printing && <Link className="button" to={`${base}/events/new`}>Create an event</Link>}>Change the filters to explore other periods. Cancelled events do not contribute to staffing demand.</EmptyState> : <EventTable rows={report.rows} link={id => detailLink('events',id)} />}</section>
      <Bars title={`Events and current staffing by event ${report.meta.trend_granularity}`} description="Current published slots grouped by event date; this is not a historical coverage snapshot." rows={report.charts.event_trends} label="month" series={[{key:'filled',label:'Filled slots'},{key:'unfilled',label:'Unfilled slots'}]} printing={printing} stacked />
      <Bars title="Staffing coverage by event priority" description="Filled slots compared with required positions; cancelled events excluded." rows={s.by_priority} label="priority" series={[{key:'filled',label:'Filled slots'},{key:'required',label:'Required slots'}]} printing={printing}/>
      <Bars title="Staffing coverage by event date" description="Slot-weighted current published coverage, from 0 to 100%. Zero staffing requirements give N/A." rows={report.charts.event_trends} label="month" series={[{key:'coverage',label:'Coverage %'}]} printing={printing} fixedMax={100} />
      <Bars title="Events and assignments over time" description="Event counts include cancellations; assignment counts exclude cancellations and follow selected volunteer filters." rows={report.charts.event_trends} label="month" series={[{key:'events',label:'Events'},{key:'assignments',label:'Assignments'}]} printing={printing} />
      <section className="panel"><h3>Most requested events</h3><DataTable rows={s.demand.most_requested_events} columns={[["name","Event"],["requesting_volunteers","Volunteers requesting"]]} empty="No active event requests in this selection."/><h3>Role demand</h3><DataTable rows={s.demand.roles} columns={[["event_name","Event"],["name","Role"],["required_positions","Positions required"],["filled_positions","Positions filled"]]}/><h3>Qualification demand</h3><p>Qualification counts describe current active profiles; they do not prove availability or full scheduling feasibility.</p><DataTable rows={s.demand.qualifications} columns={[["name","Qualification"],["required_positions","Positions requiring qualification"],["active_volunteers_with_qualification","Active volunteers with qualification"]]} empty="No explicit qualification requirements in these roles."/></section>
      <div className="actions report-controls"><Link className="button" to={`${base}/events`}>Open event management</Link><Link className="button" to={`${base}/scheduling`}>Open Scheduling</Link><Link className="button" to={`${base}/volunteers/new`}>Add a volunteer</Link></div>
    </>;
  }
  const s=report.summary;
  return <>
    <Cards title="Assignment distribution for the selected cohort" items={[["Volunteers",number(s.volunteers)],["Average assignments",number(s.average_assignments)],["Median assignments",number(s.median_assignments)],["No assignments",number(s.zero_assignments)],["Role-request match at publication",percent(s.preferences.percentage),`${s.preferences.matched} of ${s.preferences.evaluable} evaluable assignments`],["Current rule matches",number(s.current_rule_eligible_volunteers),"Volunteers matching current availability and qualifications"]]} />
    <section className="notice"><h2>Fairness and priority information</h2><p>{report.meta.definitions.fairness}</p><p><strong>Priority credits: {s.priority_credits.enabled ? "Enabled" : "Disabled · historical balances preserved"}.</strong> {s.priority_credits.reason}</p><p>{report.meta.definitions.preferences}</p></section>
    {kind === 'fairness' && <><Cards title="Eligible event requests at publication" items={[["Eligible request fulfillment",percent(s.priority_credits.eligible_request_fulfillment_rate)],["Effective credits earned",number(s.priority_credits.effective_credits_earned)],["Effective credits spent",number(s.priority_credits.effective_credits_spent)],["Fulfilled eligible requests",number(s.priority_credits.eligible_fulfilled)],["Unfulfilled eligible requests",number(s.priority_credits.eligible_unfulfilled)]]}/><Bars title="Priority credit distribution" description="Current balances for the selected volunteer cohort. Balances preserve prior event history." rows={s.priority_credits.distribution} label="credits" series={[{key:'volunteers',label:'Volunteers'}]} printing={printing}/><Bars title="Credit ledger changes over time" description="Positive and negative net ledger changes by transaction month, including corrections." rows={s.priority_credits.activity} label="month" series={[{key:'earned',label:'Positive credit changes'},{key:'spent',label:'Negative credit changes'}]} printing={printing}/><section className="panel"><h3>Repeatedly missed eligible requested events</h3><DataTable rows={s.priority_credits.repeatedly_missed} columns={[["name","Volunteer"],["missed_events","Missed eligible events"]]} empty="No volunteer has missed two eligible requested events in this selection."/><h3>Credit transaction history</h3><DataTable rows={s.priority_credits.history} columns={[["created_at","Date",timestamp],["volunteer_id","Volunteer ID"],["delta","Credit change"],["balance_after","Balance after"],["reason","Reason"]]} empty="No credit transactions in this selection."/></section></>}
    <Bars title="Assignment distribution" description="Each bar counts volunteers with that many published assignments, including zero. Equal counts alone do not establish fairness." rows={s.distribution} label="assignments" series={[{key:'volunteers',label:'Volunteers'}]} printing={printing} />
    {kind === 'fairness' && <><Bars title="Distribution among current rule matches" description="This cohort matches at least one selected event using current availability and qualifications. It is not historical eligibility or a full scheduling feasibility result." rows={s.eligible_distribution} label="assignments" series={[{key:'volunteers',label:'Volunteers'}]} printing={printing} /><Cards title="Recorded requests and group decisions" items={[["Request records",number(s.request_outcomes.requests)],["Currently matched requests",number(s.request_outcomes.currently_matched_requests)],["Pending unmatched requests",number(s.request_outcomes.pending_unmatched_requests)],["Past unmatched requests",number(s.request_outcomes.past_unmatched_requests),"No rejection outcome was recorded"],["Withdrawn requests",number(s.request_outcomes.withdrawn_requests)],["Published group approvals",number(s.published_group_approvals),`${s.active_published_group_approvals} currently active`]]} /><p>{report.meta.definitions.requests}</p></>}
    <section className="panel"><h2>{kind === 'fairness' ? 'Volunteer fairness table' : 'Volunteer participation report'}</h2><VolunteerTable rows={report.rows} link={id => detailLink('volunteers',id)} fairness={kind === 'fairness'} /></section>
    <Bars title="Participation by current volunteer group" description="Current membership is used; historical group membership is not reconstructed." rows={s.group_participation} label="group" series={[{key:'assignments',label:'Assignments'}]} printing={printing} />
    <Bars title="Volunteer assignments over time" description="Published assignments grouped by selected event dates, not attendance or completed service." rows={report.charts.assignment_trends} label="month" series={[{key:'assignments',label:'Assignments'}]} printing={printing} />
    {kind === 'fairness' && <section className="panel"><h3>Recorded published group-separation approvals</h3><DataTable rows={report.overrides} columns={[["group","Group"],["reason","Recorded reason"],["acknowledged_at","Approved at",timestamp],["revoked_at","Revoked at",timestamp]]} empty="No published group-separation approvals in these events." /><p>Other manual placements and replacement assignments have no complete audit ledger.</p></section>}
  </>;
}

function EventTable({rows,link}) {
  return <DataTable rows={rows} columns={[["name","Event",(v,r) => <Link to={link(r.id)}>{v}</Link>],["date","Local date"],["start_time","Start"],["status","Event status",statusLabel],["publication_status","Publication",(v,r) => `${statusLabel(v)}${r.newer_draft ? ' · newer draft exists' : ''}`],["required","Required slots"],["assigned","Assigned volunteers"],["filled","Filled slots"],["unfilled","Unfilled slots",(v,r) => r.understaffed ? <strong>{number(v)} · Needs volunteers</strong> : number(v)],["coverage","Coverage",percent],["selected_assignments","Selected volunteers' assignments"],["preferences","Role-request match",v => `${percent(v.percentage)} (${v.matched}/${v.evaluable} evaluable)`]]} />;
}

function VolunteerTable({rows,link,fairness=false}) {
  return <DataTable rows={rows} empty="No volunteers match these filters." columns={[["name","Volunteer",(v,r) => <Link to={link(r.id)}>{v}</Link>],["status","Current status",statusLabel],["group","Current group"],["assignments","Assignments"],["distinct_events","Distinct events"],["most_recent_event_date","Most recent event through today"],["upcoming","Upcoming assignments"],["scheduled_hours","Scheduled hours"],["current_rule_matches","Current rule matches"],["requests","Request records"],...(fairness ? [["currently_matched_requests","Currently matched requests"],["pending_unmatched_requests","Pending unmatched requests"],["past_unmatched_requests","Past unmatched requests (not rejected)"],["withdrawn_requests","Withdrawn requests"]] : []),["preferences","Role-request match",v => `${percent(v.percentage)} (${v.matched}/${v.evaluable} evaluable)`],["priority_credits","Priority credits"]]} />;
}

function EventDetail({report,base,printing}) {
  const d=report.detail;
  return <><section className="panel"><h2>{d.name} · Event report</h2><p>{d.date} · {d.start_time}–{d.end_time} ({report.meta.organization.timezone}) · {statusLabel(d.status)}</p><p>{d.location} · {d.description}</p><div className="actions report-controls"><Link className="button" to={`${base}/events/${d.id}`}>Open event</Link><Link className="button" to={`${base}/scheduling`}>Open Scheduling</Link></div><DataTable rows={d.positions} columns={[["name","Position"],["required","Required slots"],["filled","Filled slots"],["unfilled","Unfilled slots"],["coverage","Coverage",percent],["preferences","Role-request match",v => `${percent(v.percentage)} (${v.matched}/${v.evaluable})`]]} /></section>
    <Bars title="Staffing by position" description="Filled and unfilled current staffing slots; cancelled events are excluded from normal coverage." rows={d.positions.filter(() => d.status !== 'cancelled')} label="name" series={[{key:'filled',label:'Filled'},{key:'unfilled',label:'Unfilled'}]} printing={printing} stacked />
    <section className="panel"><h2>Published assignments</h2><DataTable rows={d.assignments} columns={[["volunteer_name","Volunteer",(v,r) => <Link to={`${base}/volunteers/${r.volunteer_id}`}>{v}</Link>],["position","Position"],["group","Current group"],["published_at","Published at",timestamp],["source_draft_id","Published run",(v) => <Link to={`${base}/scheduling?draft=${v}`}>Open published run</Link>],["selected_volunteer","In selected volunteer cohort",v => v ? 'Yes' : 'No']]} empty="No current published assignments." /></section>
    <section className="panel"><h2>Recorded assignment changes</h2><p>Saved change/cancellation snapshots only; earlier unrecorded changes cannot be reconstructed.</p><DataTable rows={d.changes} columns={[["volunteer_name","Volunteer"],["type","Change type",statusLabel],["previous_assignment","Previous"],["updated_assignment","Updated"],["recorded_at","Recorded at",timestamp]]} /><h3>Group-separation approvals</h3><DataTable rows={d.overrides} columns={[["group","Group"],["reason","Reason"],["acknowledged_at","Approved at",timestamp],["revoked_at","Revoked at",timestamp]]} /></section>
    <NotificationReport report={{...report,...d.notifications,meta:{...report.meta,report:'notifications'}}} base={base} printing={printing} nested />
  </>;
}

function VolunteerDetail({report,base,printing}) {
  const d=report.detail;
  const days=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
  return <><section className="panel"><h2>{d.name} · Volunteer report</h2><p>Current status: {statusLabel(d.status)} · Current group: {d.group || 'No current group'}</p><Link className="button report-controls" to={`${base}/volunteers/${d.id}`}>Open volunteer profile</Link></section>
    <Cards title="Assignments in the selected event period" items={[["Published assignments",number(d.assignments)],["Distinct events",number(d.distinct_events)],["Upcoming assignments",number(d.upcoming)],["Scheduled hours",number(d.scheduled_hours),"Not actual service hours"],["Role-request match",percent(d.preferences.percentage),`${d.preferences.matched}/${d.preferences.evaluable} evaluable`],["Priority credits",number(d.priority_credits),"Current organization balance"]]} />
    <section className="panel"><h2>Relevant assignment history</h2><DataTable rows={d.assignments_detail} columns={[["event_name","Event",(v,r) => <Link to={`${base}/events/${r.event_id}`}>{v}</Link>],["date","Local date"],["position","Position"],["published_at","Published at",timestamp],["request_match_at_publication","Role-request match at publication",v => v == null ? 'N/A' : v ? 'Matched' : 'Not matched']]} /><p>Current published records only. Superseded proposals are not counted as additional assignments. Attendance was not recorded.</p></section>
    <section className="panel"><h2>Recorded requests</h2><DataTable rows={d.request_details} columns={[["event_name","Event"],["date","Event date"],["position","Requested position"],["status","Request status",statusLabel],["current_assignment_match","Current assignment match",v => v ? 'Yes' : 'No']]} /><p>{report.meta.definitions.requests}</p></section>
    <section className="panel"><h2>Current availability, qualifications, and communication preferences</h2><p>Current qualifications: {d.qualifications.join(', ') || 'None recorded'}</p><p>Email notifications: {d.communication_preferences.email_enabled ? 'Enabled' : 'Opted out'} · SMS consent: {d.communication_preferences.sms_consent ? 'Granted' : 'Not granted'}</p><DataTable rows={d.availability.map((a,i) => ({id:i,day:a.date || days[a.weekday],intervals:a.intervals.length ? a.intervals.map(v => `${v.start_time}–${v.end_time}`).join(', ') : 'Unavailable'}))} columns={[["day","Weekday / exception date"],["intervals","Intervals"]]} empty="Availability is unknown; no definitions are recorded." /><p>These are current definitions, not historical availability confirmations.</p></section>
  </>;
}

function NotificationReport({report,base,printing=false,nested=false}) {
  const s=report.summary;
  return <><Cards title={nested ? 'Related notification activity' : 'Communication activity in the selected period'} items={[["Notifications created",number(s.notifications_created)],["Notification recipients",number(s.notification_recipients),"One notification/volunteer pair across channels"],["Unique volunteers",number(s.unique_volunteers)],["Channel deliveries authorized",number(s.channel_deliveries)],["Delivery attempts",number(s.delivery_attempts),`${s.live_attempts} live; ${s.simulated_attempts} simulated`],["Pending / sending",`${s.pending} / ${s.sending}`],["Provider accepted",number(s.provider_accepted),"Live acceptance is not confirmed delivery"],["Confirmed deliveries",number(s.confirmed_deliveries)],["Failed deliveries",number(s.failed)],["Blocked / uncertain",`${s.blocked} / ${s.uncertain}`],["Simulated deliveries",number(s.simulated),"Never counted as sent or delivered"],["Cancelled notifications",number(s.cancelled_notifications)],["Live recipient acceptance rate",percent(s.recipient_acceptance_rate),`${s.live_successful_recipients}/${s.live_recipient_count} unique live recipients`],["Live recipient confirmation rate",percent(s.recipient_confirmation_rate),`${s.live_confirmed_recipients}/${s.live_recipient_count} unique live recipients`]]} />
    <p className="notice">{report.meta.definitions.notifications} {report.meta.definitions.notification_success}</p><p>{report.meta.definitions.notification_filters}</p>
    <section className="panel"><h2>{nested ? 'Relevant notification records' : 'Notification activity report'}</h2>{report.rows.length ? <DataTable rows={report.rows} columns={[["subject","Notification",(v,r) => <Link to={`${base}/notifications?id=${r.id}`}>{v}</Link>],["type","Type",statusLabel],["status","Current notification status",statusLabel],["created_at","Created at",timestamp],["created_in_period","Created in range",v => v ? 'Yes' : 'Older record; activity in range'],["recipients","Recipients authorized in range"],["attempts","Attempts in range"],["provider_accepted","Provider accepted"],["confirmed_deliveries","Confirmed deliveries"],["simulated","Simulated"]]} /> : <EmptyState title="No notification activity in this selection" action={!printing && <Link className="button" to={`${base}/notifications`}>Open Notifications</Link>}>Simulated and live activity will appear here when it is recorded.</EmptyState>}</section>
    <Bars title="Communication activity over time" description="Created notifications, authorized channel deliveries, and processing attempts have distinct timestamp bases." rows={report.activity} label="month" series={[{key:'notifications_created',label:'Notifications created'},{key:'deliveries_authorized',label:'Deliveries authorized'},{key:'attempts',label:'Attempts'}]} printing={printing} />
    <div className="report-breakdowns"><section className="panel"><h3>By notification type · created in range</h3><DataTable rows={report.by_type} columns={[["name","Type"],["count","Notifications"]]} /></section><section className="panel"><h3>By communication channel · authorized in range</h3><DataTable rows={report.by_channel} columns={[["channel","Channel"],["count","Channel deliveries"]]} /></section><section className="panel"><h3>By current delivery status</h3><DataTable rows={report.by_status} columns={[["status","Status",statusLabel],["count","Channel deliveries"]]} /></section><section className="panel"><h3>By explicitly linked event</h3><DataTable rows={report.by_event} columns={[["event_name","Event",(v,r) => <Link to={`${base}/events/${r.event_id}`}>{v}</Link>],["notifications_created","Created"],["channel_deliveries","Authorized"],["attempts","Attempts"]]} /></section></div>
  </>;
}
