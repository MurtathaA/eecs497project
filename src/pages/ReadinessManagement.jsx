// Time inputs display milliseconds; retain the original precision in form state until edited.
const timeInputValue=value=>value.replace(/(\.\d{3})\d+$/,'$1');
import { useState, useRef } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { useAuth } from "../auth/Auth.jsx";
import { message, ResourceState, useResource } from "../api/resources.jsx";
import { Field, FormError, PageHeading } from "../components/UI.jsx";

const base = (org) => `/organizations/${encodeURIComponent(org)}`;
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
function Pager({ page, offset, setOffset }) {
  return <div className="actions"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous page</button><span>{page.total} records</span><button type="button" disabled={!page.has_more} onClick={() => setOffset(offset + 50)}>Next page</button></div>;
}
export function QualificationPicker({ organizationId, ids, onChange, known = [], label = "Qualifications", error, disabled }) {
  const [offset, setOffset] = useState(0), [search, setSearch] = useState("");
  const resource = useResource(`/api${base(organizationId)}/qualifications?${new URLSearchParams({ q: search, offset, limit: 50 })}`);
  return <section className="panel"><h3>{label}</h3><p>{ids.length} selected. Selections on other pages remain selected.</p>{known.length > 0 && <p>Previously recorded: {known.map((item) => item.name).join(", ")}</p>}
    <Field label={`${label} search`}><input disabled={disabled} value={search} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} /></Field>
    {error && <p role="alert">{error}</p>}<ResourceState resource={resource}>
      {resource.data?.qualifications.length === 0 && <p>No qualifications found. Create definitions in the qualification catalog.</p>}
      {resource.data?.qualifications.map((item) => <label className="qualification-choice" key={item.id}><input type="checkbox" disabled={disabled} checked={ids.includes(item.id)} onChange={(event) => onChange(event.target.checked ? [...ids, item.id] : ids.filter((id) => id !== item.id))} /> {item.name}</label>)}
      {resource.data && <Pager page={resource.data.page} offset={offset} setOffset={setOffset} />}
    </ResourceState>
  </section>;
}
export function QualificationCatalog() {
  const { organizationId } = useOutletContext();
  const [offset, setOffset] = useState(0), [search, setSearch] = useState("");
  const resource = useResource(`/api${base(organizationId)}/qualifications?${new URLSearchParams({ q: search, offset, limit: 50 })}`);
  return <><PageHeading title="Qualification catalog" actions={<Link className="button primary" to={`${base(organizationId)}/qualifications/new`}>Create qualification</Link>}>Qualifications are coordinator-attested, not independently verified certifications.</PageHeading>
    <Field label="Search qualifications"><input value={search} maxLength={200} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} /></Field>
    <ResourceState resource={resource}>{resource.data?.qualifications.length === 0 && <p>No qualifications defined.</p>}<div className="organization-grid">{resource.data?.qualifications.map((item) => <article className="organization-card" key={item.id}><h2>{item.name}</h2><p>{item.description}</p><Link className="button" to={`${base(organizationId)}/qualifications/${item.id}/edit`}>Edit {item.name}</Link></article>)}</div>{resource.data && <Pager page={resource.data.page} offset={offset} setOffset={setOffset} />}</ResourceState>
  </>;
}
export function QualificationEditor({ editing = false }) {
  const { organizationId } = useOutletContext(), { qualificationId } = useParams();
  return editing ? <ExistingQualification organizationId={organizationId} id={qualificationId} /> : <QualificationForm organizationId={organizationId} />;
}
function ExistingQualification({ organizationId, id }) {
  const resource = useResource(`/api${base(organizationId)}/qualifications/${encodeURIComponent(id)}`);
  return <ResourceState resource={resource}>{resource.data && <QualificationForm key={id} organizationId={organizationId} row={resource.data.qualification} />}</ResourceState>;
}
function QualificationForm({ organizationId, row }) {
  const { client } = useAuth(), navigate = useNavigate();
  const [form, setForm] = useState({ name: row?.name ?? "", description: row?.description ?? "" }), [revision, setRevision] = useState(row?.revision);
  const [key, setKey] = useState(() => crypto.randomUUID()), [busy, setBusy] = useState(false), [error, setError] = useState(""), [conflict, setConflict] = useState(false), [draft, setDraft] = useState(null);
  const pending = useRef(false), path = `${base(organizationId)}/qualifications${row ? `/${row.id}` : ""}`;
  async function save(event) {
    event.preventDefault(); if (pending.current || conflict) return;
    pending.current = true; setBusy(true); setError("");
    try { await client.request(`/api${path}`, { method: row ? "PATCH" : "POST", headers: row ? {} : { "Idempotency-Key": key }, body: { ...form, ...(row ? { revision } : {}) } }); navigate(`${base(organizationId)}/qualifications`); }
    catch (failure) { setConflict(failure.code === "stale_revision"); setError(failure.code === "duplicate_qualification" ? "A qualification with this name already exists." : failure.code === "idempotency_conflict" ? "This request already saved different values. Review the catalog before creating another definition." : failure.code === "stale_revision" ? "Another coordinator changed this qualification. Reload before saving." : failure.code === "validation_error" ? Object.values(failure.fields || {}).join(" ") : message(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  async function reload() {
    setBusy(true); try { const result = await client.request(`/api${path}`); setDraft(form); setForm({ name: result.qualification.name, description: result.qualification.description ?? "" }); setRevision(result.qualification.revision); setConflict(false); setError(""); } catch (failure) { setError(message(failure)); } finally { setBusy(false); }
  }
  return <><PageHeading title={row ? "Edit qualification" : "Create qualification"} /><form className="panel organization-form" onSubmit={save}><FormError error={error} />{conflict && <button type="button" disabled={busy} onClick={reload}>Reload latest qualification</button>}{draft && <details><summary>Previous unsaved draft</summary><p>{draft.name}: {draft.description}</p></details>}
    <Field label="Qualification name" required><input maxLength={200} value={form.name} required disabled={busy} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field><Field label="Qualification description"><textarea maxLength={5000} value={form.description} disabled={busy} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
    <button className="primary" disabled={busy || conflict}>{busy ? "Saving…" : "Save qualification"}</button> <Link to={`${base(organizationId)}/qualifications`}>Cancel</Link>
  </form></>;
}
export function VolunteerReadiness({ kind }) {
  const { organizationId } = useOutletContext(), { recordId } = useParams();
  const resource = useResource(`/api${base(organizationId)}/volunteers/${encodeURIComponent(recordId)}/${kind}`);
  return <ResourceState resource={resource}>{resource.data && <VolunteerReadinessForm key={`${recordId}-${kind}`} organizationId={organizationId} volunteerId={recordId} kind={kind} initial={resource.data} />}</ResourceState>;
}
const availabilityValues = (data) => ({ weekly: data.weekly.map(({ weekday, intervals }) => ({ weekday, intervals })), exceptions: data.exceptions.map(({ date, intervals }) => ({ date, intervals })) });
function AvailabilitySummary({ data }) {
  return <ul>{data.weekly.map((day) => <li key={day.weekday}>{DAYS[day.weekday]}: {day.intervals.map((interval) => `${interval.start_time}–${interval.end_time}`).join(", ") || "Unavailable"}</li>)}{data.exceptions.map((day) => <li key={day.date}>{day.date}: {day.intervals.map((interval) => `${interval.start_time}–${interval.end_time}`).join(", ") || "Unavailable"}</li>)}</ul>;
}
export function VolunteerReadinessForm({ organizationId, volunteerId, kind, initial, portal = false }) {
  const { client } = useAuth();
  const [snapshot, setSnapshot] = useState(initial), [form, setForm] = useState(() => kind === "availability" ? availabilityValues(initial) : { qualification_ids: initial.qualification_ids });
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [conflict, setConflict] = useState(false), [draft, setDraft] = useState(null), [notice, setNotice] = useState("");
  const pending = useRef(false), path = portal ? `/api${base(organizationId)}/portal/profiles/${volunteerId}/availability` : `/api${base(organizationId)}/volunteers/${volunteerId}/${kind}`;
  async function save(event) {
    event.preventDefault(); if (pending.current || conflict) return;
    pending.current = true; setBusy(true); setError(""); setNotice("");
    try { const result = await client.request(path, { method: "PATCH", body: { revision: snapshot.revision, ...form } }); setSnapshot(result); setForm(kind === "availability" ? availabilityValues(result) : { qualification_ids: result.qualification_ids }); setNotice("Changes saved."); }
    catch (failure) { setConflict(failure.code === "stale_revision"); setError(failure.code === "stale_revision" ? (portal ? "This volunteer profile changed. Reload the latest version. Your draft is preserved." : "Another coordinator changed this volunteer. Reload the latest version. Your draft is preserved.") : failure.code === "validation_error" ? Object.values(failure.fields || {}).join(" ") : message(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  async function reload() {
    if (pending.current) return; pending.current = true; setBusy(true);
    try { const result = await client.request(path); setDraft(form); setSnapshot(result); setForm(kind === "availability" ? availabilityValues(result) : { qualification_ids: result.qualification_ids }); setConflict(false); setError(""); setNotice(""); }
    catch (failure) { setError(message(failure)); } finally { pending.current = false; setBusy(false); }
  }
  return <><PageHeading title={kind === "availability" ? "Volunteer availability" : "Volunteer qualifications"}>{kind === "availability" ? `Organization timezone: ${snapshot.timezone}. Date exceptions replace the weekly rule. Empty intervals mean unavailable.` : "Coordinator-attested qualifications. No independent verification or expiration tracking is implemented."}</PageHeading>
    <Link to={portal ? `${base(organizationId)}/portal?profile=${volunteerId}` : `${base(organizationId)}/volunteers/${volunteerId}`}>{portal ? "Back to dashboard" : "Back to volunteer"}</Link>
    <form className="panel organization-form" onSubmit={save}><FormError error={error} />{notice && <p role="status">{notice}</p>}{conflict && <button type="button" disabled={busy} onClick={reload}>Reload latest volunteer data</button>}
      {draft && <details><summary>Previous unsaved draft</summary>{kind === "availability" ? <AvailabilitySummary data={draft} /> : <><p>{draft.qualification_ids.length} qualifications were selected. Review the current selection before saving again.</p><button type="button" disabled={busy} onClick={() => setForm({ qualification_ids: [...draft.qualification_ids] })}>Restore previous unsaved selection</button></>}</details>}
      <fieldset disabled={busy}>{kind === "availability" ? <AvailabilityFields form={form} setForm={setForm} /> : <QualificationPicker key={snapshot.revision} organizationId={organizationId} ids={form.qualification_ids} known={snapshot.qualifications} onChange={(qualification_ids) => setForm({ qualification_ids })} />}</fieldset>
      <button className="primary" disabled={busy || conflict}>{busy ? "Saving…" : "Save changes"}</button>
    </form>
  </>;
}
function AvailabilityFields({ form, setForm }) {
  const [newDate, setNewDate] = useState("");
  function intervals(section, index, list) { setForm({ ...form, [section]: form[section].map((day, i) => i === index ? { ...day, intervals: list } : day) }); }
  function renderIntervals(section, day, index, label) {
    return <fieldset className="role-editor" key={section === "weekly" ? day.weekday : day.date}><legend>{label}</legend>{day.intervals.length === 0 && <p>Unavailable for this {section === "weekly" ? "weekday" : "date"}.</p>}
      {day.intervals.map((interval, number) => <div className="actions" key={number}><Field label={`${label} interval ${number + 1} start`}><input type="time" step="0.000001" required value={timeInputValue(interval.start_time)} onChange={(event) => intervals(section, index, day.intervals.map((old, i) => i === number ? { ...old, start_time: event.target.value } : old))} /></Field><Field label={`${label} interval ${number + 1} end`}><input type="time" step="0.000001" required value={timeInputValue(interval.end_time)} onChange={(event) => intervals(section, index, day.intervals.map((old, i) => i === number ? { ...old, end_time: event.target.value } : old))} /></Field><button type="button" onClick={() => intervals(section, index, day.intervals.filter((_, i) => i !== number))}>Remove {label} interval {number + 1}</button></div>)}
      <button type="button" disabled={day.intervals.length >= 24} onClick={() => intervals(section, index, [...day.intervals, { start_time: "09:00", end_time: "17:00" }])}>Add {label} interval</button>
      {section === "exceptions" && <button type="button" onClick={() => setForm({ ...form, exceptions: form.exceptions.filter((_, i) => i !== index) })}>Remove exception {day.date}</button>}
    </fieldset>;
  }
  return <><h2>Weekly availability</h2><p>No recurring days defined means unknown availability. Once any day is defined, omitted weekdays are unavailable. Adjacent intervals are not merged.</p>
    {DAYS.map((day, weekday) => <label className="qualification-choice" key={weekday}><input type="checkbox" checked={form.weekly.some((item) => item.weekday === weekday)} onChange={(event) => setForm({ ...form, weekly: event.target.checked ? [...form.weekly, { weekday, intervals: [] }].sort((a,b) => a.weekday-b.weekday) : form.weekly.filter((item) => item.weekday !== weekday) })} /> Define {day}</label>)}
    {form.weekly.map((day, index) => renderIntervals("weekly", day, index, DAYS[day.weekday]))}
    <h2>Date-specific exceptions</h2><p>An empty exception blocks the entire date; removing it restores the recurring rule.</p>
    <Field label="New exception date"><input type="date" value={newDate} onChange={(event) => setNewDate(event.target.value)} /></Field><button type="button" disabled={!newDate || form.exceptions.length >= 366 || form.exceptions.some((day) => day.date === newDate)} onClick={() => { setForm({ ...form, exceptions: [...form.exceptions, { date: newDate, intervals: [] }] }); setNewDate(""); }}>Add date exception</button>
    {form.exceptions.map((day, index) => renderIntervals("exceptions", day, index, day.date))}
  </>;
}
export function EligibilityPreview() {
  const { organizationId } = useOutletContext(), { recordId } = useParams();
  const [offset, setOffset] = useState(0), [search, setSearch] = useState(""), [eventId, setEventId] = useState("");
  const events = useResource(`/api${base(organizationId)}/events?${new URLSearchParams({ q: search, limit: 50, offset })}`);
  return <><PageHeading title="Eligibility preview">This checks availability and qualifications only. It is not an assignment or recommendation.</PageHeading><Field label="Find event"><input value={search} maxLength={200} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} /></Field>
    <ResourceState resource={events}><Field label="Event"><select value={eventId} onChange={(event) => { setEventId(event.target.value); }}><option value="">Choose event</option>{eventId && !events.data?.events.some((item) => item.id === eventId) && <option value={eventId}>Current selected event</option>}{events.data?.events.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field>{events.data && <Pager page={events.data.page} offset={offset} setOffset={setOffset} />}</ResourceState>
    {eventId && <EventRolePreview key={eventId} organizationId={organizationId} volunteerId={recordId} eventId={eventId} />}
  </>;
}
function EventRolePreview({ organizationId, volunteerId, eventId }) {
  const { client } = useAuth();
  const resource = useResource(`/api${base(organizationId)}/events/${encodeURIComponent(eventId)}`);
  const [roleId, setRoleId] = useState(""), [result, setResult] = useState(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  async function preview() { setBusy(true); setError(""); setResult(null); try { setResult(await client.request(`/api${base(organizationId)}/volunteers/${volunteerId}/eligibility?${new URLSearchParams({ event_id: eventId, role_id: roleId })}`)); } catch (failure) { setError(message(failure)); } finally { setBusy(false); } }
  return <ResourceState resource={resource}><Field label="Event role"><select value={roleId} disabled={busy} onChange={(event) => { setRoleId(event.target.value); setResult(null); }}><option value="">Choose role</option>{resource.data?.event.roles.map((role) => <option key={role.id} value={role.id}>{role.name}</option>)}</select></Field><button type="button" disabled={!roleId || busy} onClick={preview}>{busy ? "Checking…" : "Preview eligibility"}</button><FormError error={error} />
    {result && <section className="panel" role="status"><h2>{result.eligible ? "Available and qualified" : "Eligibility checks need attention"}</h2><p>{result.availability.reason}</p><p>{result.qualifications.reason}</p><p>{result.disclaimer}</p></section>}
  </ResourceState>;
}
