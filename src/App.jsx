import { useRef, useState } from "react";
import { Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { AuthProvider, ProtectedRoute, SessionGate, useAuth } from "./auth/Auth.jsx";
import { GroupDirectory, GroupDetail, GroupEditor, SchedulingReadiness } from "./pages/SchedulingManagement.jsx";
import { VolunteerPortal } from "./pages/VolunteerPortal.jsx";
import { QualificationCatalog, QualificationEditor, VolunteerReadiness, EligibilityPreview } from "./pages/ReadinessManagement.jsx";
import { EventDirectory, EventDetailPage, EventEditor } from "./pages/EventManagement.jsx";
import { RosterLayout, RosterDirectory, RosterDetail, RosterEditor } from "./pages/RosterManagement.jsx";
import { message } from "./api/resources.jsx";
import { Organizations, Workspace, OrganizationCreate, OrganizationEdit } from "./pages/OrganizationManagement.jsx";
import { Field, FormError, PageHeading, RouteFocus } from "./components/UI.jsx";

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
export default function App() {
  return <AuthProvider><div className="entry-layout"><main id="main-content" className="entry-main" tabIndex={-1}>
    <Routes><Route path="/login" element={<Login />} /><Route element={<ProtectedRoute />}><Route element={<Layout />}><Route path="/organizations" element={<Organizations />} /><Route path="/organizations/new" element={<OrganizationCreate />} /><Route path="/organizations/:organizationId/edit" element={<OrganizationEdit />} /><Route path="/organizations/:organizationId" element={<Workspace />} />
      <Route path="/organizations/:organizationId/portal" element={<VolunteerPortal />} />
      <Route path="/organizations/:organizationId" element={<RosterLayout />}>
        <Route path="groups" element={<GroupDirectory />} />
        <Route path="groups/new" element={<GroupEditor />} />
        <Route path="groups/:groupId" element={<GroupDetail />} />
        <Route path="groups/:groupId/edit" element={<GroupEditor editing />} />
        <Route path="scheduling" element={<SchedulingReadiness />} />
        <Route path="qualifications" element={<QualificationCatalog />} />
        <Route path="qualifications/new" element={<QualificationEditor />} />
        <Route path="qualifications/:qualificationId/edit" element={<QualificationEditor editing />} />
        <Route path="volunteers/:recordId/availability" element={<VolunteerReadiness kind="availability" />} />
        <Route path="volunteers/:recordId/qualifications" element={<VolunteerReadiness kind="qualifications" />} />
        <Route path="volunteers/:recordId/eligibility" element={<EligibilityPreview />} />
        <Route path="events" element={<EventDirectory />} />
        <Route path="events/new" element={<EventEditor />} />
        <Route path="events/:eventId" element={<EventDetailPage />} />
        <Route path="events/:eventId/edit" element={<EventEditor editing />} />
        {["contacts", "volunteers"].map((kind) => <Route key={kind} path={kind}>
          <Route index element={<RosterDirectory key={kind} kind={kind} />} />
          <Route path="new" element={<RosterEditor key={kind} kind={kind} />} />
          <Route path=":recordId" element={<RosterDetail key={kind} kind={kind} />} />
          <Route path=":recordId/edit" element={<RosterEditor key={kind} kind={kind} editing />} />
        </Route>)}
      </Route></Route></Route><Route path="*" element={<Navigate to="/organizations" replace />} /></Routes>
    {import.meta.env.DEV && <p className="demo-entry"><a href="#/demo">Open local development demo</a> · Fictional browser data, separate from your account.</p>}
  </main></div><RouteFocus /></AuthProvider>;
}
