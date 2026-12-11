import { useRef, useState } from "react";
import { Link, useLocation, useNavigate, useOutletContext } from "react-router-dom";
import { FairnessSettings } from "./FeatureManagement.jsx";
import CoordinatorDashboard from "./CoordinatorDashboard.jsx";
import { useAuth } from "../auth/Auth.jsx";
import { message, ResourceState, useResource } from "../api/resources.jsx";
import { Field, FormError, PageHeading } from "../components/UI.jsx";

const organizationPath = (id) => `/organizations/${encodeURIComponent(id)}`;
const apiPath = (id) => `/api${organizationPath(id)}`;
const definitions = [
  ["name", "Organization name", 200], ["email", "Contact email", 320],
  ["phone", "Contact phone", 40], ["location", "Location", 300],
  ["timezone", "Timezone", 100], ["description", "Description", 5000],
];
const valuesOf = (organization = {}) => Object.fromEntries(definitions.map(([key]) => [key, organization[key] ?? (key === "timezone" ? "UTC" : "")]));

export function Organizations() {
  const resource = useResource("/api/organizations");
  const {state}=useLocation();
  return <>
    {state?.notice&&<p role="status">{state.notice}</p>}
    <PageHeading eyebrow="YOUR WORKSPACE" title="Your organizations" actions={<Link className="button primary" to="/organizations/new">Create organization</Link>}>Select the community you're coordinating, or create a new organization.</PageHeading>
    <p className="actions"><Link className="button" to="/join">Join with an invitation</Link><Link className="button" to="/account/security">Save password recovery codes</Link></p>
    <ResourceState resource={resource}>
      {resource.data?.organizations.length === 0 ? <section className="panel"><h2>Welcome to Volunteer Desk</h2><p>No organization memberships yet. Create your first organization to start coordinating volunteers, or ask a coordinator to arrange membership.</p><Link className="button primary" to="/organizations/new">Create your first organization</Link></section> : <div className="organization-grid">{resource.data?.organizations.map((org) => <article className="organization-card" key={org.id}>
        <div className="card-top"><span className="organization-monogram" aria-hidden="true">{org.name.slice(0, 1).toUpperCase()}</span><span className="badge">Organization</span></div>
        <h2>{org.name}</h2><p>{org.description || "Your volunteer coordination workspace."}</p>
        <dl className="organization-meta"><div><dt>Location</dt><dd>{org.location || "Not provided"}</dd></div><div><dt>Timezone</dt><dd>{org.timezone || "Not provided"}</dd></div></dl>
        <Link className="button primary full-width" to={organizationPath(org.id)}>Open workspace <span aria-hidden="true">→</span></Link>
      </article>)}</div>}
    </ResourceState>
  </>;
}

export function Workspace() {
  const { organizationId, organization, membership } = useOutletContext();
  const { state } = useLocation();
  return <>
    {state?.notice && <p role="status" className="notice success">{state.notice}</p>}
    <PageHeading title={organization.name} eyebrow={membership.role === "coordinator" ? "COORDINATOR OVERVIEW · DASHBOARD" : "ORGANIZATION OVERVIEW"}
      actions={membership?.role === "coordinator" && <><Link className="button" to={`${organizationPath(organizationId)}/volunteers/new`}>+ Add volunteer</Link><Link className="button primary" to={`${organizationPath(organizationId)}/events/new`}>+ Create event</Link></>}>
      {organization?.description || "Manage your volunteers, events, and schedules in one place."}
    </PageHeading>
    {membership?.role === "coordinator" && <CoordinatorDashboard organizationId={organizationId} />}
    <section className="panel organization-details"><div className="section-heading"><div><p className="eyebrow">YOUR ORGANIZATION</p><h2>Organization details</h2></div>{membership?.role === "coordinator" && <Link className="button" to={`${organizationPath(organizationId)}/edit`}>Edit organization</Link>}</div>
      <p>Role: <strong>{membership?.role}</strong></p>
      <dl>{definitions.filter(([key]) => key !== "name").map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{organization?.[key] || "Not provided"}</dd></div>)}</dl>
      <p className="actions"><Link className="button" to={`${organizationPath(organizationId)}/portal`}>Open volunteer dashboard</Link><Link className="button" to="/organizations">All organizations</Link></p>
    </section>
  </>;
}

export function OrganizationCreate() {
  return <OrganizationForm />;
}
export function OrganizationEdit() {
  const { organizationId, organization, membership, refreshOrganization } = useOutletContext();
  return membership.role === "coordinator" ? <><OrganizationForm key={organizationId} organization={organization} onSaved={refreshOrganization} /><FairnessSettings organizationId={organizationId}/><OrganizationDeletion organization={organization}/></> : <div className="notice error" role="alert">Only active coordinators can edit this organization. <Link to={organizationPath(organizationId)}>Back to workspace</Link></div>;
}

