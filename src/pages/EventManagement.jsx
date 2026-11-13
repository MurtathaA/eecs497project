import { useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { EventRequests } from "./VolunteerPortal.jsx";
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

export function EventDirectory() {
  const { organizationId } = useOutletContext();
  const [filters, setFilters] = useState({ q: "", status: "all", priority: "all", period: "all", date_from: "", date_to: "" });
  const [query, setQuery] = useState(filters), [offset, setOffset] = useState(0);
  const resource = useResource(`/api${base(organizationId)}?${new URLSearchParams({ ...query, limit: 50, offset })}`);
  return <>
    <PageHeading title="Events" actions={<Link className="button primary" to={`${base(organizationId)}/new`}>Create event</Link>}>Staffing numbers describe requirements, not assignments.</PageHeading>
    <form className="event-filters" onSubmit={(event) => { event.preventDefault(); setQuery({ ...filters }); setOffset(0); }}>
      <Field label="Search events"><input maxLength={200} value={filters.q} onChange={(event) => setFilters({ ...filters, q: event.target.value })} /></Field>
      {[["status", "Event status", ["all", "draft", "open", "cancelled"]], ["priority", "Priority", ["all", "low", "medium", "high"]], ["period", "Date period", ["all", "upcoming", "past"]]].map(([key, label, choices]) => <Field key={key} label={label}><select value={filters[key]} onChange={(event) => setFilters({ ...filters, [key]: event.target.value })}>{choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}</select></Field>)}
      {[['date_from', 'From date'], ['date_to', 'Through date']].map(([key, label]) => <Field key={key} label={label}><input type="date" value={filters[key]} onChange={(event) => setFilters({ ...filters, [key]: event.target.value })} /></Field>)}
      <button>Apply filters</button>
    </form>
    <ResourceState resource={resource}>
      {resource.data?.events.length === 0 && <p>No events found.</p>}
      <div className="organization-grid">{resource.data?.events.map((row) => <article className="organization-card" key={row.id}><h2><Link to={`${base(organizationId)}/${row.id}`}>{row.name}</Link></h2><p>{row.date} · {row.start_time}–{row.end_time} ({row.timezone})</p><p>Status: <strong>{row.status}</strong> · Priority: {row.priority}</p><p>{row.required_volunteers} volunteers required</p></article>)}</div>
      {resource.data && <div className="actions"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous page</button><span>{resource.data.page.total} events</span><button type="button" disabled={!resource.data.page.has_more} onClick={() => setOffset(offset + 50)}>Next page</button></div>}
    </ResourceState>
  </>;
}
export function EventDetailPage() {
  const { organizationId } = useOutletContext(), { eventId } = useParams();
  const resource = useResource(`/api${base(organizationId)}/${encodeURIComponent(eventId)}`);
  const row = resource.data?.event;
  return <ResourceState resource={resource}>
    <PageHeading title={row?.name} actions={<Link className="button" to={`${base(organizationId)}/${eventId}/edit`}>Edit event</Link>} />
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
    {cancelConfirm && <ConfirmDialog title="Cancel this event?" confirmLabel="Confirm event cancellation" onCancel={() => setCancelConfirm(false)} onConfirm={() => { setCancelConfirm(false); save(true); }}><p>The event and staffing requirements remain stored. No volunteer assignments will be changed.</p></ConfirmDialog>}
    {removeConfirm && <ConfirmDialog title="Remove this staffing role?" confirmLabel="Remove staffing role" onCancel={() => setRemoveConfirm(null)} onConfirm={() => removeRole(removeConfirm)}><p>Remove {removeConfirm.name} from this event when you save. Other roles remain unchanged.</p></ConfirmDialog>}
  </>;
}
