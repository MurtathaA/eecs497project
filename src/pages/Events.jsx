import { useState } from "react";
import SchedulingWarnings from "../components/SchedulingWarnings.jsx";
import { parseTags } from "../state/availability.js";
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
import {
  dateKey,
  eventAssignments,
  formatDate,
  formatTime,
  requiredCount,
  saveEvent,
  uid,
  validateEvent,
} from "../state/model.js";
import { useStore } from "../state/Store.jsx";

function Coverage({ org, event }) {
  const filled = eventAssignments(org, event.id).length;
  const required = requiredCount(event);
  return (
    <span className="coverage">
      <strong>
        {filled} / {required}
      </strong>
      <span className="coverage-track" aria-hidden="true">
        <span
          style={{ width: `${Math.min(100, (filled / required) * 100)}%` }}
        />
      </span>
      <small>{Math.max(0, required - filled)} unfilled</small>
    </span>
  );
}
export function Events() {
  const org = useOrganization();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "calendar" ? "calendar" : "list";
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("All");
  const [priority, setPriority] = useState("All");
  const base = `/org/${org.id}`;
  const events = org.events
    .filter(
      (event) =>
        `${event.name} ${event.location}`
          .toLowerCase()
          .includes(search.toLowerCase()) &&
        (status === "All" || event.status === status) &&
        (priority === "All" || event.priority === priority),
    )
    .sort((a, b) =>
      `${a.date}${a.startTime}`.localeCompare(`${b.date}${b.startTime}`),
    );
  return (
    <>
      <PageHeading
        eyebrow="PLAN YOUR COMMUNITY’S WORK"
        title="Events"
        actions={
          <Link className="button primary" to={`${base}/events/new`}>
            + Create event
          </Link>
        }
      >
        Manage event details and the volunteer roles each event needs.
      </PageHeading>
      <div className="view-bar">
        <div className="segmented" aria-label="Event view">
          <button
            type="button"
            aria-pressed={view === "list"}
            onClick={() => setParams({ view: "list" })}
          >
            List view
          </button>
          <button
            type="button"
            aria-pressed={view === "calendar"}
            onClick={() => setParams({ view: "calendar" })}
          >
            Calendar view
          </button>
        </div>
        <span className="muted">
          {org.events.length} total{" "}
          {org.events.length === 1 ? "event" : "events"} · Times are local
        </span>
      </div>
      <section className="panel">
        <div className="filter-bar">
          <Field label="Search events">
            <input
              type="search"
              placeholder="Search by name or location"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </Field>
          <Field label="Status">
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              {["All", "Draft", "Open", "Cancelled"].map((option) => (
                <option key={option}>{option}</option>
              ))}
            </select>
          </Field>
          <Field label="Priority">
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
            >
              {["All", "High", "Medium", "Low"].map((option) => (
                <option key={option}>{option}</option>
              ))}
            </select>
          </Field>
        </div>
        {!org.events.length ? (
          <EmptyState
            title="No events have been created yet"
            action={
              <Link className="button primary" to={`${base}/events/new`}>
                Create your first event
              </Link>
            }
          >
            Start with an event name, a time, and the roles you need.
          </EmptyState>
        ) : view === "calendar" ? (
          <Calendar events={events} base={base} />
        ) : events.length ? (
          <div className="table-scroll">
            <table>
              <caption className="sr-only">
                {events.length} events matching your filters
              </caption>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Date & time</th>
                  <th>Location</th>
                  <th>Positions filled / required</th>
                  <th>Priority</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {events.map((event) => (
                  <tr key={event.id}>
                    <td>
                      <Link
                        className="strong-link"
                        to={`${base}/events/${event.id}`}
                      >
                        {event.name}
                      </Link>
                    </td>
                    <td className="nowrap">
                      {formatDate(event.date)}
                      <small>
                        {formatTime(event.startTime)}–
                        {formatTime(event.endTime)}
                      </small>
                    </td>
                    <td>{event.location}</td>
                    <td>
                      <Coverage org={org} event={event} />
                    </td>
                    <td>
                      <Badge>{event.priority}</Badge>
                    </td>
                    <td>
                      <Badge>{event.status}</Badge>
                    </td>
                    <td>
                      <Link
                        to={`${base}/events/${event.id}/edit`}
                        aria-label={`Edit ${event.name}`}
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
          <EmptyState title="No matching events">
            Try another search or change the filters.
          </EmptyState>
        )}
      </section>
    </>
  );
}

function Calendar({ events, base }) {
  const [month, setMonth] = useState(() => {
    const d = new Date();
    return new Date(d.getFullYear(), d.getMonth(), 1);
  });
  const today = dateKey(new Date());
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(first);
  start.setDate(start.getDate() - first.getDay());
  const weeks = Math.ceil(
    (first.getDay() +
      new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()) /
      7,
  );
  const monthEvents = events.filter((event) =>
    event.date.startsWith(dateKey(month).slice(0, 7)),
  );
  function shift(offset) {
    setMonth(new Date(month.getFullYear(), month.getMonth() + offset, 1));
  }
  return (
    <div className="calendar-wrap">
      <div className="calendar-toolbar">
        <h2 aria-live="polite">
          {month.toLocaleDateString("en-US", {
            month: "long",
            year: "numeric",
          })}
        </h2>
        <div className="actions">
          <button
            type="button"
            onClick={() => shift(-1)}
            aria-label="Previous month"
          >
            ← Previous
          </button>
          <button
            type="button"
            onClick={() => {
              const d = new Date();
              setMonth(new Date(d.getFullYear(), d.getMonth(), 1));
            }}
          >
            Today
          </button>
          <button
            type="button"
            onClick={() => shift(1)}
            aria-label="Next month"
          >
            Next →
          </button>
        </div>
      </div>
      <div className="calendar-scroll">
        <div className="calendar-grid" aria-label="Monthly events calendar">
          {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((day) => (
            <div className="calendar-day-label" key={day}>
              {day}
            </div>
          ))}
          {Array.from({ length: weeks * 7 }, (_, index) => {
            const date = new Date(start);
            date.setDate(date.getDate() + index);
            const key = dateKey(date);
            return (
              <div
                className={`calendar-cell ${date.getMonth() !== month.getMonth() ? "outside-month" : ""} ${key === today ? "today" : ""}`}
                key={key}
              >
                <time dateTime={key} aria-label={formatDate(key)}>
                  {date.getDate()}
                  {key === today && <span className="sr-only"> (Today)</span>}
                </time>
                {events
                  .filter((event) => event.date === key)
                  .map((event) => (
                    <Link
                      className="calendar-event"
                      key={event.id}
                      to={`${base}/events/${event.id}`}
                    >
                      <small>
                        {formatTime(event.startTime)} · {event.status}
                      </small>
                      <strong>{event.name}</strong>
                    </Link>
                  ))}
              </div>
            );
          })}
        </div>
      </div>
      <p className="calendar-note">
        {monthEvents.length} matching{" "}
        {monthEvents.length === 1 ? "event" : "events"} this month. Select an
        event to view details.
      </p>
    </div>
  );
}

export function EventDetail() {
  const org = useOrganization();
  const { eventId } = useParams();
  const event = org.events.find((e) => e.id === eventId);
  const base = `/org/${org.id}`;
  if (!event)
    return (
      <EmptyState
        title="Event not found"
        action={<Link to={`${base}/events`}>Return to events</Link>}
      >
        It may have been removed by a demo reset.
      </EmptyState>
    );
  const assigned = eventAssignments(org, event.id);
  const interested = org.volunteers.filter((v) =>
    event.interestedVolunteerIds.includes(v.id),
  );
  return (
    <>
      <BackLink to={`${base}/events`}>All events</BackLink>
      <PageHeading
        eyebrow="EVENT DETAILS"
        title={event.name}
        actions={
          <Link
            className="button primary"
            to={`${base}/events/${event.id}/edit`}
          >
            Edit event
          </Link>
        }
      >
        {event.description || "No description provided."}
      </PageHeading>
      <div className="detail-grid">
        <section className="panel">
          <div className="section-heading">
            <h2>Event information</h2>
            <Badge>{event.status}</Badge>
          </div>
          <dl className="detail-list">
            <div>
              <dt>Date</dt>
              <dd>{formatDate(event.date, { weekday: "long" })}</dd>
            </div>
            <div>
              <dt>Time</dt>
              <dd>
                {formatTime(event.startTime)}–{formatTime(event.endTime)} (local
                time)
              </dd>
            </div>
            <div>
              <dt>Location</dt>
              <dd>{event.location}</dd>
            </div>
            <div>
              <dt>Priority</dt>
              <dd>
                <Badge>{event.priority}</Badge>
              </dd>
            </div>
          </dl>
        </section>
        <section className="panel">
          <h2>Volunteer coverage</h2>
          <div className="coverage-large">
            <strong>
              {assigned.length}
              <span> / {requiredCount(event)}</span>
            </strong>
            <span>individual positions filled</span>
          </div>
          <p>
            {Math.max(0, requiredCount(event) - assigned.length)} positions
            remain unfilled.
          </p>
          <p className="muted">
            Coverage uses current assignments. Review alternatives and manual
            adjustments in Scheduling. Drafts change coverage only after
            publication.
          </p>
        </section>
      </div>
      <section className="panel">
        <div className="section-heading">
          <h2>Required roles</h2>
          <span className="muted">Each position represents one person</span>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Role</th>
                <th>Eligibility requirements</th>
                <th>Filled / required</th>
                <th>Unfilled</th>
              </tr>
            </thead>
            <tbody>
              {event.roles.map((role) => {
                const count = assigned.filter(
                  (a) => a.roleId === role.id,
                ).length;
                return (
                  <tr key={role.id}>
                    <td>
                      <strong>{role.name}</strong>
                    </td>
                    <td>
                      {role.eligibility || "None specified"}
                      {role.requiredQualifications?.length > 0 && (
                        <small>
                          Required tags:{" "}
                          {role.requiredQualifications.join(", ")}
                        </small>
                      )}
                    </td>
                    <td>
                      {count} / {role.count}
                    </td>
                    <td>{Math.max(0, role.count - count)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
      <div className="detail-grid">
        <section className="panel">
          <h2>Assigned volunteers</h2>
          <p className="muted">Current approved or sample assignments</p>
          {assigned.length ? (
            <ul className="simple-list">
              {assigned.map((a) => (
                <li key={a.id}>
                  <Link to={`${base}/volunteers/${a.volunteerId}`}>
                    {org.volunteers.find((v) => v.id === a.volunteerId)?.name}
                  </Link>
                  <span>
                    {event.roles.find((role) => role.id === a.roleId)?.name}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p>No volunteers are assigned to this event.</p>
          )}
        </section>
        <section className="panel">
          <h2>Interested volunteers</h2>
          <p className="muted">
            Sample interest is separate from an assignment.
          </p>
          {interested.length ? (
            <ul className="simple-list">
              {interested.map((v) => (
                <li key={v.id}>
                  <Link to={`${base}/volunteers/${v.id}`}>{v.name}</Link>
                  <span>Interested (sample)</span>
                </li>
              ))}
            </ul>
          ) : (
            <p>No volunteer interest has been recorded.</p>
          )}
        </section>
      </div>
      <SchedulingWarnings org={org} event={event} />
      <section className="panel">
        <h2>Manual event exclusions</h2>
        <p>
          The same volunteer should not be assigned to both events. Both events
          can still take place.
        </p>
        {event.excludedEventIds.length ? (
          <ul>
            {event.excludedEventIds.map((id) => (
              <li key={id}>
                <Link to={`${base}/events/${id}`}>
                  {org.events.find((e) => e.id === id)?.name}
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No manual exclusions designated.</p>
        )}
        <p className="muted">
          Exclusions are checked alongside overlapping times, availability,
          eligibility, and required-together groups in Scheduling.
        </p>
      </section>
    </>
  );
}

export function EventForm() {
  const org = useOrganization();
  const { eventId } = useParams();
  const { updateOrganization, setMessage } = useStore();
  const navigate = useNavigate();
  const original = org.events.find((event) => event.id === eventId);
  const [form, setForm] = useState(() =>
    original
      ? structuredClone(original)
      : {
          id: uid(),
          name: "",
          description: "",
          date: "",
          startTime: "09:00",
          endTime: "12:00",
          location: "",
          priority: "Medium",
          status: "Draft",
          roles: [{ id: uid(), name: "", count: 1, eligibility: "" }],
          excludedEventIds: [],
          interestedVolunteerIds: [],
        },
  );
  const [error, setError] = useState("");
  const [confirmCancel, setConfirmCancel] = useState(false);
  const base = `/org/${org.id}`;
  if (eventId && !original)
    return (
      <EmptyState
        title="Event not found"
        action={<Link to={`${base}/events`}>Return to events</Link>}
      >
        Choose an existing event to edit.
      </EmptyState>
    );
  const field = (name) => ({
    value: form[name],
    onChange: (e) => setForm({ ...form, [name]: e.target.value }),
  });
  const changeRole = (id, key, value) =>
    setForm({
      ...form,
      roles: form.roles.map((role) =>
        role.id === id ? { ...role, [key]: value } : role,
      ),
    });
  const commit = () => {
    const event = {
      ...form,
      name: form.name.trim(),
      description: form.description.trim(),
      location: form.location.trim(),
      roles: form.roles.map(({ qualificationText, ...role }) => ({
        ...role,
        requiredQualifications:
          qualificationText === undefined
            ? role.requiredQualifications || []
            : parseTags(qualificationText),
        name: role.name.trim(),
        count: Number(role.count),
        eligibility: role.eligibility.trim(),
      })),
    };
    updateOrganization(
      org.id,
      (current) => saveEvent(current, event),
      `${original ? "Updated" : "Created"} event: ${event.name}.`,
    );
    setMessage(
      `${event.name} ${original ? "updated" : "created"}. Event views and dashboard totals are up to date.`,
    );
    navigate(`${base}/events/${event.id}`);
  };
  const submit = (e) => {
    e.preventDefault();
    const message = validateEvent(form, org);
    setError(message);
    if (message) return;
    if (form.status === "Cancelled" && original?.status !== "Cancelled")
      setConfirmCancel(true);
    else commit();
  };
  return (
    <>
      <BackLink
        to={original ? `${base}/events/${original.id}` : `${base}/events`}
      >
        {original ? "Event details" : "All events"}
      </BackLink>
      <PageHeading
        eyebrow="EVENT MANAGEMENT"
        title={original ? "Edit event" : "Create event"}
      >
        Define the event and how many individual volunteers each role needs.
      </PageHeading>
      <form className="form-stack" onSubmit={submit}>
        <FormError error={error} />
        <section className="panel form-panel">
          <h2>Event information</h2>
          <p className="form-note">
            Fields marked * are required. Times use the organization’s local
            time.
          </p>
          <Field label="Event name" required>
            <input required maxLength={150} {...field("name")} />
          </Field>
          <Field label="Description">
            <textarea rows={3} maxLength={2000} {...field("description")} />
          </Field>
          <div className="form-grid three">
            <Field label="Date" required>
              <input required type="date" {...field("date")} />
            </Field>
            <Field label="Start time" required>
              <input required type="time" {...field("startTime")} />
            </Field>
            <Field label="End time" required>
              <input required type="time" {...field("endTime")} />
            </Field>
          </div>
          <Field label="Location" required>
            <input required maxLength={200} {...field("location")} />
          </Field>
          <div className="form-grid">
            <Field label="Priority">
              <select {...field("priority")}>
                {["Low", "Medium", "High"].map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </Field>
            <Field
              label="Event status"
              hint="Open is an event planning status; it does not publish a schedule."
            >
              <select {...field("status")}>
                {["Draft", "Open", "Cancelled"].map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </Field>
          </div>
        </section>
        <section className="panel">
          <div className="section-heading">
            <div>
              <h2>Volunteer role requirements</h2>
              <p className="muted">One position = one individual volunteer.</p>
            </div>
            <span className="badge">
              {form.roles.reduce(
                (sum, role) => sum + (Number(role.count) || 0),
                0,
              )}{" "}
              total positions
            </span>
          </div>
          <div className="role-form-list">
            {form.roles.map((role, index) => {
              const filled = org.assignments.filter(
                (a) => a.eventId === form.id && a.roleId === role.id,
              ).length;
              return (
                <fieldset className="role-row" key={role.id}>
                  <legend>Role {index + 1}</legend>
                  <div className="role-fields">
                    <Field label="Role name" required>
                      <input
                        required
                        maxLength={80}
                        value={role.name}
                        onChange={(e) =>
                          changeRole(role.id, "name", e.target.value)
                        }
                      />
                    </Field>
                    <Field label="Positions required" required>
                      <input
                        required
                        type="number"
                        min={Math.max(1, filled)}
                        max={10000}
                        step={1}
                        value={role.count}
                        onChange={(e) =>
                          changeRole(role.id, "count", e.target.value)
                        }
                      />
                    </Field>
                    <Field
                      label="Eligibility requirements"
                      hint="Optional description; explicit qualification tags below confirm the requirement."
                    >
                      <input
                        maxLength={300}
                        value={role.eligibility}
                        onChange={(e) =>
                          changeRole(role.id, "eligibility", e.target.value)
                        }
                      />
                    </Field>
                    <Field
                      label="Required qualification tags"
                      hint="Comma-separated tags matched to confirmed volunteer qualifications. Descriptions without tags remain unconfirmed."
                    >
                      <input
                        maxLength={500}
                        value={
                          role.qualificationText ??
                          (role.requiredQualifications || []).join(", ")
                        }
                        onChange={(e) =>
                          changeRole(
                            role.id,
                            "qualificationText",
                            e.target.value,
                          )
                        }
                      />
                    </Field>
                    <button
                      type="button"
                      disabled={filled > 0}
                      title={
                        filled > 0
                          ? "Remove current assignments in Scheduling before removing this role."
                          : undefined
                      }
                      onClick={() =>
                        setForm({
                          ...form,
                          roles: form.roles.filter(
                            (item) => item.id !== role.id,
                          ),
                        })
                      }
                      aria-label={`Remove role ${index + 1}`}
                    >
                      Remove
                    </button>
                  </div>
                  {filled > 0 && (
                    <small className="muted">
                      {filled} current{" "}
                      {filled === 1 ? "assignment" : "assignments"}: keep this
                      role and at least {filled}{" "}
                      {filled === 1 ? "position" : "positions"}.
                    </small>
                  )}
                </fieldset>
              );
            })}
          </div>
          <button
            type="button"
            onClick={() =>
              setForm({
                ...form,
                roles: [
                  ...form.roles,
                  { id: uid(), name: "", count: 1, eligibility: "" },
                ],
              })
            }
          >
            + Add role
          </button>
        </section>
        <section className="panel">
          <h2>Manually designated exclusions</h2>
          <p>
            Choose any events that should not share an individual volunteer with
            this event. These relationships are saved in both directions.
          </p>
          <p className="muted">
            The scheduling preview checks these requirements. Both events can
            take place with different volunteers.
          </p>
          {org.events.filter((event) => event.id !== form.id).length ? (
            <fieldset className="checkbox-list">
              <legend className="sr-only">Mutually exclusive events</legend>
              {org.events
                .filter((event) => event.id !== form.id)
                .map((event) => (
                  <label key={event.id}>
                    <input
                      type="checkbox"
                      checked={form.excludedEventIds.includes(event.id)}
                      onChange={(e) =>
                        setForm({
                          ...form,
                          excludedEventIds: e.target.checked
                            ? [...form.excludedEventIds, event.id]
                            : form.excludedEventIds.filter(
                                (id) => id !== event.id,
                              ),
                        })
                      }
                    />
                    <span>
                      {event.name}
                      <small>{formatDate(event.date)}</small>
                    </span>
                  </label>
                ))}
            </fieldset>
          ) : (
            <p className="muted">
              Create another event to designate an exclusion.
            </p>
          )}
        </section>
        <div className="form-actions">
          <Link
            className="button"
            to={original ? `${base}/events/${original.id}` : `${base}/events`}
          >
            Cancel
          </Link>
          <button className="primary" type="submit">
            {original ? "Save event" : "Create event"}
          </button>
        </div>
      </form>
      {confirmCancel && (
        <ConfirmDialog
          title="Mark this event as cancelled?"
          confirmLabel="Save cancelled event"
          onCancel={() => setConfirmCancel(false)}
          onConfirm={commit}
        >
          <p>
            The event will remain in your list, but it will be excluded from
            upcoming events and unfilled-position totals. No messages will be
            sent.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
