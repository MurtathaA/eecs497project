import { useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { useAuth } from "../auth/Auth.jsx";
import { message, ResourceState, useResource } from "../api/resources.jsx";
import { Field, FormError, PageHeading } from "../components/UI.jsx";

const base = (org) => `/organizations/${encodeURIComponent(org)}`;
function Pager({ page, offset, setOffset }) {
  return <div className="actions"><button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous page</button><span role="status">{page.total} records</span><button type="button" disabled={!page.has_more} onClick={() => setOffset(offset + 50)}>Next page</button></div>;
}
export function GroupDirectory() {
  const { organizationId } = useOutletContext();
  const [search, setSearch] = useState(""), [query, setQuery] = useState(""), [offset, setOffset] = useState(0);
  const resource = useResource(`/api${base(organizationId)}/groups?${new URLSearchParams({ q: query, offset, limit: 50 })}`);
  return <><PageHeading title="Scheduling groups" actions={<Link className="button primary" to={`${base(organizationId)}/groups/new`}>Create group</Link>}>Required-together groups keep their members at the same event. A volunteer can belong to one group.</PageHeading>
    <form className="actions" onSubmit={(event) => { event.preventDefault(); setQuery(search); setOffset(0); }}><Field label="Find group"><input maxLength={200} value={search} onChange={(event) => setSearch(event.target.value)} /></Field><button>Search groups</button></form>
    <ResourceState resource={resource}>{resource.data?.groups.length === 0 && <p>No scheduling groups found.</p>}<div className="organization-grid">{resource.data?.groups.map((row) => <article className="organization-card" key={row.id}><h2><Link to={`${base(organizationId)}/groups/${row.id}`}>{row.name}</Link></h2><p>{row.members.map((member) => member.name).join(", ")}</p></article>)}</div>{resource.data && <Pager page={resource.data.page} offset={offset} setOffset={setOffset} />}</ResourceState>
  </>;
}
export function VolunteerGroup({ organizationId, volunteerId }) {
  const resource = useResource(`/api${base(organizationId)}/groups?volunteer_id=${encodeURIComponent(volunteerId)}`);
  return <section className="panel"><h2>Scheduling group</h2><ResourceState resource={resource}>{resource.data?.groups.length ? resource.data.groups.map((group) => <p key={group.id}><Link to={`${base(organizationId)}/groups/${group.id}`}>{group.name}</Link> · {group.members.map((member) => member.name).join(", ")}</p>) : <p>No required-together group.</p>}<Link to={`${base(organizationId)}/groups`}>Manage scheduling groups</Link></ResourceState></section>;
}
export function GroupDetail() {
  const { organizationId } = useOutletContext(), { groupId } = useParams();
  const resource = useResource(`/api${base(organizationId)}/groups/${encodeURIComponent(groupId)}`);
  return <ResourceState resource={resource}>{resource.data && <GroupRecord key={`${groupId}-${resource.data.group.revision}`} organizationId={organizationId} row={resource.data.group} reload={resource.retry} />}</ResourceState>;
}
function GroupRecord({ organizationId, row, reload }) {
  const { client } = useAuth(), navigate = useNavigate();
  const [confirm, setConfirm] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState(""), [conflict, setConflict] = useState(false);
  const pending = useRef(false);
  async function remove() {
    if (pending.current || conflict) return;
    pending.current = true; setBusy(true); setError("");
    try { await client.request(`/api${base(organizationId)}/groups/${row.id}`, { method: "DELETE", body: { revision: row.revision } }); navigate(`${base(organizationId)}/groups`, { replace: true }); }
    catch (failure) { setConflict(failure.code === "stale_revision"); setError(failure.code === "stale_revision" ? "This group changed. Reload before removing it." : message(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  return <><PageHeading title={row.name} actions={!row.archived && <Link className="button" to={`${base(organizationId)}/groups/${row.id}/edit`}>Edit group</Link>}>Required-together group</PageHeading>
    <section className="panel"><p>{row.description || "No group description."}</p>{row.archived ? <p>This group has been removed.</p> : <><h2>Group members</h2><ul>{row.members.map((member) => <li key={member.id}><Link to={`${base(organizationId)}/volunteers/${member.id}`}>{member.name}</Link> · {member.status}</li>)}</ul>
      <p>Membership changes invalidate old group-separation acknowledgments. Existing schedules may need review.</p><button type="button" disabled={busy} onClick={() => setConfirm(true)}>Remove group</button>
      {confirm && <div role="group" aria-label="Confirm group removal"><p>Remove this group? Volunteer profiles will be preserved. Separation acknowledgments will be revoked.</p><button type="button" disabled={busy || conflict} onClick={remove}>{busy ? "Removing…" : "Confirm removal"}</button><button type="button" disabled={busy} onClick={() => setConfirm(false)}>Keep group</button></div>}</>}
      <FormError error={error} />{conflict && <button onClick={reload}>Reload latest group</button>}<p><Link to={`${base(organizationId)}/groups`}>Back to scheduling groups</Link></p>
    </section></>;
}
export function GroupEditor({ editing = false }) {
  const { organizationId } = useOutletContext(), { groupId } = useParams();
  return editing ? <ExistingGroup key={`${organizationId}-${groupId}`} organizationId={organizationId} groupId={groupId} /> : <GroupForm key={organizationId} organizationId={organizationId} />;
}
function ExistingGroup({ organizationId, groupId }) {
  const resource = useResource(`/api${base(organizationId)}/groups/${encodeURIComponent(groupId)}`);
  return <ResourceState resource={resource}>{resource.data && <GroupForm organizationId={organizationId} row={resource.data.group} />}</ResourceState>;
}
const values = (row) => ({ name: row?.name || "", description: row?.description || "", members: row?.members || [] });
function GroupForm({ organizationId, row }) {
  const { client } = useAuth(), navigate = useNavigate();
  const [form, setForm] = useState(() => values(row)), [revision, setRevision] = useState(row?.revision), [archived, setArchived] = useState(Boolean(row?.archived));
  const [key, setKey] = useState(() => crypto.randomUUID()), [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [errors, setErrors] = useState({}), [conflict, setConflict] = useState(false), [creationConflict, setCreationConflict] = useState(false);
  const [search, setSearch] = useState(""), [offset, setOffset] = useState(0);
  const pending = useRef(false);
  const volunteers = useResource(`/api${base(organizationId)}/volunteers?${new URLSearchParams({ q: search, offset, limit: 50, status: "all" })}`);
  const path = `/api${base(organizationId)}/groups${row ? `/${row.id}` : ""}`;
  async function save(event) {
    event.preventDefault();
    if (pending.current || conflict || creationConflict || archived) return;
    pending.current = true; setBusy(true); setError(""); setErrors({});
    try {
      const result = await client.request(path, { method: row ? "PATCH" : "POST", headers: row ? {} : { "Idempotency-Key": key }, body: { name: form.name, description: form.description, member_ids: form.members.map((member) => member.id), ...(row ? { revision } : {}) } });
      navigate(`${base(organizationId)}/groups/${result.group.id}`, { replace: true });
    } catch (failure) {
      setErrors(failure.fields || {}); setConflict(failure.code === "stale_revision"); setCreationConflict(failure.code === "idempotency_conflict");
      setError(failure.code === "stale_revision" ? "This group changed. Reload the latest group; your draft is preserved." : failure.code === "idempotency_conflict" ? "This creation request already saved different values. Review the group directory before starting another request." : failure.status === 422 ? "Check the highlighted group fields." : failure.code === "group_archived" ? "This group has been removed. Return to the group directory." : message(failure));
    } finally { pending.current = false; setBusy(false); }
  }
  async function reload() {
    if (pending.current) return;
    pending.current = true; setBusy(true);
    try { const { group } = await client.request(path); setDraft(form); setForm(values(group)); setRevision(group.revision); setArchived(group.archived); setConflict(false); setError(""); setErrors({}); }
    catch (failure) { setError(message(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  return <><PageHeading title={`${row ? "Edit" : "Create"} scheduling group`}>Select 2–100 volunteer profiles from this organization. Inactive members remain part of the group and cannot be assigned until reactivated.</PageHeading>
    <form className="panel organization-form" aria-busy={busy} onSubmit={save}><FormError error={error} />
      {archived && <p role="alert">This group has been removed.</p>}{conflict && <button type="button" disabled={busy} onClick={reload}>Reload latest group</button>}{creationConflict && <button type="button" onClick={() => { setKey(crypto.randomUUID()); setCreationConflict(false); setError(""); }}>Start a new creation request</button>}
      {draft && <details><summary>View previous unsaved draft</summary><p>{draft.name}</p><p>{draft.description}</p><p>{draft.members.map((member) => member.name).join(", ")}</p><button type="button" disabled={busy || archived} onClick={() => { setForm(draft); setDraft(null); }}>Restore previous draft for review</button></details>}
      <fieldset disabled={busy || archived}><Field label="Group name" required hint={errors.name}><input required maxLength={200} value={form.name} aria-invalid={Boolean(errors.name)} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field><Field label="Group description" hint={errors.description}><textarea maxLength={5000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
        <h2>Selected members ({form.members.length})</h2>{errors.member_ids && <p role="alert">{errors.member_ids}</p>}<ul>{form.members.map((member) => <li key={member.id}>{member.name} · {member.status} <button type="button" aria-label={`Remove member ${member.name}`} onClick={() => setForm({ ...form, members: form.members.filter((item) => item.id !== member.id) })}>Remove member</button></li>)}</ul>
        <Field label="Find volunteer"><input maxLength={200} value={search} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} /></Field><ResourceState resource={volunteers}>
          <div className="checkbox-list">{volunteers.data?.volunteers.map((member) => <label key={member.id}><input type="checkbox" checked={form.members.some((item) => item.id === member.id)} onChange={(event) => setForm({ ...form, members: event.target.checked ? [...form.members, member] : form.members.filter((item) => item.id !== member.id) })} />{member.name} · {member.status}</label>)}</div>{volunteers.data?.volunteers.length === 0 && <p>No volunteers found.</p>}{volunteers.data && <Pager page={volunteers.data.page} offset={offset} setOffset={setOffset} />}
        </ResourceState><p>Saving membership changes revokes earlier group-separation acknowledgments and requires existing drafts to be regenerated.</p>
      </fieldset><div className="actions"><button className="primary" disabled={busy || conflict || creationConflict || archived}>{busy ? "Saving…" : "Save group"}</button><Link className="button" to={`${base(organizationId)}/groups${row ? `/${row.id}` : ""}`}>Cancel</Link></div>
    </form></>;
}
export function SchedulingReadiness() {
  const { organizationId } = useOutletContext();
  const resource = useResource(`/api${base(organizationId)}/scheduling`), data = resource.data;
  return <><PageHeading title="Scheduling readiness">Prepare your organization's scheduling inputs.</PageHeading><section className="panel"><h2>Prepare for scheduling</h2><p>Use volunteer profiles to confirm availability, date exceptions, and qualifications. Review event times, staffing roles, and role requirements, then define required-together groups.</p><div className="actions"><Link className="button" to={`${base(organizationId)}/volunteers`}>Review volunteers</Link><Link className="button" to={`${base(organizationId)}/events`}>Review events and roles</Link><Link className="button" to={`${base(organizationId)}/qualifications`}>Review qualifications</Link><Link className="button" to={`${base(organizationId)}/groups`}>Review groups</Link></div><p>Schedule generation, manual adjustments, group-separation acknowledgments, and publication are coming in the next milestone.</p></section>
    <ResourceState resource={resource}>{data && <section className="panel"><h2>Saved scheduling state</h2><p>Organization timezone: {data.timezone}</p><p>{data.active_volunteer_count} active volunteers · {data.open_event_count} open events · {data.qualification_count} qualifications</p><p>{data.active_group_count} active groups · {data.draft_count} drafts · {data.published_assignment_count} published assignments</p>{data.draft_count === 0 && <p>No scheduling drafts have been created.</p>}{data.published_assignment_count === 0 && <p>No published assignments.</p>}{data.drafts.map((draft) => <p key={draft.id}>Draft {draft.id} · revision {draft.revision} · {draft.stale ? "Inputs changed; a new draft is required." : "Inputs unchanged."}</p>)}{data.draft_count > data.drafts.length && <p>Showing the 50 most recent drafts.</p>}{data.published_needs_review && <div role="alert"><h3>Published schedule needs review</h3><ul>{data.published_issues.map((issue, index) => <li key={index}>{issue.message} {issue.event_id && <Link to={`${base(organizationId)}/events/${issue.event_id}`}>Review event</Link>}</li>)}</ul></div>}<button type="button" onClick={resource.retry}>Refresh scheduling state</button></section>}</ResourceState>
  </>;
}
