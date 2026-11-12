import { useState } from "react";
import {
  Link,
  NavLink,
  Navigate,
  Outlet,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";
import { useOrganization, useStore } from "./state/Store.jsx";
import { ConfirmDialog, PageHeading, RouteFocus } from "./components/UI.jsx";
import {
  OrganizationForm,
  OrganizationSelection,
} from "./pages/Organizations.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Scheduling from "./pages/Scheduling.jsx";
import Availability from "./pages/Availability.jsx";
import { Groups, GroupForm } from "./pages/Groups.jsx";
import { EventDetail, EventForm, Events } from "./pages/Events.jsx";
import {
  AccountDetail,
  AccountForm,
  VolunteerDetail,
  VolunteerForm,
  Volunteers,
} from "./pages/Volunteers.jsx";

const nav = [
  ["dashboard", "Dashboard", "01"],
  ["events", "Events", "02"],
  ["volunteers", "Volunteers", "03"],
  ["scheduling", "Scheduling", "04"],
  ["notifications", "Notifications", "05", true],
  ["reports", "Reports", "06", true],
  ["settings", "Organization Settings", "07", true],
];
function Shell() {
  const org = useOrganization();
  const [resetOpen, setResetOpen] = useState(false);
  const { reset } = useStore();
  const navigate = useNavigate();
  if (!org) return <Navigate to="/" replace />;
  const base = `/org/${org.id}`;
  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Coordinator navigation">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            V
          </span>
          <span>
            Volunteer Desk<small>COORDINATOR WORKSPACE</small>
          </span>
        </Link>
        <div className="sidebar-label">WORKSPACE</div>
        <nav>
          {nav.map(([path, label, number, soon]) => (
            <NavLink
              to={`${base}/${path}`}
              key={path}
              className={({ isActive }) =>
                isActive ? "nav-item active" : "nav-item"
              }
            >
              <span className="nav-number" aria-hidden="true">
                {number}
              </span>
              <span>
                {label}
                {soon && <small> Coming Soon</small>}
              </span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <Link className="portal-link" to={`${base}/portal`}>
            Volunteer Portal Preview<small>Coming Soon</small>
          </Link>
          <div className="prototype-label">
            EECS 497 · LOW-FIDELITY PROTOTYPE
            <br />
            Priority 2 · Scheduling demonstration
          </div>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div>
            <span className="topbar-label">CURRENT ORGANIZATION</span>
            <strong>{org.name}</strong>
          </div>
          <Link to="/" className="button compact">
            Switch organization
          </Link>
          <span className="demo-tag">Demo mode</span>
        </header>
        <main id="main-content" tabIndex={-1}>
          <Outlet />
        </main>
        <footer>
          <span>Local demo · Changes are saved in this browser.</span>
          <button
            type="button"
            className="text-button"
            onClick={() => setResetOpen(true)}
          >
            Reset Demo Data
          </button>
        </footer>
      </div>
      {resetOpen && (
        <ConfirmDialog
          title="Reset all demo data?"
          confirmLabel="Reset Demo Data"
          onCancel={() => setResetOpen(false)}
          onConfirm={() => {
            reset();
            setResetOpen(false);
            navigate("/");
          }}
        >
          <p>
            This removes all organizations, events, accounts, and profiles you
            created in this browser, and restores the original sample data.
          </p>
        </ConfirmDialog>
      )}
    </div>
  );
}

const futureDetails = {
  notifications: [
    "Notifications",
    "Notification previews and communication workflows are planned for Priority 3.",
  ],
  reports: ["Reports", "Reporting is planned for Priority 3."],
  settings: [
    "Organization Settings",
    "Additional organization settings are planned for Priority 3. Organization contact details are shown on the organization selection screen.",
  ],
  portal: [
    "Volunteer Portal Preview",
    "The volunteer-facing experience is planned for Priority 3.",
  ],
  import: [
    "Import Volunteers",
    "Spreadsheet imports are planned for Priority 3. You can create accounts and individual profiles manually now.",
  ],
};
function ComingSoon({ feature }) {
  const org = useOrganization();
  const [title, description] = futureDetails[feature];
  return (
    <>
      <PageHeading eyebrow="FUTURE WORKFLOW" title={title}>
        {description}
      </PageHeading>
      <section className="panel coming-soon">
        <span className="badge">Coming Soon</span>
        <h2>Planned for a later iteration</h2>
        <p>
          This prototype includes the coordinator and scheduling experience.
          This workflow is intentionally reserved for your review and a future
          implementation.
        </p>
        <div className="actions">
          <Link className="button primary" to={`/org/${org.id}/dashboard`}>
            Back to dashboard
          </Link>
          {feature === "import" && (
            <Link className="button" to={`/org/${org.id}/accounts/new`}>
              Create account manually
            </Link>
          )}
        </div>
      </section>
    </>
  );
}
function GlobalFeedback() {
  const { message, setMessage, storageError, recoveryError } = useStore();
  return (
    <div className="global-feedback">
      {storageError && (
        <div className="notice error" role="alert">
          {recoveryError
            ? "Saved data could not be read. The original entry is preserved, and this session uses temporary sample data. Use Reset Demo Data only when you want to replace that entry and resume saving."
            : "Browser storage is unavailable or full. You can keep working, but your latest changes may not survive a refresh."}
        </div>
      )}
      {message && (
        <div className="notice success" role="status">
          <span>{message}</span>
          <button
            aria-label="Dismiss message"
            type="button"
            onClick={() => setMessage("")}
          >
            Dismiss
          </button>
        </div>
      )}
    </div>
  );
}

export default function App() {
  return (
    <>
      <a
        className="skip-link"
        href="#main-content"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("main-content")?.focus();
        }}
      >
        Skip to main content
      </a>
      <GlobalFeedback />
      <Routes>
        <Route path="/" element={<OrganizationSelection />} />
        <Route path="/organizations/new" element={<OrganizationForm />} />
        <Route path="/org/:orgId" element={<Shell />}>
          <Route path="scheduling" element={<Scheduling />} />
          <Route path="groups" element={<Groups />} />
          <Route path="groups/new" element={<GroupForm />} />
          <Route path="groups/:groupId/edit" element={<GroupForm />} />
          <Route
            path="volunteers/:volunteerId/availability"
            element={<Availability />}
          />
          <Route index element={<Navigate to="dashboard" replace />} />
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="events" element={<Events />} />
          <Route path="events/new" element={<EventForm />} />
          <Route path="events/:eventId" element={<EventDetail />} />
          <Route path="events/:eventId/edit" element={<EventForm />} />
          <Route path="volunteers" element={<Volunteers />} />
          <Route path="volunteers/new" element={<VolunteerForm />} />
          <Route path="volunteers/:volunteerId" element={<VolunteerDetail />} />
          <Route
            path="volunteers/:volunteerId/edit"
            element={<VolunteerForm />}
          />
          <Route path="accounts/new" element={<AccountForm />} />
          <Route path="accounts/:accountId" element={<AccountDetail />} />
          <Route path="accounts/:accountId/edit" element={<AccountForm />} />
          {Object.keys(futureDetails).map((feature) => (
            <Route
              key={feature}
              path={feature}
              element={<ComingSoon feature={feature} />}
            />
          ))}
          <Route path="*" element={<Navigate to="dashboard" replace />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <RouteFocus />
    </>
  );
}