function OrganizationForm({ organization, onSaved }) {
  const { client } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState(() => valuesOf(organization));
  const [revision, setRevision] = useState(organization?.revision);
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [error, setError] = useState("");
  const [fields, setFields] = useState({});
  const [conflict, setConflict] = useState(false);
  const [previousDraft, setPreviousDraft] = useState(null);
  const editing = Boolean(organization);
  const cancel = editing ? organizationPath(organization.id) : "/organizations";
  async function submit(event) {
    event.preventDefault();
    if (pending.current || conflict) return;
    pending.current = true; setBusy(true); setError(""); setFields({});
    try {
      const result = await client.request(editing ? apiPath(organization.id) : "/api/organizations", {
        method: editing ? "PATCH" : "POST", body: { ...form, ...(editing ? { revision } : {}) },
      });
      onSaved?.();
      navigate(organizationPath(result.organization.id), { replace: true, state: { notice: editing ? "Organization updated." : "Organization created." } });
    } catch (failure) {
      setFields(failure.fields || {});
      setConflict(failure.code === "stale_revision");
      setError(failure.code === "stale_revision" ? "Another coordinator changed this organization. Reload the latest version before saving. Your draft is preserved." : failure.code === "validation_error" ? "Check the highlighted organization fields." : message(failure));
    } finally { pending.current = false; setBusy(false); }
  }
  async function reloadLatest() {
    if (pending.current) return;
    pending.current = true; setBusy(true);
    try {
      const result = await client.request(apiPath(organization.id));
      setPreviousDraft({ ...form });
      setForm(valuesOf(result.organization)); setRevision(result.organization.revision);
      setConflict(false); setError(""); setFields({});
    } catch (failure) { setError(message(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  return <>
    <PageHeading title={editing ? "Edit organization" : "Create organization"}>The timezone determines how local event times are interpreted. Once events or availability definitions exist, timezone changes are blocked.</PageHeading>
    <section className="panel organization-form">
      <form onSubmit={submit} aria-busy={busy}>
        <FormError error={error} />
        {conflict && <button type="button" disabled={busy} onClick={reloadLatest}>Reload latest organization</button>}
        {previousDraft && <details><summary>View your previous unsaved draft</summary><dl>{definitions.map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{previousDraft[key] || "Not provided"}</dd></div>)}</dl></details>}
        <fieldset disabled={busy}>
          {definitions.map(([key, label, maxLength]) => <Field key={key} label={label} required={key === "name" || key === "timezone"} hint={fields[key] || (key === "timezone" ? "IANA timezone, such as America/Chicago or UTC." : undefined)}>
            {key === "description" ? <textarea value={form[key]} maxLength={maxLength} onChange={(event) => setForm({ ...form, [key]: event.target.value })} aria-invalid={Boolean(fields[key])} /> : <input value={form[key]} type={key === "email" ? "email" : "text"} maxLength={maxLength} required={key === "name" || key === "timezone"} onChange={(event) => setForm({ ...form, [key]: event.target.value })} aria-invalid={Boolean(fields[key])} />}
          </Field>)}
        </fieldset>
        <div className="actions"><button className="primary" disabled={busy || conflict}>{busy ? "Saving…" : "Save organization"}</button><Link className="button" to={cancel}>Cancel</Link></div>
      </form>
    </section>
  </>;
}

function OrganizationDeletion({organization}){
 const {client,user}=useAuth(),navigate=useNavigate();
 const [name,setName]=useState(''),[password,setPassword]=useState(''),[confirm,setConfirm]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false);const pending=useRef(false);
 if(organization.owner_user_id!==user.id)return <section className="panel"><h2>Organization deletion</h2><p>Only the recorded organization owner can permanently delete this organization. Organizations with ambiguous legacy ownership require an operator to verify ownership first.</p></section>;
 async function remove(event){event.preventDefault();if(pending.current)return;pending.current=true;setBusy(true);setError('');try{const latest=await client.request(apiPath(organization.id));await client.request(apiPath(organization.id),{method:'DELETE',body:{name,password,confirm,revision:latest.organization.revision}});navigate('/organizations',{replace:true,state:{notice:'Organization permanently deleted. Your account and other organizations are preserved.'}});}catch(e){setError(e.message);}finally{setPassword('');setBusy(false);pending.current=false;}}
 return <section className="panel deletion-panel"><h2>Permanently delete organization</h2><p>This permanently removes this organization's memberships, volunteers, contacts, availability, qualifications, events, requests, schedules, groups, invitations, imports, credit history and notifications. Your login account, recovery codes and other organizations are preserved. Historical backups may still contain this data.</p><form onSubmit={remove}><FormError error={error}/><Field label={`Type organization name: ${organization.name}`} required><input value={name} onChange={e=>setName(e.target.value)} required disabled={busy}/></Field><Field label="Confirm current password" required><input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required disabled={busy}/></Field><label className="checkbox-list"><input type="checkbox" checked={confirm} onChange={e=>setConfirm(e.target.checked)} disabled={busy}/>I understand deletion is permanent</label><button disabled={busy||name!==organization.name||!confirm||!password}>{busy?'Deleting…':'Permanently delete organization'}</button></form></section>;
}
