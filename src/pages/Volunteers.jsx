import { useState } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useOrganization } from "../state/Store.jsx";
import {
  BackLink,
  Badge,
  ConfirmDialog,
  EmptyState,
  Field,
  FormError,
  PageHeading,
} from "../components/UI.jsx";
import { formatDate, uid } from "../state/model.js";
import { useStore } from "../state/Store.jsx";
import {
  availabilitySummary,
  emptyAvailability,
  parseTags,
} from "../state/availability.js";
import { assignmentIssues, groupFor } from "../state/scheduling.js";

const newProfile = (accountId = "") => ({
  id: uid(),
  accountId,
  name: "",
  email: "",
  phone: "",
  preferredRoles: [],
  status: "Active",
  availabilitySummary: "Not provided",
  availability: emptyAvailability(),
  qualifications: [],
});
const parseRoles = (value) => [
  ...new Set(
    value
      .split(",")
      .map((role) => role.trim())
      .filter(Boolean),
  ),
];
const accountFor = (org, profile) =>
  org.accounts.find((account) => account.id === profile.accountId);
function Contact({ profile, org }) {
  const account = accountFor(org, profile);
  return (
    <span className="contact-cell">
      <span>{profile.email || account?.email || "No email provided"}</span>
      <small>
        {profile.phone || account?.phone || "No phone provided"}
        {!profile.email && account?.email ? " · Account contact" : ""}
      </small>
    </span>
  );
}

