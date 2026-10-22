import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  BackLink,
  ConfirmDialog,
  EmptyState,
  Field,
  FormError,
  PageHeading,
} from "../components/UI.jsx";
import { useOrganization, useStore } from "../state/Store.jsx";
import { groupFor, saveGroup, validateGroup } from "../state/scheduling.js";
import { uid } from "../state/model.js";

export function Groups() {
  const org = useOrganization();
  const { updateOrganization, setMessage } = useStore();
  const [remove, setRemove] = useState(null);
  const base = `/org/${org.id}`;
  return (
    <>
      <BackLink to={`${base}/volunteers`}>Volunteer Directory</BackLink>
      <PageHeading
        eyebrow="VOLUNTEER SCHEDULING REQUIREMENTS"
        title="Scheduling groups"
        actions={
          <Link className="button primary" to={`${base}/groups/new`}>
            + Create scheduling group
          </Link>
        }
      >
        Required Together keeps individuals at the same event. Each person still
        fills one position, and may have a different role.
      </PageHeading>
      <div className="notice">
        Accounts and scheduling groups are separate. Sharing an account never
        creates a group automatically. Each person can belong to at most one
        group.
      </div>
      {org.schedulingGroups.length ? (
        org.schedulingGroups.map((group) => (
          <section className="panel" key={group.id}>
            <div className="section-heading">
              <div>
                <h2>{group.name}</h2>
                <span className="badge">Required Together</span>
              </div>
              <div className="actions">
                <Link className="button" to={`${base}/groups/${group.id}/edit`}>
                  Edit group
                </Link>
                <button type="button" onClick={() => setRemove(group)}>
                  Remove group
                </button>
              </div>
            </div>
            <ul>
              {group.memberVolunteerIds.map((id) => (
                <li key={id}>
                  <Link to={`${base}/volunteers/${id}`}>
                    {org.volunteers.find((v) => v.id === id)?.name}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))
      ) : (
        <EmptyState
          title="No scheduling groups yet"
          action={
            <Link className="button primary" to={`${base}/groups/new`}>
              Create scheduling group
            </Link>
          }
        >
          Use a group only when two or more people need to volunteer together.
        </EmptyState>
      )}
      {remove && (
        <ConfirmDialog
          title="Remove this scheduling group?"
          confirmLabel="Remove group"
          onCancel={() => setRemove(null)}
          onConfirm={() => {
            updateOrganization(
              org.id,
              (current) => ({
                ...current,
                schedulingGroups: current.schedulingGroups.filter(
                  (g) => g.id !== remove.id,
                ),
              }),
              `Removed scheduling group: ${remove.name}.`,
            );
            setMessage(
              "Group removed. Individual volunteer profiles are unchanged.",
            );
            setRemove(null);
          }}
        >
          <p>
            {remove.name} will no longer require its members to stay together.
            No volunteer profiles will be deleted. Existing schedules will need
            review.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
export function GroupForm() {
  const org = useOrganization();
  const { groupId } = useParams();
  const original = org.schedulingGroups.find((g) => g.id === groupId);
  const [form, setForm] = useState(() =>
    original
      ? structuredClone(original)
      : {
          id: uid(),
          name: "",
          memberVolunteerIds: [],
          rule: "required-together",
        },
  );
  const [error, setError] = useState("");
  const { updateOrganization, setMessage } = useStore();
  const navigate = useNavigate();
  const base = `/org/${org.id}`;
  if (groupId && !original)
    return (
      <EmptyState
        title="Group not found"
        action={<Link to={`${base}/groups`}>Return to groups</Link>}
      >
        Choose an existing group.
      </EmptyState>
    );
  const submit = (e) => {
    e.preventDefault();
    const validation = validateGroup(org, form);
    setError(validation);
    if (validation) return;
    updateOrganization(
      org.id,
      (current) => saveGroup(current, form),
      `${original ? "Updated" : "Created"} scheduling group: ${form.name.trim()}.`,
    );
    setMessage(
      "Required-together group saved. Existing schedules may need review.",
    );
    navigate(`${base}/groups`);
  };
  return (
    <>
      <BackLink to={`${base}/groups`}>Scheduling groups</BackLink>
      <PageHeading
        eyebrow="REQUIRED TOGETHER"
        title={original ? "Edit scheduling group" : "Create scheduling group"}
      >
        Choose two or more individual profiles, from any accounts.
      </PageHeading>
      <form className="panel form-panel" onSubmit={submit}>
        <FormError error={error} />
        <Field label="Group name" required>
          <input
            required
            maxLength={120}
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
          />
        </Field>
        <p>
          <strong>Rule: Required Together.</strong> The generator places every
          member at the same event or leaves the group unassigned.
        </p>
        <fieldset className="checkbox-list">
          <legend>
            Group members · {form.memberVolunteerIds.length} selected
          </legend>
          {org.volunteers.map((volunteer) => {
            const currentGroup = groupFor(org, volunteer.id);
            const taken = currentGroup && currentGroup.id !== form.id;
            return (
              <label key={volunteer.id}>
                <input
                  type="checkbox"
                  disabled={Boolean(taken)}
                  checked={form.memberVolunteerIds.includes(volunteer.id)}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      memberVolunteerIds: e.target.checked
                        ? [...form.memberVolunteerIds, volunteer.id]
                        : form.memberVolunteerIds.filter(
                            (id) => id !== volunteer.id,
                          ),
                    })
                  }
                />
                <span>
                  {volunteer.name}
                  <small>
                    {taken
                      ? `Already in ${currentGroup.name}`
                      : `${volunteer.status} · ${org.accounts.find((a) => a.id === volunteer.accountId)?.name || "Account contact"}`}
                  </small>
                </span>
              </label>
            );
          })}
        </fieldset>
        {!org.volunteers.length && (
          <p>Add individual volunteer profiles before creating a group.</p>
        )}
        <div className="form-actions">
          <Link className="button" to={`${base}/groups`}>
            Cancel
          </Link>
          <button type="submit" className="primary">
            Save scheduling group
          </button>
        </div>
      </form>
    </>
  );
}
