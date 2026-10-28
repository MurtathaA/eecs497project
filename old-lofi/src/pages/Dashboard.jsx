import { Link } from "react-router-dom";
import { useOrganization } from "../state/Store.jsx";
import { Badge, EmptyState, PageHeading } from "../components/UI.jsx";
import {
  assignmentIssues,
  previewSummary,
  scheduleStatus,
} from "../state/scheduling.js";
import {
  eventAssignments,
  formatDate,
  formatTime,
  requiredCount,
  statistics,
  upcomingEvents,
} from "../state/model.js";

export default function Dashboard() {
  const org = useOrganization();
  const base = `/org/${org.id}`;
  const stats = statistics(org);
  const upcoming = upcomingEvents(org);
  const schedulingAttention = org.schedule
    ? previewSummary(org, org.schedule).attention
    : upcoming.filter(
        (event) =>
          eventAssignments(org, event.id).length < requiredCount(event) ||
          assignmentIssues(
            org,
            org.assignments,
            [event.id],
            org.publishedSchedule?.overrides || [],
            { requireOpen: false },
          ).length,
      ).length;
  return (
    <>
      <PageHeading
        eyebrow="COORDINATOR OVERVIEW"
        title="Dashboard"
        actions={
          <>
            <Link className="button" to={`${base}/accounts/new`}>
              + Add volunteers
            </Link>
            <Link className="button primary" to={`${base}/events/new`}>
              + Create event
            </Link>
          </>
        }
      >
        A clear view of what’s happening at {org.name}.
      </PageHeading>
      <div className="stats-grid">
        <Link to={`${base}/volunteers`} className="stat-card">
          <span>Volunteer profiles</span>
          <strong>{stats.volunteers}</strong>
          <small>
            {stats.accounts} {stats.accounts === 1 ? "account" : "accounts"} ·
            Each profile is one person
          </small>
        </Link>
        <Link to={`${base}/events`} className="stat-card">
          <span>Upcoming events</span>
          <strong>{stats.events}</strong>
          <small>From today · Includes drafts</small>
        </Link>
        <Link to={`${base}/events`} className="stat-card">
          <span>Unfilled positions</span>
          <strong>{stats.openPositions}</strong>
          <small>Across upcoming events</small>
        </Link>
      </div>
      {stats.openPositions > 0 && (
        <div className="notice">
          <strong>
            {stats.openPositions} volunteer positions still need coverage.
          </strong>
          <span>
            {" "}
            Review role requirements in Events and plan coverage in Scheduling.
          </span>
        </div>
      )}
      <section className="panel">
        <div className="section-heading">
          <div>
            <p className="eyebrow">SCHEDULING AT A GLANCE</p>
            <h2>{scheduleStatus(org)}</h2>
          </div>
          <Link className="button primary" to={`${base}/scheduling`}>
            Open Scheduling
          </Link>
        </div>
        <p>
          {schedulingAttention}{" "}
          {org.schedule ? "preview events" : "upcoming events"} require
          attention.{" "}
          {org.schedule?.status === "draft"
            ? "Draft assignments do not affect the coverage totals above until published."
            : "Coverage totals above use current assignments."}
        </p>
      </section>
      <div className="dashboard-grid">
        <section className="panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">WHAT’S NEXT</p>
              <h2>Upcoming events</h2>
            </div>
            <Link to={`${base}/events`}>View all events →</Link>
          </div>
          {upcoming.length ? (
            <div className="event-preview-list">
              {upcoming.slice(0, 4).map((event) => (
                <Link
                  className="event-preview"
                  to={`${base}/events/${event.id}`}
                  key={event.id}
                >
                  <span className="date-tile">
                    <small>
                      {formatDate(event.date, {
                        month: "short",
                        day: undefined,
                        year: undefined,
                      })}
                    </small>
                    <strong>{Number(event.date.slice(-2))}</strong>
                  </span>
                  <span className="preview-content">
                    <strong>{event.name}</strong>
                    <span>
                      {formatTime(event.startTime)}–{formatTime(event.endTime)}{" "}
                      · {event.location}
                    </span>
                    <span>
                      {eventAssignments(org, event.id).length} /{" "}
                      {requiredCount(event)} positions filled
                    </span>
                  </span>
                  <Badge>{event.status}</Badge>
                </Link>
              ))}
            </div>
          ) : (
            <EmptyState title="No upcoming events">
              Create your first event to start planning.
              <br />
              <Link className="button" to={`${base}/events/new`}>
                Create event
              </Link>
            </EmptyState>
          )}
        </section>
        <section className="panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR WORKSPACE</p>
              <h2>Quick actions</h2>
            </div>
          </div>
          <div className="quick-actions">
            <Link to={`${base}/events/new`}>
              <strong>
                Create an event <span aria-hidden="true">↗</span>
              </strong>
              <span>Set a date, location, and required roles.</span>
            </Link>
            <Link to={`${base}/accounts/new`}>
              <strong>
                Add volunteers <span aria-hidden="true">↗</span>
              </strong>
              <span>Create an account with one or more profiles.</span>
            </Link>
            <Link to={`${base}/import`}>
              <strong>
                Import volunteers <span className="badge">Coming Soon</span>
              </strong>
              <span>Bring a spreadsheet into your directory.</span>
            </Link>
            <Link to={`${base}/scheduling`}>
              <strong>
                Generate schedule <span aria-hidden="true">↗</span>
              </strong>
              <span>
                Configure, review, adjust, and publish a simulated schedule.
              </span>
            </Link>
          </div>
        </section>
      </div>
      <section className="panel activity-panel">
        <div className="section-heading">
          <div>
            <p className="eyebrow">RECENT CHANGES</p>
            <h2>Coordinator activity</h2>
          </div>
          <span className="muted">Event, profile, and scheduling changes</span>
        </div>
        {org.activity.length ? (
          <ul className="activity-list">
            {org.activity.slice(0, 5).map((item) => (
              <li key={item.id}>
                <span>{item.text}</span>
                <time dateTime={item.at}>
                  {new Date(item.at).toLocaleString("en-US", {
                    month: "short",
                    day: "numeric",
                    hour: "numeric",
                    minute: "2-digit",
                  })}
                </time>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">
            No activity yet. Events and volunteer changes will appear here.
          </p>
        )}
      </section>
    </>
  );
}
