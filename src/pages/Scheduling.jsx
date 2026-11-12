import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Badge,
  ConfirmDialog,
  EmptyState,
  FormError,
  PageHeading,
} from "../components/UI.jsx";
import { useOrganization, useStore } from "../state/Store.jsx";
import { formatDate, formatTime, requiredCount } from "../state/model.js";
import {
  adjustSchedule,
  assignmentIssues,
  candidateReport,
  combinedAssignments,
  eligibleEvents,
  eventConflict,
  generateSchedule,
  groupFor,
  previewSummary,
  publishSchedule,
  scheduleIsStale,
  scheduleStatus,
} from "../state/scheduling.js";

function EventTime({ event }) {
  return (
    <>
      {formatDate(event.date)}
      <small>
        {formatTime(event.startTime)}–{formatTime(event.endTime)} · local time
      </small>
    </>
  );
}

function CandidateReview({ org, schedule, change, onChoose, onClose }) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
    ref.current?.scrollIntoView({ block: "start" });
  }, [change]);
  const event = org.events.find((e) => e.id === change.eventId);
  const role = event.roles.find((r) => r.id === change.roleId);
  const existing = schedule.assignments.find(
    (a) => a.id === change.assignmentId,
  );
  const assignments = combinedAssignments(org, schedule).filter(
    (a) => a.id !== change.assignmentId,
  );
  const candidates = org.volunteers
    .map((volunteer) => ({
      volunteer,
      ...candidateReport(org, assignments, event, role, volunteer),
    }))
    .sort(
      (a, b) =>
        Number(b.valid) - Number(a.valid) ||
        a.volunteer.name.localeCompare(b.volunteer.name),
    );
  return (
    <section
      className="panel candidate-panel"
      tabIndex={-1}
      ref={ref}
      aria-labelledby="candidate-title"
    >
      <div className="section-heading">
        <div>
          <p className="eyebrow">MANUAL ASSIGNMENT REVIEW</p>
          <h2 id="candidate-title">
            {existing ? "Replace" : "Assign"} {role.name} · {event.name}
          </h2>
        </div>
        <button type="button" onClick={onClose}>
          Close candidate review
        </button>
      </div>
      {existing && (
        <p>
          Current volunteer:{" "}
          <strong>
            {org.volunteers.find((v) => v.id === existing.volunteerId)?.name}
          </strong>
        </p>
      )}
      <p>
        Only candidates who meet availability, status, role eligibility,
        capacity, and event-conflict checks can be selected. A required-together
        separation needs a separate confirmation.
      </p>
      {!candidates.some((candidate) => candidate.valid) && (
        <div className="notice">
          No valid candidate is available for this position. Review the reasons
          below, then update the relevant profile or role, or leave the position
          unfilled.
        </div>
      )}
      <div className="table-scroll">
        <table className="candidate-table">
          <thead>
            <tr>
              <th>Volunteer</th>
              <th>Availability</th>
              <th>Role eligibility</th>
              <th>Scheduling group</th>
              <th>Conflicts / next action</th>
              <th>Selection</th>
            </tr>
          </thead>
          <tbody>
            {candidates.map((candidate) => (
              <tr key={candidate.volunteer.id}>
                <td>
                  <Link
                    to={`/org/${org.id}/volunteers/${candidate.volunteer.id}`}
                  >
                    {candidate.volunteer.name}
                  </Link>
                </td>
                <td>
                  {candidate.availability.status}
                  <small>{candidate.availability.reason}</small>
                </td>
                <td>
                  {candidate.eligibility.status}
                  <small>{candidate.eligibility.reason}</small>
                </td>
                <td>
                  {candidate.group?.name || "No group"}
                  {candidate.group && (
                    <small>A separation requires confirmation.</small>
                  )}
                </td>
                <td>
                  {candidate.issues.length ? (
                    <ul className="compact-list">
                      {candidate.issues.map((issue) => (
                        <li key={issue}>{issue}</li>
                      ))}
                    </ul>
                  ) : (
                    "Valid candidate. All required checks passed."
                  )}
                </td>
                <td>
                  <button
                    type="button"
                    disabled={
                      !candidate.valid ||
                      candidate.volunteer.id === existing?.volunteerId
                    }
                    onClick={() =>
                      onChoose({
                        ...change,
                        volunteerId: candidate.volunteer.id,
                      })
                    }
                    aria-label={`Assign ${candidate.volunteer.name}`}
                  >
                    {candidate.volunteer.id === existing?.volunteerId
                      ? "Currently assigned"
                      : "Select volunteer"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function PreviewEvent({
  org,
  schedule,
  event,
  open,
  editable,
  onReview,
  onRemove,
}) {
  const base = `/org/${org.id}`;
  const assigned = schedule.assignments.filter((a) => a.eventId === event.id);
  const warnings = assignmentIssues(
    org,
    combinedAssignments(org, schedule),
    [event.id],
    schedule.overrides,
  );
  const overrides = schedule.overrides.filter(
    (item) => item.eventId === event.id,
  );
  return (
    <details
      className="panel schedule-event"
      open={open}
      id={`schedule-event-${event.id}`}
    >
      <summary>
        <span>
          <strong>{event.name}</strong>
          <small>
            {formatDate(event.date)} · {formatTime(event.startTime)}–
            {formatTime(event.endTime)} · {event.priority} priority
          </small>
        </span>
        <span>
          {assigned.length} / {requiredCount(event)} filled ·{" "}
          {requiredCount(event) - assigned.length} unfilled
        </span>
      </summary>
      <div className="event-review-body">
        <p>
          <Link to={`${base}/events/${event.id}`}>View event details</Link>
        </p>
        {warnings.length > 0 && (
          <div className="notice error">
            <ul>
              {warnings.map((warning, i) => (
                <li key={i}>{warning.message}</li>
              ))}
            </ul>
          </div>
        )}
        {overrides.map((override) => (
          <div className="notice" key={override.key}>
            <strong>
              Confirmed group override:{" "}
              {org.schedulingGroups.find((g) => g.id === override.groupId)
                ?.name ||
                override.groupName ||
                "Removed group"}
            </strong>
            <p>
              Assigned here:{" "}
              {override.presentVolunteerIds
                .map((id) => org.volunteers.find((v) => v.id === id)?.name)
                .join(", ")}
              . Not assigned here:{" "}
              {override.missingVolunteerIds
                .map((id) => org.volunteers.find((v) => v.id === id)?.name)
                .join(", ")}
              .
            </p>
          </div>
        ))}
        {event.roles.map((role) => {
          const roleAssignments = assigned.filter((a) => a.roleId === role.id);
          const unfilled = Number(role.count) - roleAssignments.length;
          return (
            <section className="role-review" key={role.id}>
              <div className="section-heading">
                <h3>{role.name}</h3>
                <span>
                  {roleAssignments.length} / {role.count} filled · {unfilled}{" "}
                  unfilled
                </span>
              </div>
              <p className="muted">
                {role.requiredQualifications?.length
                  ? `Required qualifications: ${role.requiredQualifications.join(", ")}`
                  : role.eligibility
                    ? `Eligibility not confirmed: ${role.eligibility}`
                    : "No qualification requirements specified."}
              </p>
              {roleAssignments.length > 0 && (
                <ul className="assignment-list">
                  {roleAssignments.map((assignment) => {
                    const volunteer = org.volunteers.find(
                      (v) => v.id === assignment.volunteerId,
                    );
                    if (!volunteer)
                      return (
                        <li key={assignment.id}>
                          Volunteer missing. Regenerate this preview.
                        </li>
                      );
                    const group = groupFor(org, volunteer.id);
                    const report = candidateReport(
                      org,
                      combinedAssignments(org, schedule).filter(
                        (a) => a.id !== assignment.id,
                      ),
                      event,
                      role,
                      volunteer,
                    );
                    return (
                      <li key={assignment.id}>
                        <div>
                          <Link
                            className="strong-link"
                            to={`${base}/volunteers/${volunteer.id}`}
                          >
                            {volunteer.name}
                          </Link>
                          {group && (
                            <small>
                              <Link to={`${base}/groups`}>{group.name}</Link>
                              {group.memberVolunteerIds.every((id) =>
                                assigned.some((a) => a.volunteerId === id),
                              )
                                ? " · Assigned together"
                                : " · Group override"}
                            </small>
                          )}
                          <small>
                            {report.availability.status === "Available"
                              ? "Available for this entire event."
                              : report.availability.reason}{" "}
                            {report.eligibility.status === "Qualified"
                              ? "Qualified for this role."
                              : report.eligibility.reason}
                            {event.priority === "High"
                              ? " High-priority event."
                              : ""}
                          </small>
                        </div>
                        {editable && (
                          <div className="actions">
                            <button
                              type="button"
                              onClick={() =>
                                onReview({
                                  assignmentId: assignment.id,
                                  eventId: event.id,
                                  roleId: role.id,
                                })
                              }
                              aria-label={`Replace ${volunteer.name} at ${event.name}`}
                            >
                              Replace
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                onRemove({
                                  assignmentId: assignment.id,
                                  eventId: event.id,
                                  roleId: role.id,
                                  volunteerId: null,
                                })
                              }
                              aria-label={`Remove ${volunteer.name} from ${event.name}`}
                            >
                              Remove
                            </button>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              {unfilled > 0 && (
                <div className="unfilled-position">
                  <div>
                    <strong>
                      {unfilled} unfilled{" "}
                      {unfilled === 1 ? "position" : "positions"}
                    </strong>
                    <p>
                      No complete valid placement was made for these positions.
                      Review candidates to see availability, eligibility, event
                      conflicts, and group requirements.
                    </p>
                  </div>
                  {editable && (
                    <button
                      type="button"
                      onClick={() =>
                        onReview({ eventId: event.id, roleId: role.id })
                      }
                      aria-label={`Assign ${role.name} at ${event.name}`}
                    >
                      Review candidates & assign
                    </button>
                  )}
                </div>
              )}
            </section>
          );
        })}
      </div>
    </details>
  );
}

export default function Scheduling() {
  const org = useOrganization();
  const { updateOrganization, setMessage } = useStore();
  const [params] = useSearchParams();
  const upcoming = eligibleEvents(org);
  const schedule =
    org.schedule?.status === "published"
      ? {
          ...org.schedule,
          overrides: (org.publishedOverrides || []).filter((override) =>
            org.schedule.eventIds.includes(override.eventId),
          ),
        }
      : org.schedule;
  const [selected, setSelected] = useState(
    () => schedule?.eventIds || upcoming.map((e) => e.id),
  );
  const [view, setView] = useState("events");
  const [candidateChange, setCandidateChange] = useState(null);
  const [pending, setPending] = useState(null);
  const [error, setError] = useState("");
  const base = `/org/${org.id}`;
  const stale = scheduleIsStale(org, schedule);
  const editable = Boolean(schedule && schedule.status === "draft" && !stale);
  const summary = schedule ? previewSummary(org, schedule) : null;
  const warningCount = schedule
    ? summary.issues.length +
      schedule.overrides.length +
      schedule.eventIds.reduce((sum, id) => {
        const event = org.events.find((e) => e.id === id);
        return (
          sum +
          (event?.roles.filter(
            (role) =>
              schedule.assignments.filter(
                (a) => a.eventId === id && a.roleId === role.id,
              ).length < role.count,
          ).length || 0)
        );
      }, 0)
    : 0;
  const generate = () => {
    try {
      const draft = generateSchedule(org, selected);
      updateOrganization(
        org.id,
        (current) => ({ ...current, schedule: draft }),
        `Generated simulated scheduling preview for ${draft.eventIds.length} events.`,
      );
      setMessage(
        "Simulated preview generated. Current assignments stay unchanged until you publish.",
      );
      setError("");
      setPending(null);
      setCandidateChange(null);
    } catch (err) {
      setError(err.message);
      setPending(null);
    }
  };
  const commitAdjustment = (change, acknowledgeGroups = false) => {
    try {
      const result = adjustSchedule(org, schedule, change, acknowledgeGroups);
      if (result.requiredOverrides.length && !acknowledgeGroups) {
        setPending({
          kind: "groups",
          change,
          overrides: result.requiredOverrides,
        });
        return;
      }
      updateOrganization(
        org.id,
        (current) => ({ ...current, schedule: result.schedule }),
        "Adjusted an assignment in the scheduling draft.",
      );
      setError("");
      setPending(null);
      setCandidateChange(null);
      setMessage(
        "Draft updated. Counts and warnings reflect your change. Current assignments are unchanged until publication.",
      );
    } catch (err) {
      setError(err.message);
      setPending(null);
    }
  };
  const requestRemove = (change) => {
    try {
      const result = adjustSchedule(org, schedule, change);
      setPending(
        result.requiredOverrides.length
          ? { kind: "groups", change, overrides: result.requiredOverrides }
          : { kind: "remove", change },
      );
    } catch (err) {
      setError(err.message);
    }
  };
  const requestPublish = () => {
    try {
      publishSchedule(org, schedule);
      setError("");
      setPending({ kind: "publish" });
    } catch (err) {
      setError(err.message);
    }
  };
  const publish = () => {
    try {
      const next = publishSchedule(org, schedule);
      updateOrganization(
        org.id,
        () => next,
        `Approved and published simulated schedule: ${summary.filled} filled positions; ${summary.unfilled} unfilled.`,
      );
      setMessage(
        `Schedule published locally. ${summary.filled} assignments approved; ${summary.unfilled} positions remain unfilled. No notifications were sent.`,
      );
      setPending(null);
      setCandidateChange(null);
    } catch (err) {
      setError(err.message);
      setPending(null);
    }
  };
  return (
    <>
      <PageHeading eyebrow="COORDINATOR SCHEDULING WORKFLOW" title="Scheduling">
        Plan coverage, review people and remaining problems, then approve
        assignments. This is a deterministic simulation, not a production
        optimization engine.
      </PageHeading>
      <ol className="schedule-stages" aria-label="Scheduling stages">
        {["Configure", "Generate and Review", "Approve and Publish"].map(
          (label, index) => (
            <li
              key={label}
              aria-current={
                (!schedule
                  ? 0
                  : schedule.status === "published" && !stale
                    ? 2
                    : 1) === index
                  ? "step"
                  : undefined
              }
            >
              <span>{index + 1}</span>
              {label}
            </li>
          ),
        )}
      </ol>
      <FormError error={error} />
      <section className="panel">
        <div className="section-heading">
          <div>
            <h2>1. Configure upcoming events</h2>
            <p className="muted">
              {upcoming.length} upcoming Open events · Draft and Cancelled
              events are excluded
            </p>
          </div>
          <Badge>{scheduleStatus(org)}</Badge>
        </div>
        <p>
          Select events to include. Current assignments outside this selection
          are preserved and checked for conflicting commitments.
        </p>
        {upcoming.length ? (
          <>
            <div className="table-scroll">
              <table className="configuration-table">
                <thead>
                  <tr>
                    <th>Include</th>
                    <th>Event</th>
                    <th>Date & time</th>
                    <th>Priority</th>
                    <th>Required / assigned</th>
                    <th>Requirements to review</th>
                  </tr>
                </thead>
                <tbody>
                  {upcoming.map((event) => {
                    const conflicts = upcoming.filter((other) =>
                      eventConflict(event, other),
                    );
                    return (
                      <tr key={event.id}>
                        <td>
                          <input
                            type="checkbox"
                            aria-label={`Include ${event.name}`}
                            checked={selected.includes(event.id)}
                            onChange={(e) =>
                              setSelected(
                                e.target.checked
                                  ? [...selected, event.id]
                                  : selected.filter((id) => id !== event.id),
                              )
                            }
                          />
                        </td>
                        <td>
                          <Link to={`${base}/events/${event.id}`}>
                            {event.name}
                          </Link>
                        </td>
                        <td>
                          <EventTime event={event} />
                        </td>
                        <td>
                          <Badge>{event.priority}</Badge>
                        </td>
                        <td>
                          {requiredCount(event)} required /{" "}
                          {
                            org.assignments.filter(
                              (a) => a.eventId === event.id,
                            ).length
                          }{" "}
                          currently assigned
                        </td>
                        <td>
                          {conflicts.map((other) => (
                            <small key={other.id}>
                              {eventConflict(event, other)}
                            </small>
                          ))}
                          {event.roles
                            .filter(
                              (role) =>
                                role.eligibility &&
                                !role.requiredQualifications?.length,
                            )
                            .map((role) => (
                              <small key={role.id}>
                                {role.name}: eligibility not confirmed. Add
                                explicit qualification tags.
                              </small>
                            ))}
                          {!conflicts.length &&
                            !event.roles.some(
                              (role) =>
                                role.eligibility &&
                                !role.requiredQualifications?.length,
                            ) &&
                            "Check volunteer availability and role requirements."}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <details className="considerations">
              <summary>What the simulation considers</summary>
              <ul>
                <li>
                  Availability: the full event must fit within confirmed times.
                </li>
                <li>Eligibility: explicit qualification tags must match.</li>
                <li>
                  Time conflicts: overlapping events cannot share a person;
                  touching endpoints are allowed.
                </li>
                <li>
                  Mutual exclusions: designated events must use different
                  people.
                </li>
                <li>
                  Required-together groups: all members fit at one event, or
                  none are placed.
                </li>
                <li>
                  Event priority: high-priority events are considered first.
                </li>
                <li>
                  Position coverage: role capacities and individual people are
                  counted.
                </li>
                <li>
                  Fairness: fewer existing commitments are preferred when
                  feasible; valid existing placements are preferred for
                  stability.
                </li>
              </ul>
            </details>
            <div className="actions">
              <button
                className="primary"
                type="button"
                disabled={
                  !selected.some((id) => upcoming.some((e) => e.id === id))
                }
                onClick={() =>
                  schedule ? setPending({ kind: "generate" }) : generate()
                }
              >
                Generate Schedule
              </button>
              <span className="muted">
                {
                  selected.filter((id) =>
                    upcoming.some((event) => event.id === id),
                  ).length
                }{" "}
                events selected
              </span>
            </div>
          </>
        ) : (
          <EmptyState
            title="No upcoming Open events"
            action={
              <Link className="button primary" to={`${base}/events/new`}>
                Create event
              </Link>
            }
          >
            Create an event or change an existing event’s planning status to
            Open.
          </EmptyState>
        )}
      </section>
      {org.publishedSchedule && schedule?.status === "draft" && (
        <div className="notice">
          <strong>A published schedule remains active.</strong>
          <p>
            Published{" "}
            {new Date(org.publishedSchedule.publishedAt).toLocaleString()}.
            Generating or editing this draft does not overwrite current
            assignments.
          </p>
        </div>
      )}
      {stale && (
        <div className="notice error">
          <strong>Needs review / regeneration.</strong>
          <p>
            Event details, volunteer requirements, group membership, or
            assignments changed after this preview was made. Generate a new
            draft before editing or publishing. Current assignments remain
            visible on events and profiles.
          </p>
        </div>
      )}
      {!schedule ? (
        <EmptyState title="No schedule generated">
          Choose upcoming Open events, then generate a simulated preview.
        </EmptyState>
      ) : (
        <>
          <section className="panel">
            <p className="eyebrow">2. GENERATE AND REVIEW</p>
            <div className="section-heading">
              <h2>Simulated Scheduling Preview</h2>
              <Badge>{scheduleStatus(org)}</Badge>
            </div>
            <p>
              Review every event and unfilled position. This result uses a
              simple, repeatable simulation; it does not claim an optimal
              schedule.
            </p>
            <div className="schedule-metrics">
              {[
                ["Required positions", summary.required],
                ["Filled positions", summary.filled],
                ["Unfilled positions", summary.unfilled],
                ["Fully staffed events", summary.fullyStaffed],
                ["Events requiring attention", summary.attention],
                ["Scheduling warnings", warningCount],
              ].map(([label, value]) => (
                <div key={label}>
                  <strong>{value}</strong>
                  <span>{label}</span>
                </div>
              ))}
            </div>
            {summary.issues.length > 0 && (
              <div className="notice error" role="alert">
                <strong>Blocking conflicts · Resolve before publication</strong>
                <ul>
                  {summary.issues.map((issue, i) => (
                    <li key={i}>{issue.message}</li>
                  ))}
                </ul>
              </div>
            )}
            {warningCount > 0 && (
              <div className="notice">
                {summary.unfilled} positions remain unfilled;{" "}
                {schedule.overrides.length} explicit group overrides. Expand
                events and review candidates for specific reasons.
              </div>
            )}
            <div className="segmented" aria-label="Scheduling preview view">
              <button
                type="button"
                aria-pressed={view === "events"}
                onClick={() => setView("events")}
              >
                By event
              </button>
              <button
                type="button"
                aria-pressed={view === "volunteers"}
                onClick={() => setView("volunteers")}
              >
                By volunteer
              </button>
            </div>
          </section>
          {candidateChange && editable && (
            <CandidateReview
              org={org}
              schedule={schedule}
              change={candidateChange}
              onChoose={(change) => commitAdjustment(change)}
              onClose={() => setCandidateChange(null)}
            />
          )}
          {view === "events" ? (
            schedule.eventIds.map((id, index) => {
              const event = org.events.find((e) => e.id === id);
              return (
                event && (
                  <PreviewEvent
                    key={id}
                    org={org}
                    schedule={schedule}
                    event={event}
                    open={params.get("event") === id || index === 0}
                    editable={editable}
                    onReview={setCandidateChange}
                    onRemove={requestRemove}
                  />
                )
              );
            })
          ) : (
            <section className="panel">
              <h2>Volunteer workload in this preview</h2>
              <p className="muted">
                Total commitments include current assignments outside the
                selected events and this preview. Preview assignments are not
                yet approved.
              </p>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Volunteer</th>
                      <th>Preview events / roles</th>
                      <th>Preview / total assignments</th>
                      <th>Scheduling group</th>
                      <th>Availability / conflicts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {org.volunteers.map((volunteer) => {
                      const assignments = schedule.assignments.filter(
                        (a) => a.volunteerId === volunteer.id,
                      );
                      const issues = summary.issues.filter(
                        (issue) => issue.volunteerId === volunteer.id,
                      );
                      return (
                        <tr key={volunteer.id}>
                          <td>
                            <Link to={`${base}/volunteers/${volunteer.id}`}>
                              {volunteer.name}
                            </Link>
                          </td>
                          <td>
                            {assignments.length
                              ? assignments.map((a) => {
                                  const event = org.events.find(
                                    (e) => e.id === a.eventId,
                                  );
                                  return (
                                    <small key={a.id}>
                                      {event?.name} ·{" "}
                                      {
                                        event?.roles.find(
                                          (r) => r.id === a.roleId,
                                        )?.name
                                      }
                                    </small>
                                  );
                                })
                              : "No preview assignment. Review event candidates for specific reasons."}
                          </td>
                          <td>
                            {assignments.length} /{" "}
                            {
                              combinedAssignments(org, schedule).filter(
                                (a) => a.volunteerId === volunteer.id,
                              ).length
                            }
                          </td>
                          <td>
                            {groupFor(org, volunteer.id)?.name || "No group"}
                          </td>
                          <td>
                            {issues.length
                              ? issues.map((issue, i) => (
                                  <small key={i}>{issue.message}</small>
                                ))
                              : assignments.length
                                ? "Availability and eligibility checked."
                                : "Not assigned in this preview."}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          <section className="panel publication-panel">
            <p className="eyebrow">3. APPROVE AND PUBLISH</p>
            <h2>
              {schedule.status === "published"
                ? "Published schedule"
                : "Ready to approve?"}
            </h2>
            {schedule.status === "published" ? (
              <>
                <p>
                  Published locally on{" "}
                  {new Date(schedule.publishedAt).toLocaleString()}. Shared
                  event coverage and volunteer assignment counts now reflect
                  these assignments.
                </p>
                <p>
                  To change this schedule, generate a new draft. Review any
                  warnings before relying on assignments after source data
                  changes.
                </p>
                <Link className="button" to={`${base}/dashboard`}>
                  View dashboard
                </Link>
              </>
            ) : (
              <>
                <p>
                  Publishing replaces current assignments for these{" "}
                  {schedule.eventIds.length} events. Other events keep their
                  current assignments. {summary.unfilled} unfilled positions
                  will remain disclosed.
                </p>
                <p>
                  No email, SMS, or volunteer portal updates are sent by this
                  local prototype.
                </p>
                <button
                  className="primary"
                  type="button"
                  disabled={stale || summary.issues.length > 0}
                  onClick={requestPublish}
                >
                  Approve and Publish Schedule
                </button>
              </>
            )}
          </section>
        </>
      )}
      {pending?.kind === "generate" && (
        <ConfirmDialog
          title="Generate a new scheduling preview?"
          confirmLabel="Generate preview"
          onCancel={() => setPending(null)}
          onConfirm={generate}
        >
          <p>
            This replaces the current preview and its manual adjustments.
            Current approved assignments stay unchanged until you publish the
            new preview.
          </p>
        </ConfirmDialog>
      )}
      {pending?.kind === "groups" && (
        <ConfirmDialog
          title="Separate required-together group members?"
          confirmLabel="Confirm group override"
          onCancel={() => setPending(null)}
          onConfirm={() => commitAdjustment(pending.change, true)}
        >
          <p>
            These volunteers are marked as required to stay together. Are you
            sure you want to separate their assignments?
          </p>
          <ul>
            {pending.overrides.map((record) => (
              <li key={record.key}>
                {
                  org.schedulingGroups.find((g) => g.id === record.groupId)
                    ?.name
                }{" "}
                · {org.events.find((e) => e.id === record.eventId)?.name}
              </li>
            ))}
          </ul>
          <p>
            This records an explicit group override. Availability, event
            conflicts, status, eligibility, and capacity checks still apply.
          </p>
        </ConfirmDialog>
      )}
      {pending?.kind === "remove" && (
        <ConfirmDialog
          title="Remove this draft assignment?"
          confirmLabel="Remove assignment"
          onCancel={() => setPending(null)}
          onConfirm={() => commitAdjustment(pending.change)}
        >
          <p>
            The position will become unfilled in this preview. Current
            assignments stay unchanged until publication.
          </p>
        </ConfirmDialog>
      )}
      {pending?.kind === "publish" && (
        <ConfirmDialog
          title="Approve and publish this schedule?"
          confirmLabel="Confirm publication"
          onCancel={() => setPending(null)}
          onConfirm={publish}
        >
          <p>
            {summary.filled} filled positions across {schedule.eventIds.length}{" "}
            events will become current assignments.
          </p>
          <p>
            <strong>{summary.unfilled} positions remain unfilled.</strong>{" "}
            {schedule.overrides.length} required-together overrides have been
            explicitly acknowledged.
          </p>
          <p>
            This publishes only within this browser. No notifications are sent.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
