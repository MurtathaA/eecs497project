import RecoveryReminder from "./RecoveryReminder.jsx";
import { useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "../auth/Auth.jsx";
import { message, ResourceState, useResource } from "../api/resources.jsx";
import { FormError, SkipLink } from "./UI.jsx";

// The coordinator shell intentionally follows the layout of LoFi Stage 2,
// but all content behind these links is provided by the authenticated API.
const workspaceLinks = [
  ["", "Dashboard", "01", true],
  ["events", "Events", "02"],
  ["volunteers", "Volunteers", "03"],
  ["scheduling", "Scheduling", "04"],
  ["notifications", "Notifications", "05"],
  ["reports", "Reports", "06"],
  ["edit", "Organization Settings", "07"],
];
const managementLinks = [
  ["contacts", "Contact accounts"],
  ["qualifications", "Qualifications"],
  ["groups", "Groups"],
  ["imports", "Import volunteers"],
  ["invitations", "Invitations"],
];

function SignOut({ compact = false }) {
  const auth = useAuth();
  const navigate = useNavigate();
  const inFlight = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function logout() {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try { await auth.logout(); navigate("/login", { replace: true }); }
    catch (failure) { setError(message(failure)); }
    finally { setBusy(false); inFlight.current = false; }
  }
  return <><button type="button" className={compact ? "compact" : ""} disabled={busy} onClick={logout}>{busy ? "Signing out…" : "Sign out"}</button><FormError error={error} /></>;
}

export function EntryFrame() {
  const auth = useAuth();
  return <div className="entry-layout">
    <SkipLink />
    <header className="entry-header">
      <Link className="brand" to="/organizations"><span className="brand-mark" aria-hidden="true">V</span><span>Volunteer Desk<small>YOUR ORGANIZATIONS</small></span></Link>
      {auth.status === "authenticated" && <div className="entry-account"><span>{auth.user.display_name}</span><Link to="/account/security">Account security</Link><Link to="/join">Join organization</Link><SignOut compact /></div>}
    </header>
    <main id="main-content" className="entry-main" tabIndex={-1}><RecoveryReminder/><Outlet /></main>
    <footer><span>EECS 497 · Volunteer coordination</span><span>Changes are saved to your organization's workspace.</span></footer>
  </div>;
}

export default function CoordinatorShell() {
  const { organizationId } = useParams();
  const orgId = encodeURIComponent(organizationId);
  const base = `/organizations/${orgId}`;
  const organization = useResource(`/api${base}`);
  const membership = useResource(`/api${base}/memberships/me`);
  const auth = useAuth();
  const role = membership.data?.membership?.role;
  const ready = Boolean(organization.data && membership.data);
  const resource = { data: ready, error: organization.error || membership.error,
    retry: () => { organization.retry(); membership.retry(); } };
  const mainLinks = role === "coordinator" ? workspaceLinks : [["", "Organization overview", "01", true]];
  if (!ready) return <div className="entry-layout"><SkipLink /><main id="main-content" className="entry-main" tabIndex={-1}>
    <Link to="/organizations">← Your organizations</Link>
    <ResourceState resource={resource} />
  </main></div>;
  return <div className="app-shell production-shell">
      <SkipLink />
      <aside className="sidebar" aria-label={role === "coordinator" ? "Coordinator navigation" : "Organization navigation"}>
        <Link to="/organizations" className="brand"><span className="brand-mark" aria-hidden="true">V</span><span>Volunteer Desk<small>{role === "coordinator" ? "COORDINATOR WORKSPACE" : "ORGANIZATION WORKSPACE"}</small></span></Link>
        <div className="sidebar-label">WORKSPACE</div>
        <nav aria-label="Workspace pages">{mainLinks.map(([path, label, number, end]) => <NavLink key={path} end={Boolean(end)} to={path ? `${base}/${path}` : base} className={({ isActive }) => isActive ? "nav-item active" : "nav-item"}><span className="nav-number" aria-hidden="true">{number}</span><span>{label}</span></NavLink>)}</nav>
        {role === "coordinator" && <><div className="sidebar-label sidebar-secondary-label">MANAGE</div><nav aria-label="Management tools">{managementLinks.map(([path, label]) => <NavLink className={({ isActive }) => isActive ? "nav-item active" : "nav-item"} key={path} to={`${base}/${path}`}><span className="nav-number" aria-hidden="true">·</span><span>{label}</span></NavLink>)}</nav></>}
        <div className="sidebar-bottom"><Link className="portal-link" to={`${base}/portal`}>Volunteer Portal<small>View volunteer-facing dashboard</small></Link><div className="prototype-label">EECS 497 · VOLUNTEER DESK<br />Authenticated workspace</div></div>
      </aside>
      <div className="workspace">
        <header className="topbar"><div><span className="topbar-label">CURRENT ORGANIZATION</span><strong>{organization.data.organization.name}</strong></div><Link className="button compact" to="/organizations">Switch organization</Link><span className="demo-tag">{role === "coordinator" ? "Coordinator" : "Volunteer"}</span><span className="account-name">{auth.user.display_name}</span><Link className="button compact" to="/account/security">Account security</Link><SignOut compact /></header>
        <main id="main-content" tabIndex={-1}><RecoveryReminder/><Outlet key={organizationId} context={{ organizationId, organization: organization.data.organization, membership: membership.data.membership, refreshOrganization: organization.retry }} /></main>
        <footer><span>{organization.data.organization.name} · {role === "coordinator" ? "Coordinator" : "Member"} workspace</span><span>Changes are saved to the server.</span></footer>
      </div>
    </div>;
}
