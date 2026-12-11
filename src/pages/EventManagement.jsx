import { useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { EventRequests } from "./VolunteerPortal.jsx";
import { WorkflowNotificationOffers } from "./Notifications.jsx";
import { QualificationPicker } from "./ReadinessManagement.jsx";
import { useAuth } from "../auth/Auth.jsx";
import { message, ResourceState, useResource } from "../api/resources.jsx";
import { ConfirmDialog, Field, FormError, PageHeading } from "../components/UI.jsx";

const base = (org) => `/organizations/${encodeURIComponent(org)}/events`;
const blankRole = () => ({ key: crypto.randomUUID(), name: "", description: "", required_count: 1, required_qualification_ids: [], eligibility_description: "", eligibility_reviewed: false });
const values = (row) => ({ name: row?.name ?? "", description: row?.description ?? "", location: row?.location ?? "", date: row?.date ?? "",
  start_time: row?.start_time ?? "09:00", end_time: row?.end_time ?? "12:00", status: row?.status ?? "draft", priority: row?.priority ?? "medium",
  roles: row?.roles.map((role) => ({ ...role, key: role.id, description: role.description ?? "", eligibility_description: role.eligibility_description ?? "" })) ?? [blankRole()] });
const definitions = [["name", "Event name", "text", 200], ["description", "Description", "textarea", 5000], ["date", "Event date", "date"], ["start_time", "Start time", "time"], ["end_time", "End time", "time"], ["location", "Location", "text", 300]];

function organizationDate(timezone) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date()).map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}
function EventCalendar({ rows, base, month, today }) {
  const year = month.getFullYear(), index = month.getMonth();
  const offset = (new Date(year, index, 1).getDay() + 6) % 7;
  const total = Math.ceil((offset + new Date(year, index + 1, 0).getDate()) / 7) * 7;
  const dateKey = (day) => `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
  const byDay = new Map();
  for (const event of rows) byDay.set(event.date, [...(byDay.get(event.date) || []), event]);
  return <div className="calendar-scroll" role="region" aria-label="Event calendar" tabIndex={0}>
    <div className="calendar-grid">
      {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(label => <div className="calendar-day-label" key={label}>{label}</div>)}
      {Array.from({ length: total }, (_, n) => {
        const day = new Date(year, index, n - offset + 1), key = dateKey(day);
        const inMonth = day.getMonth() === index;
        const isToday = key === today;
        return <div key={key} className={`calendar-cell${inMonth ? "" : " outside-month"}${isToday ? " today" : ""}`}>
          <time dateTime={key} aria-current={isToday ? "date" : undefined}>{day.getDate()}</time>
          {inMonth && (byDay.get(key) || []).map(event => <Link key={event.id} className="calendar-event" to={`${base}/${encodeURIComponent(event.id)}`} aria-label={`${event.name}, ${event.date}, ${event.start_time.slice(0, 5)}, ${event.status}`}><small>{event.start_time.slice(0, 5)} · {event.status}</small><strong>{event.name}</strong></Link>)}
        </div>;
      })}
    </div>
  </div>;
}
export function EventDirectory() {
  const { organizationId, organization } = useOutletContext();
  const [filters, setFilters] = useState({ q: "", status: "all", priority: "all", period: "all", date_from: "", date_to: "" });
  const [query, setQuery] = useState(filters), [offset, setOffset] = useState(0);
  const [view, setView] = useState("list");
  const today = organizationDate(organization.timezone);
  const currentMonth = () => new Date(Number(today.slice(0, 4)), Number(today.slice(5, 7)) - 1, 1);
  const [month, setMonth] = useState(currentMonth);
  const basePath = base(organizationId);
  const monthStart = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-01`;
  const monthEnd = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-${String(new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()).padStart(2, "0")}`;
  const dateFrom = query.date_from && query.date_from > monthStart ? query.date_from : monthStart;
  const dateTo = query.date_to && query.date_to < monthEnd ? query.date_to : monthEnd;
  const outsideRange = view === "calendar" && dateFrom > dateTo;
  const limit = view === "calendar" ? 100 : 50;
  const params = view === "calendar" ? { ...query, date_from: outsideRange ? monthStart : dateFrom, date_to: outsideRange ? monthEnd : dateTo, limit, offset } : { ...query, limit, offset };
  const resource = useResource(`/api${basePath}?${new URLSearchParams(params)}`);
  const rows = outsideRange ? [] : resource.data?.events || [];
  function changeMonth(value) { setMonth(value); setOffset(0); }
  return <>
    <PageHeading eyebrow="PLAN YOUR COMMUNITY'S WORK" title="Events" actions={<Link className="button primary" to={`${basePath}/new`}>Create event</Link>}>Manage event details, volunteer roles, and scheduling requirements. All dates and times use {organization.timezone}.</PageHeading>
    <div className="view-bar"><div className="segmented" role="group" aria-label="Event view"><button type="button" aria-pressed={view === "list"} onClick={() => { setView("list"); setOffset(0); }}>List view</button><button type="button" aria-pressed={view === "calendar"} onClick={() => { setView("calendar"); setOffset(0); }}>Calendar view</button></div><span className="muted">Requirements shown here are not confirmed assignments.</span></div>
    <form className="event-filters panel" onSubmit={(event) => { event.preventDefault(); setQuery({ ...filters }); setOffset(0); }}>
      <Field label="Search events"><input maxLength={200} value={filters.q} onChange={(event) => setFilters({ ...filters, q: event.target.value })} /></Field>
      {[["status", "Event status", ["all", "draft", "open", "cancelled"]], ["priority", "Priority", ["all", "low", "medium", "high"]], ["period", "Date period", ["all", "upcoming", "past"]]].map(([key, label, choices]) => <Field key={key} label={label}><select value={filters[key]} onChange={(event) => setFilters({ ...filters, [key]: event.target.value })}>{choices.map(choice => <option key={choice} value={choice}>{choice}</option>)}</select></Field>)}
      {[["date_from", "From date"], ["date_to", "Through date"]].map(([key, label]) => <Field key={key} label={label}><input type="date" min={key === "date_to" ? filters.date_from : undefined} max={key === "date_from" ? filters.date_to : undefined} value={filters[key]} onChange={(event) => setFilters({ ...filters, [key]: event.target.value })} /></Field>)}
      <button>Apply filters</button>
    </form>
    {view === "calendar" && <div className="calendar-toolbar"><button type="button" onClick={() => changeMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}>Previous month</button><h2 aria-live="polite">{month.toLocaleDateString("en-US", { month: "long", year: "numeric" })}</h2><div className="actions"><button type="button" onClick={() => changeMonth(currentMonth())}>Today</button><button type="button" onClick={() => changeMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}>Next month</button></div></div>}
    <ResourceState resource={resource}>
      {view === "list" ? <section className="panel">
        <div className="section-heading"><h2>Event directory</h2><span className="muted">{resource.data?.page.total} matching events</span></div>
        {rows.length ? <div className="event-preview-list">{rows.map(row => <Link className="event-preview" aria-label={row.name} to={`${basePath}/${encodeURIComponent(row.id)}`} key={row.id}><span className="date-tile"><small>{new Date(`${row.date}T12:00:00`).toLocaleDateString("en-US", { month: "short" })}</small><strong>{Number(row.date.slice(-2))}</strong></span><span className="preview-content"><strong>{row.name}</strong><span>{row.start_time.slice(0, 5)}–{row.end_time.slice(0, 5)} · {row.location}</span><span>{row.required_volunteers} volunteers required · {row.priority} priority</span></span><span className={`badge badge-${row.status}`}>{row.status}</span></Link>)}</div> : <p>No events found.</p>}
        {resource.data && <div className="actions list-pagination"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous page</button><span>{resource.data.page.total} events</span><button type="button" disabled={!resource.data.page.has_more} onClick={() => setOffset(offset + 50)}>Next page</button></div>}
      </section> : <section className="panel">
        <EventCalendar rows={rows} base={basePath} month={month} today={today} />
        <p className="calendar-note" role="status">{outsideRange ? 0 : resource.data?.page.total} matching events this month. Events reflect the selected status, priority, and date filters.</p>
        {!outsideRange && resource.data && <div className="actions list-pagination"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - limit))}>Previous calendar page</button><span>Showing {rows.length ? offset + 1 : 0}–{offset + rows.length} of {resource.data.page.total}</span><button type="button" disabled={!resource.data.page.has_more} onClick={() => setOffset(offset + limit)}>Next calendar page</button></div>}
      </section>}
    </ResourceState>
  </>;
}

export function EventDetailPage() {
  const { organizationId } = useOutletContext(), { eventId } = useParams();
  const resource = useResource(`/api${base(organizationId)}/${encodeURIComponent(eventId)}`);
  const row = resource.data?.event;
  return <ResourceState resource={resource}>
    <PageHeading title={row?.name} actions={<Link className="button" to={`${base(organizationId)}/${eventId}/edit`}>Edit event</Link>} />
    {row?.notification_contexts?.length > 0 && <WorkflowNotificationOffers contexts={row.notification_contexts} />}
    {import.meta.env.DEV && row?.status === 'open' && <section className="panel"><h2>Contact volunteers about this event</h2><div className="actions"><Link className="button" to={`/organizations/${encodeURIComponent(organizationId)}/notifications?compose=1&type=event_reminder&event=${row.id}`}>Send event reminders</Link>{row.roles.map(role => <Link className="button" key={role.id} to={`/organizations/${encodeURIComponent(organizationId)}/notifications?compose=1&type=replacement_request&event=${row.id}&role=${role.id}`}>Contact eligible replacements for {role.name}</Link>)}</div><p>Review recipients and personalized messages before sending. Replacement requests do not assign volunteers.</p></section>}
    <section className="panel"><p>{row?.description}</p><p>{row?.date} · {row?.start_time}–{row?.end_time} ({row?.timezone})</p><p>Location: {row?.location}</p><p>Status: <strong>{row?.status}</strong> · Priority: {row?.priority}</p><h2>Staffing requirements</h2><ul>{row?.roles.map((role) => <li key={role.id}><strong>{role.name}</strong>: {role.required_count} volunteers required{role.description && <p>{role.description}</p>}<p>Required qualifications: {role.required_qualifications?.map((item) => item.name).join(", ") || "None"}</p>{role.eligibility_description && <p>Eligibility notes: {role.eligibility_description} · Coordinator translation review: {role.eligibility_reviewed ? "confirmed" : "needed"}</p>}</li>)}</ul><p><Link to={`/organizations/${encodeURIComponent(organizationId)}/scheduling`}>View schedules and confirmed assignments</Link></p><Link to={base(organizationId)}>Back to events</Link></section>
    {row && <EventRequests organizationId={organizationId} eventId={row.id} />}
  </ResourceState>;
}
export function EventEditor({ editing = false }) {
  const { organizationId } = useOutletContext(), { eventId } = useParams();
  return editing ? <ExistingEvent key={eventId} organizationId={organizationId} eventId={eventId} /> : <NewEvent key={organizationId} organizationId={organizationId} />;
}
function NewEvent({ organizationId }) {
  const resource = useResource(`/api/organizations/${encodeURIComponent(organizationId)}`);
  return <ResourceState resource={resource}>{resource.data && <EventForm organizationId={organizationId} timezone={resource.data.organization.timezone} />}</ResourceState>;
}
function ExistingEvent({ organizationId, eventId }) {
  const resource = useResource(`/api${base(organizationId)}/${encodeURIComponent(eventId)}`);
  return <ResourceState resource={resource}>{resource.data && <EventForm organizationId={organizationId} timezone={resource.data.event.timezone} row={resource.data.event} />}</ResourceState>;
}
function EventForm({ organizationId, timezone, row }) {
  const { client } = useAuth(), navigate = useNavigate();
  const [form, setForm] = useState(() => values(row));
  const [revision, setRevision] = useState(row?.revision), [originalStatus, setOriginalStatus] = useState(row?.status);
  const [removed, setRemoved] = useState([]), [draft, setDraft] = useState(null);
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [errors, setErrors] = useState({});
  const [conflict, setConflict] = useState(false), [creationConflict, setCreationConflict] = useState(false);
  const [cancelConfirm, setCancelConfirm] = useState(false), [removeConfirm, setRemoveConfirm] = useState(null);
  const pending = useRef(false);
  const path = `${base(organizationId)}${row ? `/${row.id}` : ""}`;
  function roleChange(key, field, value) { setForm({ ...form, roles: form.roles.map((role) => role.key === key ? { ...role, [field]: value, ...(["eligibility_description", "required_qualification_ids"].includes(field) ? { eligibility_reviewed: false } : {}) } : role) }); }
  async function save(confirmed = false) {
    if (pending.current || conflict || creationConflict) return;
    if (form.status === "cancelled" && originalStatus !== "cancelled" && !confirmed) { setCancelConfirm(true); return; }
    pending.current = true; setBusy(true); setError(""); setErrors({});
    const roles = form.roles.map((role) => ({ name: role.name, description: role.description, required_count: Number(role.required_count), required_qualification_ids: role.required_qualification_ids ?? [], eligibility_description: role.eligibility_description ?? "", eligibility_reviewed: role.eligibility_reviewed ?? false, ...(role.id ? { id: role.id } : {}) }));
    try {
      const result = await client.request(`/api${path}`, { method: row ? "PATCH" : "POST", headers: row ? {} : { "Idempotency-Key": requestKey }, body: { ...form, roles, ...(row ? { revision, remove_role_ids: removed } : {}), ...(confirmed ? { confirm_cancel: true } : {}) } });
      navigate(`${base(organizationId)}/${result.event.id}`, { replace: true });
    } catch (failure) {
      setErrors(failure.fields || {}); setConflict(failure.code === "stale_revision"); setCreationConflict(failure.code === "idempotency_conflict");
      setError(failure.code === "stale_revision" ? "Another coordinator changed this event or its roles. Reload the latest version. Your draft is preserved." : failure.code === "idempotency_conflict" ? "This request already saved different values. Review the directory before starting another request." : failure.code === "validation_error" ? "Check the highlighted event and role fields." : message(failure));
    } finally { pending.current = false; setBusy(false); }
  }
  async function reload() {
    if (pending.current) return;
    pending.current = true; setBusy(true);
    try {
      const { event } = await client.request(`/api${path}`);
      setDraft(form); setForm(values(event)); setRevision(event.revision); setOriginalStatus(event.status); setRemoved([]); setConflict(false); setError(""); setErrors({});
    } catch (failure) { setError(message(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  function removeRole(role) {
    setForm({ ...form, roles: form.roles.filter((item) => item.key !== role.key) });
    if (role.id) setRemoved([...removed, role.id]);
    setRemoveConfirm(null);
  }
  return <>
    <PageHeading title={row ? "Edit event" : "Create event"}>All dates and times are local to {timezone}. Same-day events only; ambiguous/nonexistent DST times are rejected.</PageHeading>
    <form className="panel organization-form" onSubmit={(event) => { event.preventDefault(); save(); }} aria-busy={busy}>
      <FormError error={error} />
      {errors.roles && <p role="alert">{errors.roles}</p>}{errors.confirm_cancel && <p role="alert">{errors.confirm_cancel}</p>}
      {conflict && <button type="button" disabled={busy} onClick={reload}>Reload latest event</button>}
      {creationConflict && <button type="button" onClick={() => { setRequestKey(crypto.randomUUID()); setCreationConflict(false); setError(""); }}>Start a new creation request</button>}
      {draft && <details><summary>View previous unsaved draft</summary><p>{draft.name} · {draft.date} · {draft.start_time}–{draft.end_time} ({timezone})</p><p>{draft.description}</p><p>{draft.location} · {draft.status} · {draft.priority}</p><ul>{draft.roles.map((role) => <li key={role.key}>{role.name}: {role.required_count} required · {role.description}</li>)}</ul></details>}
      <fieldset disabled={busy}>
        {definitions.map(([key, label, type, maxLength]) => <Field key={key} label={label} required={key !== "description"} hint={errors[key]}>
          {type === "textarea" ? <textarea value={form[key]} maxLength={maxLength} onChange={(event) => setForm({ ...form, [key]: event.target.value })} /> : <input type={type} step={type === "time" ? "0.000001" : undefined} value={form[key]} maxLength={maxLength} required={key !== "description"} aria-invalid={Boolean(errors[key])} onChange={(event) => setForm({ ...form, [key]: event.target.value })} />}
        </Field>)}
        {[['status','Event status',['draft','open','cancelled']],['priority','Priority',['low','medium','high']]].map(([key,label,choices]) => <Field key={key} label={label} hint={errors[key]}><select value={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.value })}>{choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}</select></Field>)}
        <h2>Staffing requirements</h2>
        {form.roles.map((role, index) => <fieldset className="role-editor" key={role.key}><legend>Role {index + 1}</legend>
          <Field label={`Role ${index + 1} name`} required hint={errors[`roles.${index}.name`] || errors[`roles.${index}.id`]}><input value={role.name} maxLength={200} required onChange={(event) => roleChange(role.key, "name", event.target.value)} /></Field>
          <Field label={`Role ${index + 1} required count`} required hint={errors[`roles.${index}.required_count`]}><input type="number" min="1" max="1000000" step="1" required value={role.required_count} onChange={(event) => roleChange(role.key, "required_count", event.target.value)} /></Field>
          <Field label={`Role ${index + 1} description`} hint={errors[`roles.${index}.description`]}><textarea maxLength={5000} value={role.description} onChange={(event) => roleChange(role.key, "description", event.target.value)} /></Field>
          <QualificationPicker organizationId={organizationId} ids={role.required_qualification_ids ?? []} known={role.required_qualifications ?? []} label={`Role ${index + 1} qualifications`} error={errors[`roles.${index}.required_qualification_ids`]} disabled={busy} onChange={(ids) => roleChange(role.key, "required_qualification_ids", ids)} />
          <Field label={`Role ${index + 1} eligibility notes`} hint={errors[`roles.${index}.eligibility_description`] || "Eligibility text remains unresolved until selected requirements are reviewed. Use the general description for informational instructions."}><textarea maxLength={5000} value={role.eligibility_description ?? ""} onChange={(event) => roleChange(role.key, "eligibility_description", event.target.value)} /></Field>
          <label className="qualification-choice"><input type="checkbox" checked={role.eligibility_reviewed ?? false} onChange={(event) => roleChange(role.key, "eligibility_reviewed", event.target.checked)} /> Role {index + 1}: all eligibility notes are covered by selected qualifications</label>
          <button type="button" disabled={form.roles.length <= 1} onClick={() => role.id ? setRemoveConfirm(role) : removeRole(role)}>Remove role {index + 1}</button>
        </fieldset>)}
        <button type="button" disabled={form.roles.length >= 100} onClick={() => setForm({ ...form, roles: [...form.roles, blankRole()] })}>Add staffing role</button>
      </fieldset>
      <div className="actions"><button className="primary" disabled={busy || conflict || creationConflict}>{busy ? "Saving…" : "Save event"}</button><Link className="button" to={row ? path : base(organizationId)}>Cancel</Link></div>
    </form>
    {cancelConfirm && <ConfirmDialog title="Cancel this event?" confirmLabel="Confirm event cancellation" onCancel={() => setCancelConfirm(false)} onConfirm={() => { setCancelConfirm(false); save(true); }}><p>The event and staffing requirements remain stored. Current published commitments for this event will be released. Published run history and a snapshot of affected volunteers are preserved. You can review a cancellation notification after saving; no messages are sent automatically.</p></ConfirmDialog>}
    {removeConfirm && <ConfirmDialog title="Remove this staffing role?" confirmLabel="Remove staffing role" onCancel={() => setRemoveConfirm(null)} onConfirm={() => removeRole(removeConfirm)}><p>Remove {removeConfirm.name} from this event when you save. Other roles remain unchanged.</p></ConfirmDialog>}
  </>;
}
