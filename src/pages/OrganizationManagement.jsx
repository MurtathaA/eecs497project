import { useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { OrganizationNavigation } from "./RosterManagement.jsx";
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
  return <>
    <PageHeading title="Your organizations" actions={<Link className="button primary" to="/organizations/new">Create organization</Link>}>Organizations available through your current membership.</PageHeading>
    <ResourceState resource={resource}>
      {resource.data?.organizations.length === 0 ? <section className="panel"><h2>No organization memberships</h2><p>Create an organization or ask a coordinator to arrange membership.</p></section> : <div className="organization-grid">{resource.data?.organizations.map((org) => <article className="organization-card" key={org.id}><h2>{org.name}</h2><p>{org.description}</p><Link className="button primary" to={organizationPath(org.id)}>Open workspace</Link></article>)}</div>}
    </ResourceState>
  </>;
}

function useOrganizationData(id) {
  const organization = useResource(apiPath(id));
  const membership = useResource(`${apiPath(id)}/memberships/me`);
  return { organization: organization.data?.organization, membership: membership.data?.membership,
    resource: { data: organization.data && membership.data, error: organization.error || membership.error,
      retry: () => { organization.retry(); membership.retry(); } } };
}

export function Workspace() {
  const { organizationId } = useParams();
  const { organization, membership, resource } = useOrganizationData(organizationId);
  const { state } = useLocation();
  return <>
    <Link to="/organizations">← Your organizations</Link>
    <ResourceState resource={resource}>
      {state?.notice && <p role="status" className="notice success">{state.notice}</p>}
      <PageHeading title={organization?.name} eyebrow="ORGANIZATION WORKSPACE"
        actions={membership?.role === "coordinator" && <Link className="button" to={`${organizationPath(organizationId)}/edit`}>Edit organization</Link>} />
      {membership?.role === "coordinator" && <OrganizationNavigation organizationId={organizationId} />}
      <section className="panel"><h2>Organization details</h2>
        <p>Role: <strong>{membership?.role}</strong></p>
        <dl>{definitions.filter(([key]) => key !== "name").map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{organization?.[key] || "Not provided"}</dd></div>)}</dl>
        <p><Link className="button primary" to={`${organizationPath(organizationId)}/portal`}>Open volunteer dashboard</Link></p>
        <Link className="button" to="/organizations">Switch organization</Link>
      </section>
    </ResourceState>
  </>;
}

export function OrganizationCreate() {
  return <OrganizationForm />;
}
export function OrganizationEdit() {
  const { organizationId } = useParams();
  const { organization, membership, resource } = useOrganizationData(organizationId);
  return <ResourceState resource={resource}>
    {membership?.role === "coordinator" ? <OrganizationForm key={organizationId} organization={organization} /> : <div className="notice error" role="alert">Only active coordinators can edit this organization. <Link to={organizationPath(organizationId)}>Back to workspace</Link></div>}
  </ResourceState>;
}

function OrganizationForm({ organization }) {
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
