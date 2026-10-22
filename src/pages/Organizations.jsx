import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  BackLink,
  ConfirmDialog,
  Field,
  FormError,
  PageHeading,
} from "../components/UI.jsx";
import { emptyOrganization } from "../state/model.js";
import { useStore } from "../state/Store.jsx";

function EntryLayout({ children }) {
  return (
    <div className="entry-layout">
      <header className="entry-header">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            V
          </span>
          <span>
            Volunteer Desk<small>EECS 497 · COORDINATOR PROTOTYPE</small>
          </span>
        </Link>
        <span className="demo-tag">Demo mode · No sign-in required</span>
      </header>
      <main id="main-content" className="entry-main" tabIndex={-1}>
        {children}
      </main>
      <footer>
        <span>Priority 1 · A clickable, low-fidelity prototype</span>
        <span>All data stays in this browser.</span>
      </footer>
    </div>
  );
}
export function OrganizationSelection() {
  const { data, reset } = useStore();
  const [resetOpen, setResetOpen] = useState(false);
  return (
    <EntryLayout>
      <PageHeading
        eyebrow="YOUR WORKSPACE"
        title="Choose an organization"
        actions={
          <Link className="button primary" to="/organizations/new">
            + Create organization
          </Link>
        }
      >
        Select the community you’re coordinating, or start a new one.
      </PageHeading>
      <div className="notice">
        This is a local prototype. Explore the sample organization or create
        your own to try the core workflows.
      </div>
      <div className="organization-grid">
        {data.organizations.map((org, index) => (
          <article className="organization-card" key={org.id}>
            <div className="card-top">
              <span className="organization-monogram" aria-hidden="true">
                {org.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="badge">
                {index === 0 && org.id === "community"
                  ? "Sample organization"
                  : "Your organization"}
              </span>
            </div>
            <h2>{org.name}</h2>
            <p>
              {org.description ||
                "A new space to organize your volunteer community."}
            </p>
            <dl className="organization-meta">
              <div>
                <dt>Location</dt>
                <dd>{org.location || "Not provided"}</dd>
              </div>
              <div>
                <dt>Contact</dt>
                <dd>{org.email}</dd>
              </div>
            </dl>
            <div className="card-stats">
              <span>
                <strong>{org.events.length}</strong> events
              </span>
              <span>
                <strong>{org.volunteers.length}</strong> volunteer profiles
              </span>
            </div>
            <Link
              className="button primary full-width"
              to={`/org/${org.id}/dashboard`}
            >
              Open {org.name} <span aria-hidden="true">→</span>
            </Link>
          </article>
        ))}
      </div>
      <div className="entry-reset">
        <p>
          Need a fresh walkthrough? Restore the original sample organization.
        </p>
        <button onClick={() => setResetOpen(true)}>Reset Demo Data</button>
      </div>
      {resetOpen && (
        <ConfirmDialog
          title="Reset all demo data?"
          confirmLabel="Reset Demo Data"
          onCancel={() => setResetOpen(false)}
          onConfirm={() => {
            reset();
            setResetOpen(false);
          }}
        >
          <p>
            All local changes and newly created organizations will be removed.
            The original sample data will be restored.
          </p>
        </ConfirmDialog>
      )}
    </EntryLayout>
  );
}
export function OrganizationForm() {
  const { addOrganization, setMessage } = useStore();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    name: "",
    description: "",
    email: "",
    location: "",
  });
  const [error, setError] = useState("");
  const field = (name) => ({
    value: form[name],
    onChange: (e) => setForm({ ...form, [name]: e.target.value }),
  });
  const submit = (e) => {
    e.preventDefault();
    if (!form.name.trim() || !form.email.trim()) {
      setError("Enter an organization name and contact email.");
      return;
    }
    const org = emptyOrganization(
      Object.fromEntries(
        Object.entries(form).map(([key, value]) => [key, value.trim()]),
      ),
    );
    addOrganization(org);
    setMessage(
      `${org.name} created. Add your first event or volunteer to get started.`,
    );
    navigate(`/org/${org.id}/dashboard`);
  };
  return (
    <EntryLayout>
      <BackLink to="/">All organizations</BackLink>
      <PageHeading eyebrow="NEW WORKSPACE" title="Create an organization">
        Your organization starts with an empty event list and volunteer
        directory.
      </PageHeading>
      <form onSubmit={submit} className="panel form-panel">
        <FormError error={error} />
        <p className="form-note">Fields marked * are required.</p>
        <Field label="Organization name" required>
          <input
            required
            maxLength={120}
            {...field("name")}
            autoComplete="organization"
          />
        </Field>
        <Field label="Description">
          <textarea rows={3} maxLength={1000} {...field("description")} />
        </Field>
        <div className="form-grid">
          <Field label="Contact email" required>
            <input
              type="email"
              required
              {...field("email")}
              autoComplete="email"
            />
          </Field>
          <Field label="Location">
            <input maxLength={200} {...field("location")} />
          </Field>
        </div>
        <div className="form-actions">
          <Link className="button" to="/">
            Cancel
          </Link>
          <button className="primary" type="submit">
            Create organization
          </button>
        </div>
      </form>
    </EntryLayout>
  );
}
