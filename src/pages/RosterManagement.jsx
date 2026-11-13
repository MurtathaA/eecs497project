import { useRef, useState } from "react";
import { Link, Outlet, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { ProfileAccessManager } from "./VolunteerPortal.jsx";
import { VolunteerGroup } from "./SchedulingManagement.jsx";
import { useAuth } from "../auth/Auth.jsx";
import { message, ResourceState, useResource } from "../api/resources.jsx";
import { Field, FormError, PageHeading } from "../components/UI.jsx";

const single = (kind) => kind === "contacts" ? "contact" : "volunteer";
const title = (kind) => kind === "contacts" ? "Contact accounts" : "Volunteer directory";
const base = (org, kind) => `/organizations/${encodeURIComponent(org)}/${kind}`;
const fields = [["name", "Name", 200], ["email", "Email", 320], ["phone", "Phone", 40]];
const formValues = (row = {}, kind) => ({ name: row.name ?? "", email: row.email ?? "", phone: row.phone ?? "",
  ...(kind === "volunteers" ? { status: row.status ?? "active", contact_account_id: row.contact_account_id ?? "" } : {}) });

export function OrganizationNavigation({ organizationId }) {
  return <nav className="actions roster-nav" aria-label="Organization navigation"><Link className="button" to={`/organizations/${encodeURIComponent(organizationId)}`}>Organization overview</Link><Link className="button" to={base(organizationId, "volunteers")}>Volunteers</Link><Link className="button" to={base(organizationId, "contacts")}>Contact accounts</Link><Link className="button" to={`/organizations/${encodeURIComponent(organizationId)}/events`}>Events</Link><Link className="button" to={`/organizations/${encodeURIComponent(organizationId)}/qualifications`}>Qualifications</Link><Link className="button" to={`${base(organizationId, "groups")}`}>Groups</Link><Link className="button" to={`${base(organizationId, "scheduling")}`}>Scheduling</Link></nav>;
}
export function RosterLayout() {
  const { organizationId } = useParams();
  const resource = useResource(`/api/organizations/${encodeURIComponent(organizationId)}/memberships/me`);
  return <ResourceState resource={resource}>
    {resource.data?.membership.role === "coordinator" ? <>
      <OrganizationNavigation organizationId={organizationId} />
      <Outlet context={{ organizationId }} />
    </> : <div role="alert" className="notice error">Only active coordinators can access the roster. <Link to={`/organizations/${encodeURIComponent(organizationId)}`}>Organization overview</Link></div>}
  </ResourceState>;
}
function Pager({ page, offset, setOffset }) {
  return <div className="actions"><button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous page</button><span role="status">{page.total} records · {offset + 1 > page.total ? 0 : offset + 1}–{Math.min(offset + page.limit, page.total)}</span><button type="button" disabled={!page.has_more} onClick={() => setOffset(offset + 50)}>Next page</button></div>;
}
export function RosterDirectory({ kind }) {
  const { organizationId } = useOutletContext();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [offset, setOffset] = useState(0);
  const params = new URLSearchParams({ q: query, limit: 50, offset, ...(kind === "volunteers" ? { status } : {}) });
  const resource = useResource(`/api${base(organizationId, kind)}?${params}`);
  return <>
    <PageHeading title={title(kind)} actions={<Link className="button primary" to={`${base(organizationId, kind)}/new`}>Create {single(kind)}</Link>}>Private organization records. Contact accounts are not login identities.</PageHeading>
    <form className="actions" onSubmit={(event) => { event.preventDefault(); setQuery(search); setOffset(0); }}>
      <Field label="Search by name"><input value={search} maxLength={200} onChange={(event) => setSearch(event.target.value)} /></Field><button>Search</button>
      {kind === "volunteers" && <Field label="Volunteer status"><select value={status} onChange={(event) => { setStatus(event.target.value); setOffset(0); }}><option value="all">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select></Field>}
    </form>
    <ResourceState resource={resource}>
      {resource.data?.[kind].length === 0 ? <p>No {kind} found.</p> : <div className="organization-grid">{resource.data?.[kind].map((row) => <article className="organization-card" key={row.id}><h2><Link to={`${base(organizationId, kind)}/${row.id}`}>{row.name}</Link></h2><p>{row.email || "No personal email"}</p>{kind === "volunteers" && <p>Status: {row.status}</p>}</article>)}</div>}
      {resource.data && <Pager page={resource.data.page} offset={offset} setOffset={setOffset} />}
    </ResourceState>
  </>;
}
export function RosterDetail({ kind }) {
  const { organizationId } = useOutletContext();
  const { recordId } = useParams();
  const resource = useResource(`/api${base(organizationId, kind)}/${encodeURIComponent(recordId)}`);
  const row = resource.data?.[single(kind)];
  return <ResourceState resource={resource}>
    <PageHeading title={row?.name} actions={<Link className="button" to={`${base(organizationId, kind)}/${recordId}/edit`}>Edit {single(kind)}</Link>} />
    <section className="panel"><dl>{fields.slice(1).map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{row?.[key] || "Not provided"}</dd></div>)}</dl>
      {kind === "volunteers" && <><p>Status: <strong>{row?.status}</strong></p>{row?.contact_account_id ? <Link to={`${base(organizationId, "contacts")}/${row.contact_account_id}`}>View associated contact</Link> : <p>No contact account associated.</p>}</>}
      <p><Link to={base(organizationId, kind)}>Back to {title(kind).toLowerCase()}</Link></p>
    </section>
    {kind === "volunteers" && row && <section className="panel"><h2>Availability and qualifications</h2><div className="actions"><Link className="button" to={`${base(organizationId, kind)}/${row.id}/availability`}>Manage availability</Link><Link className="button" to={`${base(organizationId, kind)}/${row.id}/qualifications`}>Manage volunteer qualifications</Link><Link className="button" to={`${base(organizationId, kind)}/${row.id}/eligibility`}>Eligibility preview</Link></div></section>}
    {kind === "volunteers" && row && <VolunteerGroup key={row.id} organizationId={organizationId} volunteerId={row.id} />}
    {kind === "volunteers" && row && <ProfileAccessManager key={row.id} organizationId={organizationId} profileId={row.id} />}
    {kind === "contacts" && row && <ContactVolunteers key={row.id} organizationId={organizationId} contactId={row.id} />}
  </ResourceState>;
}
function ContactVolunteers({ organizationId, contactId }) {
  const [offset, setOffset] = useState(0);
  const resource = useResource(`/api${base(organizationId, "volunteers")}?contact_account_id=${encodeURIComponent(contactId)}&offset=${offset}&limit=50`);
  return <section className="panel"><h2>Associated volunteers</h2><ResourceState resource={resource}>
    {resource.data?.volunteers.length === 0 && <p>No volunteers associated.</p>}
    <ul>{resource.data?.volunteers.map((row) => <li key={row.id}><Link to={`${base(organizationId, "volunteers")}/${row.id}`}>{row.name}</Link> · {row.status}</li>)}</ul>
    {resource.data && <Pager page={resource.data.page} offset={offset} setOffset={setOffset} />}
  </ResourceState></section>;
}
export function RosterEditor({ kind, editing = false }) {
  const { organizationId } = useOutletContext();
  const { recordId } = useParams();
  // Editing fetches only the scoped record; creation needs no record fetch.
  return editing ? <ExistingEditor key={`${kind}-${recordId}`} kind={kind} organizationId={organizationId} recordId={recordId} /> : <RecordForm key={kind} kind={kind} organizationId={organizationId} />;
}
function ExistingEditor({ kind, organizationId, recordId }) {
  const resource = useResource(`/api${base(organizationId, kind)}/${encodeURIComponent(recordId)}`);
  return <ResourceState resource={resource}>{resource.data && <RecordForm kind={kind} organizationId={organizationId} row={resource.data[single(kind)]} />}</ResourceState>;
}
function ContactPicker({ organizationId, value, onChange, error, disabled }) {
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const resource = useResource(`/api${base(organizationId, "contacts")}?limit=50&offset=${offset}&q=${encodeURIComponent(search)}`);
  return <div className="panel">
    <Field label="Find contact"><input value={search} disabled={disabled} maxLength={200} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} /></Field>
    <ResourceState resource={resource}>
      <Field label="Contact account" hint={error || "Association does not grant login access."}><select disabled={disabled} value={value} onChange={(event) => onChange(event.target.value)} aria-invalid={Boolean(error)}>
        <option value="">No contact account</option>
        {value && !resource.data?.contacts.some((row) => row.id === value) && <option value={value}>Current selected contact</option>}
        {resource.data?.contacts.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}
      </select></Field>
      {resource.data && <Pager page={resource.data.page} offset={offset} setOffset={setOffset} />}
    </ResourceState>
  </div>;
}
function RecordForm({ kind, organizationId, row }) {
  const { client } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState(() => formValues(row, kind));
  const [revision, setRevision] = useState(row?.revision);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [errors, setErrors] = useState({});
  const [conflict, setConflict] = useState(false), [creationConflict, setCreationConflict] = useState(false), [draft, setDraft] = useState(null);
  const pending = useRef(false);
  const path = `${base(organizationId, kind)}${row ? `/${row.id}` : ""}`;
  async function save(event) {
    event.preventDefault();
    if (pending.current || conflict || creationConflict) return;
    pending.current = true; setBusy(true); setError(""); setErrors({});
    const body = { ...form, ...(kind === "volunteers" ? { contact_account_id: form.contact_account_id || null } : {}), ...(row ? { revision } : {}) };
    try {
      const result = await client.request(`/api${path}`, { method: row ? "PATCH" : "POST", body, headers: row ? {} : { "Idempotency-Key": key } });
      navigate(`${base(organizationId, kind)}/${result[single(kind)].id}`, { replace: true });
    } catch (failure) {
      setErrors(failure.fields || {}); setConflict(failure.code === "stale_revision"); setCreationConflict(failure.code === "idempotency_conflict");
      setError(failure.code === "stale_revision" ? "Another coordinator changed this record. Reload the latest version; your draft is preserved." : failure.code === "idempotency_conflict" ? "This creation request already saved different values. Review the directory before starting another request." : failure.code === "validation_error" ? "Check the highlighted fields." : message(failure));
    } finally { pending.current = false; setBusy(false); }
  }
  async function reload() {
    if (pending.current) return;
    pending.current = true; setBusy(true);
    try {
      const result = await client.request(`/api${path}`), latest = result[single(kind)];
      setDraft(form); setForm(formValues(latest, kind)); setRevision(latest.revision); setConflict(false); setError(""); setErrors({});
    } catch (failure) { setError(message(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  return <>
    <PageHeading title={`${row ? "Edit" : "Create"} ${single(kind)}`}>Private roster information. Contact associations do not create login accounts or access grants.</PageHeading>
    <form className="panel organization-form" onSubmit={save} aria-busy={busy}>
      <FormError error={error} />
      {conflict && <button type="button" disabled={busy} onClick={reload}>Reload latest record</button>}
      {creationConflict && <button type="button" onClick={() => { setKey(crypto.randomUUID()); setCreationConflict(false); setError(""); }}>Start a new creation request</button>}
      {draft && <details><summary>View previous unsaved draft</summary><dl className="draft-preview">
        {fields.map(([name, label]) => <div key={name}><dt>{label}</dt><dd>{draft[name] || "Not provided"}</dd></div>)}
        {kind === "volunteers" && <><div><dt>Status</dt><dd>{draft.status}</dd></div><div><dt>Contact account</dt><dd>{draft.contact_account_id ? <Link to={`${base(organizationId, "contacts")}/${draft.contact_account_id}`}>View previous contact</Link> : "No contact account"}</dd></div></>}
      </dl></details>}
      <fieldset disabled={busy}>
        {fields.map(([name, label, maxLength]) => <Field key={name} label={label} required={name === "name"} hint={errors[name]}><input type={name === "email" ? "email" : "text"} value={form[name]} maxLength={maxLength} required={name === "name"} aria-invalid={Boolean(errors[name])} onChange={(event) => setForm({ ...form, [name]: event.target.value })} /></Field>)}
        {kind === "volunteers" && <>
          <Field label="Status" hint={errors.status}><select value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value })}><option value="active">Active</option><option value="inactive">Inactive</option></select></Field>
          <ContactPicker organizationId={organizationId} value={form.contact_account_id} onChange={(contact_account_id) => setForm({ ...form, contact_account_id })} error={errors.contact_account_id} disabled={busy} />
        </>}
      </fieldset>
      <div className="actions"><button className="primary" disabled={busy || conflict || creationConflict}>{busy ? "Saving…" : `Save ${single(kind)}`}</button><Link className="button" to={row ? path : base(organizationId, kind)}>Cancel</Link></div>
    </form>
  </>;
}
