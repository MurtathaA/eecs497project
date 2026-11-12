import { useEffect, useRef, useState } from "react";
import { Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { AuthProvider, ProtectedRoute, SessionGate, useAuth } from "./auth/Auth.jsx";
import { Field, FormError, PageHeading, RouteFocus } from "./components/UI.jsx";

function message(error) {
  if (error.code === "invalid_credentials") return "Invalid email or password.";
  if (error.status === 429) return "Too many sign-in attempts. Please wait before trying again.";
  if (error.code === "csrf_failed") return "Your security token expired. Please try again.";
  if (error.status === 403 || error.status === 404) return "You do not have access to this organization, or it is unavailable.";
  return "Unable to contact the service. Please try again.";
}
function Login() {
  const auth = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [error, setError] = useState("");
  const intended = location.state?.from;
  const destination = typeof intended === "string" && (intended === "/organizations" || intended.startsWith("/organizations/")) ? intended : "/organizations";
  async function submit(event) {
    event.preventDefault();
    if (pending.current) return;
    pending.current = true;
    setBusy(true); setError("");
    try { await auth.login(email, password); navigate(destination, { replace: true }); }
    catch (error) { setError(message(error)); }
    finally { setPassword(""); setBusy(false); pending.current = false; }
  }
  return <SessionGate>{auth.status === "authenticated" ? <Navigate to={destination} replace /> : <section className="panel login-panel">
    <PageHeading title="Sign in" eyebrow="VOLUNTEER DESK">Access your organization workspace.</PageHeading>
    <form onSubmit={submit} aria-busy={busy}>
      <FormError error={error} />
      <Field label="Email" required><input type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required disabled={busy} /></Field>
      <Field label="Password" required><input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required disabled={busy} /></Field>
      <button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
    </form>
  </section>}</SessionGate>;
}
function Layout() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function logout() {
    if (busy) return;
    setBusy(true); setError("");
    try { await auth.logout(); navigate("/login", { replace: true }); }
    catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }
  return <><header className="entry-header"><Link className="brand" to="/organizations">Volunteer Desk</Link><span>{auth.user.display_name}</span><button disabled={busy} onClick={logout}>{busy ? "Signing out…" : "Sign out"}</button></header>
    <FormError error={error} /><Outlet /></>;
}
function useResource(path) {
  const { client } = useAuth();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState({ path: null });
  useEffect(() => {
    let active = true;
    client.request(path).then((data) => { if (active) setResult({ path, data }); })
      .catch((error) => { if (active) setResult({ path, error }); });
    return () => { active = false; };
  }, [path, attempt, client]);
  return { ...(result.path === path ? result : {}), retry: () => { setResult({}); setAttempt((value) => value + 1); } };
}
function ResourceState({ resource, children }) {
  if (resource.error) return <div role="alert" className="notice error">{message(resource.error)} <button onClick={resource.retry}>Try again</button></div>;
  if (!resource.data) return <p role="status">Loading workspace…</p>;
  return children;
}
function Organizations() {
  const resource = useResource("/api/organizations");
  return <><PageHeading title="Your organizations">Organizations available through your current membership.</PageHeading><ResourceState resource={resource}>
    {resource.data?.organizations.length === 0 ? <section className="panel"><h2>No organization memberships</h2><p>Ask an organization coordinator to arrange membership.</p></section> : <div className="organization-grid">{resource.data?.organizations.map((org) => <article className="organization-card" key={org.id}><h2>{org.name}</h2><p>{org.description}</p><Link className="button primary" to={`/organizations/${encodeURIComponent(org.id)}`}>Open workspace</Link></article>)}</div>}
  </ResourceState></>;
}
function Workspace() {
  const { organizationId } = useParams();
  const organization = useResource(`/api/organizations/${encodeURIComponent(organizationId)}`);
  const membership = useResource(`/api/organizations/${encodeURIComponent(organizationId)}/memberships/me`);
  const resource = { data: organization.data && membership.data, error: organization.error || membership.error, retry: () => { organization.retry(); membership.retry(); } };
  return <><Link to="/organizations">← Your organizations</Link><ResourceState resource={resource}>
    <PageHeading title={organization.data?.organization.name} eyebrow="ORGANIZATION WORKSPACE" />
    <section className="panel"><h2>Your membership</h2><p>Role: <strong>{membership.data?.membership.role}</strong></p><p>Timezone: {organization.data?.organization.timezone}</p><p>{organization.data?.organization.description}</p><p>Event, volunteer, and scheduling workflows are not available in this workspace yet.</p><Link className="button" to="/organizations">Switch organization</Link></section>
  </ResourceState></>;
}
export default function App() {
  return <AuthProvider><div className="entry-layout"><main id="main-content" className="entry-main" tabIndex={-1}>
    <Routes><Route path="/login" element={<Login />} /><Route element={<ProtectedRoute />}><Route element={<Layout />}><Route path="/organizations" element={<Organizations />} /><Route path="/organizations/:organizationId" element={<Workspace />} /></Route></Route><Route path="*" element={<Navigate to="/organizations" replace />} /></Routes>
    {import.meta.env.DEV && <p className="demo-entry"><a href="#/demo">Open local development demo</a> · Fictional browser data, separate from your account.</p>}
  </main></div><RouteFocus /></AuthProvider>;
}
