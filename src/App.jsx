import { useRef, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { AuthProvider, ProtectedRoute, SessionGate, useAuth } from "./auth/Auth.jsx";
import { AccountSecurity, RecoverAccount, JoinOrganization } from "./auth/AccountSecurity.jsx";
import { Invitations, VolunteerImport } from "./pages/FeatureManagement.jsx";
import Register from "./auth/Register.jsx";
import Notifications from "./pages/Notifications.jsx";
import Reports from "./pages/Reports.jsx";
import { GroupDirectory, GroupDetail, GroupEditor, SchedulingReadiness } from "./pages/SchedulingManagement.jsx";
import { VolunteerPortal } from "./pages/VolunteerPortal.jsx";
import { QualificationCatalog, QualificationEditor, VolunteerReadiness, EligibilityPreview } from "./pages/ReadinessManagement.jsx";
import { EventDirectory, EventDetailPage, EventEditor } from "./pages/EventManagement.jsx";
import { RosterLayout, RosterDirectory, RosterDetail, RosterEditor } from "./pages/RosterManagement.jsx";
import { message } from "./api/resources.jsx";
import { Organizations, Workspace, OrganizationCreate, OrganizationEdit } from "./pages/OrganizationManagement.jsx";
import { Field, FormError, PageHeading, RouteFocus } from "./components/UI.jsx";
import CoordinatorShell, { EntryFrame } from "./components/CoordinatorShell.jsx";

function Login() {
  const auth = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [error, setError] = useState("");
  const [loginParams] = useSearchParams();
  const join = loginParams.get("join");
  const intended = location.state?.from;
  const destination = join ? `/join?code=${encodeURIComponent(join)}` : typeof intended === "string" && (intended === "/organizations" || intended.startsWith("/organizations/")) ? intended : "/organizations";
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
    <p><Link to="/recover">Forgot your password? Use a recovery code</Link></p>
    <p>New to Volunteer Desk? <Link className="button" to={join ? `/register?join=${encodeURIComponent(join)}` : "/register"}>Create Account</Link></p>
  </section>}</SessionGate>;
}

export default function App() {
  return <AuthProvider>
    <Routes>
      <Route element={<EntryFrame />}>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/recover" element={<RecoverAccount />} />
        <Route path="/join" element={<JoinOrganization />} />
        <Route element={<ProtectedRoute />}>
          <Route path="/organizations" element={<Organizations />} />
          <Route path="/organizations/new" element={<OrganizationCreate />} />
          <Route path="/account/security" element={<AccountSecurity />} />
        </Route>
      </Route>
      <Route element={<ProtectedRoute />}>
        <Route path="/organizations/:organizationId" element={<CoordinatorShell />}>
          <Route index element={<Workspace />} />
          <Route path="edit" element={<OrganizationEdit />} />
          <Route path="portal" element={<VolunteerPortal />} />
          <Route element={<RosterLayout />}>
            <Route path="notifications" element={<Notifications />} />
            <Route path="reports" element={<Reports />} />
            <Route path="invitations" element={<Invitations />} />
            <Route path="imports" element={<VolunteerImport />} />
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
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/organizations" replace />} />
    </Routes>
    {import.meta.env.DEV && <p className="demo-entry demo-floating"><a href="#/demo">Open local development demo</a> · Fictional browser data.</p>}
    <RouteFocus />
  </AuthProvider>;
}