export function Volunteers() {
  const org = useOrganization();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "accounts" ? "accounts" : "profiles";
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("All");
  const base = `/org/${org.id}`;
  const profiles = org.volunteers.filter(
    (profile) =>
      `${profile.name} ${profile.email} ${profile.phone} ${accountFor(org, profile)?.name} ${accountFor(org, profile)?.email} ${profile.preferredRoles.join(" ")}`
        .toLowerCase()
        .includes(search.toLowerCase()) &&
      (status === "All" || profile.status === status),
  );
  const accounts = org.accounts.filter((account) =>
    `${account.name} ${account.email} ${account.phone} ${org.volunteers
      .filter((v) => v.accountId === account.id)
      .map((v) => v.name)
      .join(" ")}`
      .toLowerCase()
      .includes(search.toLowerCase()),
  );
  return (
    <>
      <PageHeading
        eyebrow="KNOW YOUR COMMUNITY"
        title="Volunteer Directory"
        actions={
          <>
            <Link className="button" to={`${base}/import`}>
              Import · Coming Soon
            </Link>
            <Link className="button primary" to={`${base}/accounts/new`}>
              + Create account & profiles
            </Link>
          </>
        }
      >
        Manage individual people and the accounts responsible for their
        profiles.
      </PageHeading>
      <div className="directory-summary">
        <span>
          <strong>{org.volunteers.length}</strong> volunteer profiles
        </span>
        <span>
          <strong>{org.accounts.length}</strong> accounts
        </span>
        <p>
          One account can manage several people. Sharing an account does not
          create a scheduling group.
        </p>
      </div>
      <div className="view-bar">
        <div className="segmented" aria-label="Directory view">
          <button
            type="button"
            aria-pressed={tab === "profiles"}
            onClick={() => setParams({ tab: "profiles" })}
          >
            Volunteer profiles
          </button>
          <button
            type="button"
            aria-pressed={tab === "accounts"}
            onClick={() => setParams({ tab: "accounts" })}
          >
            Accounts
          </button>
          <Link className="button" to={`${base}/groups`}>
            Scheduling groups
          </Link>
        </div>
        {org.accounts.length > 0 && (
          <Link className="button" to={`${base}/volunteers/new`}>
            + Add profile to account
          </Link>
        )}
      </div>
      <section className="panel">
        <div className="filter-bar">
          <Field
            label={tab === "profiles" ? "Search volunteers" : "Search accounts"}
          >
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={
                tab === "profiles"
                  ? "Name, contact, account, or preferred role"
                  : "Name, email, or linked profile"
              }
            />
          </Field>
          {tab === "profiles" && (
            <Field label="Volunteer status">
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                {["All", "Active", "Inactive"].map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </Field>
          )}
        </div>
        {tab === "profiles" ? (
          !org.volunteers.length ? (
            <EmptyState
              title="This organization has no registered volunteers"
              action={
                <Link className="button primary" to={`${base}/accounts/new`}>
                  Create your first account & profiles
                </Link>
              }
            >
              Create an account for one person or for someone who manages
              several profiles.
            </EmptyState>
          ) : profiles.length ? (
            <div className="table-scroll">
              <table className="directory-table">
                <caption className="sr-only">
                  Volunteer profiles matching your filters
                </caption>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Contact</th>
                    <th>Account</th>
                    <th>Scheduling group</th>
                    <th>Availability</th>
                    <th>Preferred roles</th>
                    <th>Assignments</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {profiles.map((profile) => (
                    <tr key={profile.id}>
                      <td>
                        <Link
                          className="strong-link"
                          to={`${base}/volunteers/${profile.id}`}
                        >
                          {profile.name}
                        </Link>
                      </td>
                      <td>
                        <Contact profile={profile} org={org} />
                      </td>
                      <td>
                        <Link to={`${base}/accounts/${profile.accountId}`}>
                          {accountFor(org, profile)?.name}
                        </Link>
                      </td>
                      <td>
                        <Link to={`${base}/groups`}>
                          {groupFor(org, profile.id)?.name || "No group"}
                        </Link>
                      </td>
                      <td>
                        {availabilitySummary(profile)}
                        <small>
                          <Link
                            to={`${base}/volunteers/${profile.id}/availability`}
                          >
                            Edit availability
                          </Link>
                        </small>
                      </td>
                      <td>
                        {profile.preferredRoles.join(", ") || "Not provided"}
                      </td>
                      <td>
                        {
                          org.assignments.filter(
                            (a) => a.volunteerId === profile.id,
                          ).length
                        }
                      </td>
                      <td>
                        <Badge>{profile.status}</Badge>
                      </td>
                      <td>
                        <Link
                          to={`${base}/volunteers/${profile.id}/edit`}
                          aria-label={`Edit ${profile.name}`}
                        >
                          Edit
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState title="No matching volunteers">
              Try another search or change the status filter.
            </EmptyState>
          )
        ) : !org.accounts.length ? (
          <EmptyState
            title="No accounts yet"
            action={
              <Link className="button primary" to={`${base}/accounts/new`}>
                Create an account
              </Link>
            }
          >
            An account is the contact responsible for one or more volunteer
            profiles.
          </EmptyState>
        ) : accounts.length ? (
          <div className="table-scroll">
            <table>
              <caption className="sr-only">
                Accounts matching your search
              </caption>
              <thead>
                <tr>
                  <th>Account contact</th>
                  <th>Email & phone</th>
                  <th>Volunteer profiles</th>
                  <th>Account type</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((account) => {
                  const linked = org.volunteers.filter(
                    (profile) => profile.accountId === account.id,
                  );
                  return (
                    <tr key={account.id}>
                      <td>
                        <Link
                          className="strong-link"
                          to={`${base}/accounts/${account.id}`}
                        >
                          {account.name}
                        </Link>
                      </td>
                      <td>
                        {account.email}
                        <small>{account.phone || "No phone provided"}</small>
                      </td>
                      <td>
                        <strong>
                          {linked.length}{" "}
                          {linked.length === 1 ? "person" : "people"}
                        </strong>
                        <small>
                          {linked.map((profile) => profile.name).join(", ") ||
                            "No linked profiles"}
                        </small>
                      </td>
                      <td>{account.source}</td>
                      <td>
                        <Link
                          to={`${base}/accounts/${account.id}/edit`}
                          aria-label={`Edit account ${account.name}`}
                        >
                          Edit
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No matching accounts">
            Try another name, email, or linked profile.
          </EmptyState>
        )}
      </section>
    </>
  );
}

export function AccountForm() {
  const org = useOrganization();
  const { accountId } = useParams();
  const original = org.accounts.find((account) => account.id === accountId);
  const [account, setAccount] = useState(() =>
    original
      ? { ...original }
      : {
          id: uid(),
          name: "",
          email: "",
          phone: "",
          source: "Coordinator-created (demo)",
        },
  );
  const [profiles, setProfiles] = useState(() => [
    { ...newProfile(), rolesText: "" },
  ]);
  const [error, setError] = useState("");
  const { updateOrganization, setMessage } = useStore();
  const navigate = useNavigate();
  const base = `/org/${org.id}`;
  if (accountId && !original)
    return (
      <EmptyState
        title="Account not found"
        action={
          <Link to={`${base}/volunteers?tab=accounts`}>Return to accounts</Link>
        }
      >
        Choose an existing account to edit.
      </EmptyState>
    );
  const field = (name) => ({
    value: account[name],
    onChange: (e) => setAccount({ ...account, [name]: e.target.value }),
  });
  const changeProfile = (id, key, value) =>
    setProfiles(
      profiles.map((profile) =>
        profile.id === id ? { ...profile, [key]: value } : profile,
      ),
    );
  const submit = (e) => {
    e.preventDefault();
    if (!account.name.trim() || !account.email.trim()) {
      setError("Enter the account contact name and email.");
      return;
    }
    if (
      !original &&
      (!profiles.length || profiles.some((profile) => !profile.name.trim()))
    ) {
      setError("Add at least one profile and enter a name for each person.");
      return;
    }
    const savedAccount = {
      ...account,
      name: account.name.trim(),
      email: account.email.trim(),
      phone: account.phone.trim(),
    };
    const savedProfiles = profiles.map(({ rolesText, ...profile }) => ({
      ...profile,
      name: profile.name.trim(),
      email: profile.email.trim(),
      phone: profile.phone.trim(),
      accountId: account.id,
      preferredRoles: parseRoles(rolesText),
    }));
    updateOrganization(
      org.id,
      (current) => ({
        ...current,
        accounts: original
          ? current.accounts.map((item) =>
              item.id === account.id ? savedAccount : item,
            )
          : [...current.accounts, savedAccount],
        volunteers: original
          ? current.volunteers
          : [...current.volunteers, ...savedProfiles],
      }),
      original
        ? `Updated account contact: ${savedAccount.name}.`
        : `Created account ${savedAccount.name} with ${profiles.length} volunteer ${profiles.length === 1 ? "profile" : "profiles"}.`,
    );
    setMessage(
      original
        ? "Account contact updated."
        : `Account created with ${profiles.length} individual volunteer ${profiles.length === 1 ? "profile" : "profiles"}.`,
    );
    navigate(`${base}/accounts/${account.id}`);
  };
  return (
    <>
      <BackLink
        to={
          original
            ? `${base}/accounts/${account.id}`
            : `${base}/volunteers?tab=accounts`
        }
      >
        {original ? "Account details" : "Volunteer Directory"}
      </BackLink>
      <PageHeading
        eyebrow="ACCOUNT MANAGEMENT"
        title={original ? "Edit account" : "Create account & profiles"}
      >
        An account is a contact responsible for one or more people. Each
        volunteer profile represents one individual.
      </PageHeading>
      <form className="form-stack" onSubmit={submit}>
        <FormError error={error} />
        <section className="panel form-panel">
          <h2>Account contact</h2>
          <p className="form-note">
            Fields marked * are required. No sign-in or password is needed for
            this demo.
          </p>
          <Field label="Account contact name" required>
            <input
              required
              maxLength={120}
              autoComplete="name"
              {...field("name")}
            />
          </Field>
          <div className="form-grid">
            <Field label="Account email" required>
              <input
                type="email"
                required
                autoComplete="email"
                {...field("email")}
              />
            </Field>
            <Field label="Account phone">
              <input
                type="tel"
                maxLength={40}
                autoComplete="tel"
                {...field("phone")}
              />
            </Field>
          </div>
          <p className="muted">
            Profiles without their own contact details use this account’s
            contact information.
          </p>
        </section>
        {!original && (
          <section className="panel">
            <div className="section-heading">
              <div>
                <h2>Individual volunteer profiles</h2>
                <p className="muted">
                  Add a separate profile for each person who will volunteer.
                </p>
              </div>
              <span className="badge">
                {profiles.length} {profiles.length === 1 ? "person" : "people"}{" "}
                in this account
              </span>
            </div>
            {profiles.map((profile, index) => (
              <fieldset className="profile-fieldset" key={profile.id}>
                <legend>Person {index + 1}</legend>
                <div className="form-grid">
                  <Field label="Volunteer name" required>
                    <input
                      required
                      maxLength={120}
                      value={profile.name}
                      onChange={(e) =>
                        changeProfile(profile.id, "name", e.target.value)
                      }
                    />
                  </Field>
                  <Field
                    label="Preferred roles"
                    hint="Optional; separate roles with commas."
                  >
                    <input
                      maxLength={300}
                      value={profile.rolesText}
                      onChange={(e) =>
                        changeProfile(profile.id, "rolesText", e.target.value)
                      }
                    />
                  </Field>
                  <Field
                    label="Profile email"
                    hint="Optional; uses account email if blank."
                  >
                    <input
                      type="email"
                      value={profile.email}
                      onChange={(e) =>
                        changeProfile(profile.id, "email", e.target.value)
                      }
                    />
                  </Field>
                  <Field label="Profile phone">
                    <input
                      type="tel"
                      maxLength={40}
                      value={profile.phone}
                      onChange={(e) =>
                        changeProfile(profile.id, "phone", e.target.value)
                      }
                    />
                  </Field>
                </div>
                <button
                  type="button"
                  disabled={profiles.length === 1}
                  aria-label={`Remove person ${index + 1}`}
                  onClick={() =>
                    setProfiles(
                      profiles.filter((item) => item.id !== profile.id),
                    )
                  }
                >
                  Remove person
                </button>
              </fieldset>
            ))}
            <button
              type="button"
              onClick={() =>
                setProfiles([...profiles, { ...newProfile(), rolesText: "" }])
              }
            >
              + Add another person
            </button>
            <p className="muted">
              These people share an account only. Manage Required Together rules
              separately in Scheduling groups.
            </p>
          </section>
        )}
        <div className="form-actions">
          <Link
            className="button"
            to={
              original
                ? `${base}/accounts/${account.id}`
                : `${base}/volunteers?tab=accounts`
            }
          >
            Cancel
          </Link>
          <button className="primary" type="submit">
            {original ? "Save account" : "Create account & profiles"}
          </button>
        </div>
      </form>
    </>
  );
}

export function AccountDetail() {
  const org = useOrganization();
  const { accountId } = useParams();
  const account = org.accounts.find((a) => a.id === accountId);
  const base = `/org/${org.id}`;
  if (!account)
    return (
      <EmptyState
        title="Account not found"
        action={
          <Link to={`${base}/volunteers?tab=accounts`}>Return to accounts</Link>
        }
      >
        It may have been removed by a demo reset.
      </EmptyState>
    );
  const linked = org.volunteers.filter(
    (profile) => profile.accountId === account.id,
  );
  return (
    <>
      <BackLink to={`${base}/volunteers?tab=accounts`}>All accounts</BackLink>
      <PageHeading
        eyebrow="ACCOUNT DETAILS"
        title={account.name}
        actions={
          <Link
            className="button primary"
            to={`${base}/accounts/${account.id}/edit`}
          >
            Edit account
          </Link>
        }
      >
        {linked.length} individual volunteer{" "}
        {linked.length === 1 ? "profile is" : "profiles are"} linked to this
        account.
      </PageHeading>
      <section className="panel">
        <h2>Account contact</h2>
        <dl className="detail-list">
          <div>
            <dt>Email</dt>
            <dd>{account.email}</dd>
          </div>
          <div>
            <dt>Phone</dt>
            <dd>{account.phone || "Not provided"}</dd>
          </div>
          <div>
            <dt>Account type</dt>
            <dd>{account.source}</dd>
          </div>
        </dl>
      </section>
      <section className="panel">
        <div className="section-heading">
          <h2>Linked volunteer profiles</h2>
          <Link
            className="button"
            to={`${base}/volunteers/new?account=${account.id}`}
          >
            + Add profile
          </Link>
        </div>
        <p className="muted">
          Profiles sharing this account are not automatically required to
          volunteer together.
        </p>
        {linked.length ? (
          <ul className="simple-list">
            {linked.map((profile) => (
              <li key={profile.id}>
                <Link to={`${base}/volunteers/${profile.id}`}>
                  {profile.name}
                </Link>
                <Badge>{profile.status}</Badge>
              </li>
            ))}
          </ul>
        ) : (
          <p>
            No profiles are currently linked to this account. Add a profile, or
            choose this account when editing an existing profile.
          </p>
        )}
      </section>
      <div className="notice">
        <div>
          <strong>Demonstration account only.</strong>
          {account.source === "Coordinator-created (demo)" && (
            <p>
              Illustrative initial credential: <code>password</code> (demo text
              only).
            </p>
          )}
          <p>
            No credentials are stored or checked. A production system would use
            secure account activation or password setup.
          </p>
        </div>
      </div>
    </>
  );
}

export function VolunteerForm() {
  const org = useOrganization();
  const { volunteerId } = useParams();
  const [params] = useSearchParams();
  const original = org.volunteers.find((profile) => profile.id === volunteerId);
  const [form, setForm] = useState(() =>
    original
      ? structuredClone(original)
      : newProfile(
          org.accounts.some((a) => a.id === params.get("account"))
            ? params.get("account")
            : org.accounts[0]?.id || "",
        ),
  );
  const [rolesText, setRolesText] = useState(
    () => original?.preferredRoles.join(", ") || "",
  );
  const [qualificationsText, setQualificationsText] = useState(
    () => original?.qualifications?.join(", ") || "",
  );
  const [error, setError] = useState("");
  const [confirmInactive, setConfirmInactive] = useState(false);
  const { updateOrganization, setMessage } = useStore();
  const navigate = useNavigate();
  const base = `/org/${org.id}`;
  if (volunteerId && !original)
    return (
      <EmptyState
        title="Volunteer not found"
        action={<Link to={`${base}/volunteers`}>Return to directory</Link>}
      >
        Choose an existing profile to edit.
      </EmptyState>
    );
  if (!org.accounts.length)
    return (
      <EmptyState
        title="Create an account first"
        action={
          <Link className="button primary" to={`${base}/accounts/new`}>
            Create account & profiles
          </Link>
        }
      >
        Each volunteer profile needs an account contact.
      </EmptyState>
    );
  const field = (name) => ({
    value: form[name],
    onChange: (e) => setForm({ ...form, [name]: e.target.value }),
  });
  const commit = () => {
    const profile = {
      ...form,
      name: form.name.trim(),
      email: form.email.trim(),
      phone: form.phone.trim(),
      preferredRoles: parseRoles(rolesText),
      qualifications: parseTags(qualificationsText),
    };
    updateOrganization(
      org.id,
      (current) => ({
        ...current,
        volunteers: original
          ? current.volunteers.map((item) =>
              item.id === form.id ? profile : item,
            )
          : [...current.volunteers, profile],
      }),
      `${original ? "Updated" : "Added"} volunteer profile: ${profile.name}.`,
    );
    setMessage(
      `${profile.name}’s profile ${original ? "updated" : "created"}.`,
    );
    navigate(`${base}/volunteers/${form.id}`);
  };
  const submit = (e) => {
    e.preventDefault();
    if (
      !form.name.trim() ||
      !org.accounts.some((account) => account.id === form.accountId)
    ) {
      setError("Enter a volunteer name and select an existing account.");
      return;
    }
    if (original?.status === "Active" && form.status === "Inactive")
      setConfirmInactive(true);
    else commit();
  };
  return (
    <>
      <BackLink
        to={original ? `${base}/volunteers/${form.id}` : `${base}/volunteers`}
      >
        {original ? "Volunteer profile" : "Volunteer Directory"}
      </BackLink>
      <PageHeading
        eyebrow="VOLUNTEER PROFILE"
        title={original ? "Edit volunteer profile" : "Add volunteer profile"}
      >
        Manage one person’s details and the account responsible for their
        profile.
      </PageHeading>
      <form className="form-stack" onSubmit={submit}>
        <FormError error={error} />
        <section className="panel form-panel">
          <h2>Personal information</h2>
          <p className="form-note">Fields marked * are required.</p>
          <Field label="Volunteer name" required>
            <input required maxLength={120} {...field("name")} />
          </Field>
          <Field
            label="Associated account"
            required
            hint="Changing this account moves the profile’s account association only."
          >
            <select required {...field("accountId")}>
              {org.accounts.map((account) => (
                <option key={account.id} value={account.id}>
                  {account.name} — {account.email}
                </option>
              ))}
            </select>
          </Field>
          <div className="form-grid">
            <Field
              label="Profile email"
              hint="Optional; uses account email if blank."
            >
              <input type="email" {...field("email")} />
            </Field>
            <Field
              label="Profile phone"
              hint="Optional; uses account phone if blank."
            >
              <input type="tel" maxLength={40} {...field("phone")} />
            </Field>
          </div>
          <Field
            label="Preferred roles"
            hint="Separate roles with commas. A preference is not an eligibility approval or an assignment."
          >
            <input
              maxLength={300}
              value={rolesText}
              onChange={(e) => setRolesText(e.target.value)}
            />
          </Field>
          <Field label="Volunteer status">
            <select {...field("status")}>
              <option>Active</option>
              <option>Inactive</option>
            </select>
          </Field>
          <Field
            label="Qualification tags"
            hint="Confirmed qualifications only; separate tags with commas. These must match the tags required by event roles."
          >
            <input
              maxLength={500}
              value={qualificationsText}
              onChange={(e) => setQualificationsText(e.target.value)}
            />
          </Field>
        </section>
        <div className="notice">
          Manage availability from this person’s profile, and Required Together
          rules in Scheduling groups. Profiles sharing an account are not
          automatically scheduled together.
        </div>
        <div className="form-actions">
          <Link
            className="button"
            to={
              original ? `${base}/volunteers/${form.id}` : `${base}/volunteers`
            }
          >
            Cancel
          </Link>
          <button type="submit" className="primary">
            {original ? "Save profile" : "Add profile"}
          </button>
        </div>
      </form>
      {confirmInactive && (
        <ConfirmDialog
          title="Mark this volunteer inactive?"
          confirmLabel="Save inactive profile"
          onCancel={() => setConfirmInactive(false)}
          onConfirm={commit}
        >
          <p>
            The profile stays in the directory and registered-profile total.
            Existing assignments remain visible and schedules are marked for
            review. Inactive profiles cannot receive new assignments.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

export function VolunteerDetail() {
  const org = useOrganization();
  const { volunteerId } = useParams();
  const profile = org.volunteers.find((v) => v.id === volunteerId);
  const base = `/org/${org.id}`;
  if (!profile)
    return (
      <EmptyState
        title="Volunteer not found"
        action={<Link to={`${base}/volunteers`}>Return to directory</Link>}
      >
        It may have been removed by a demo reset.
      </EmptyState>
    );
  const account = accountFor(org, profile);
  const assigned = org.assignments.filter((a) => a.volunteerId === profile.id);
  const interested = org.events.filter((event) =>
    event.interestedVolunteerIds.includes(profile.id),
  );
  return (
    <>
      <BackLink to={`${base}/volunteers`}>Volunteer Directory</BackLink>
      <PageHeading
        eyebrow="VOLUNTEER PROFILE"
        title={profile.name}
        actions={
          <Link
            className="button primary"
            to={`${base}/volunteers/${profile.id}/edit`}
          >
            Edit profile
          </Link>
        }
      >
        One individual volunteer · Managed by {account?.name}
      </PageHeading>
      <div className="detail-grid">
        <section className="panel">
          <div className="section-heading">
            <h2>Profile information</h2>
            <Badge>{profile.status}</Badge>
          </div>
          <dl className="detail-list">
            <div>
              <dt>Contact</dt>
              <dd>
                <Contact profile={profile} org={org} />
              </dd>
            </div>
            <div>
              <dt>Associated account</dt>
              <dd>
                <Link to={`${base}/accounts/${profile.accountId}`}>
                  {account?.name}
                </Link>
              </dd>
            </div>
            <div>
              <dt>Preferred roles</dt>
              <dd>{profile.preferredRoles.join(", ") || "Not provided"}</dd>
            </div>
            <div>
              <dt>Qualifications</dt>
              <dd>{profile.qualifications?.join(", ") || "None confirmed"}</dd>
            </div>
            <div>
              <dt>Scheduling group</dt>
              <dd>
                <Link to={`${base}/groups`}>
                  {groupFor(org, profile.id)?.name || "No group"}
                </Link>
              </dd>
            </div>
          </dl>
        </section>
        <section className="panel">
          <div className="section-heading">
            <h2>Availability</h2>
            <Link
              className="button"
              to={`${base}/volunteers/${profile.id}/availability`}
            >
              Edit availability
            </Link>
          </div>
          <p>{availabilitySummary(profile)}</p>
          <p className="muted">
            Availability, event interest, and an approved assignment are
            separate concepts. Only confirmed time intervals are used for
            automatic scheduling.
          </p>
          <h3>Event interests (sample)</h3>
          {interested.length ? (
            <ul>
              {interested.map((event) => (
                <li key={event.id}>
                  <Link to={`${base}/events/${event.id}`}>{event.name}</Link>
                </li>
              ))}
            </ul>
          ) : (
            <p>No event interest recorded.</p>
          )}
        </section>
      </div>
      <section className="panel">
        <div className="section-heading">
          <h2>Assignments</h2>
          <span className="muted">
            Current assignments · {assigned.length} total
          </span>
        </div>
        <p>
          <Link className="button" to={`${base}/scheduling`}>
            Review scheduling
          </Link>
        </p>
        {assignmentIssues(
          org,
          org.assignments,
          org.events.map((e) => e.id),
          org.publishedSchedule?.overrides || [],
          { requireOpen: false },
        )
          .filter(
            (issue) =>
              issue.volunteerId === profile.id ||
              (issue.groupId &&
                groupFor(org, profile.id)?.id === issue.groupId),
          )
          .map((issue, index) => (
            <div className="notice error" key={index}>
              {issue.message}
            </div>
          ))}
        {assigned.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Date</th>
                  <th>Role</th>
                  <th>Event status</th>
                </tr>
              </thead>
              <tbody>
                {assigned.map((assignment) => {
                  const event = org.events.find(
                    (e) => e.id === assignment.eventId,
                  );
                  return (
                    <tr key={assignment.id}>
                      <td>
                        <Link to={`${base}/events/${event.id}`}>
                          {event.name}
                        </Link>
                      </td>
                      <td>{formatDate(event.date)}</td>
                      <td>
                        {
                          event.roles.find(
                            (role) => role.id === assignment.roleId,
                          )?.name
                        }
                      </td>
                      <td>
                        <Badge>{event.status}</Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p>
            No current assignments recorded. Generate and review a draft in
            Scheduling.
          </p>
        )}
      </section>
    </>
  );
}
