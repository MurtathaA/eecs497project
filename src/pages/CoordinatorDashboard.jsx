import { Link } from "react-router-dom";
import { useResource } from "../api/resources.jsx";
import { Badge, EmptyState } from "../components/UI.jsx";

// A live counterpart to the Stage 2 dashboard. Figures are supplied by the
// server; we intentionally do not invent unfilled/coverage metrics when those
// would require assignment-level calculations.
export default function CoordinatorDashboard({ organizationId }) {
  const base = `/organizations/${encodeURIComponent(organizationId)}`;
  const scheduling = useResource(`/api${base}/scheduling`);
  const events = useResource(`/api${base}/events?period=upcoming&limit=10&offset=0`);
  const volunteers = useResource(`/api${base}/volunteers?limit=1&offset=0`);
  const eventRows = events.data?.events ?? [];
  const count = (resource, getter) => resource.error ? "—" : resource.data ? getter(resource.data) : "…";
  return <>
    <div className="stats-grid" role="region" aria-label="Organization statistics">
      <Link className="stat-card" to={`${base}/volunteers`}><span>Volunteer profiles</span><strong>{count(volunteers, ({ page }) => page.total)}</strong><small>Total profiles in this organization</small></Link>
      <Link className="stat-card" to={`${base}/events`}><span>Upcoming events</span><strong>{count(events, ({ page }) => page.total)}</strong><small>Events from today onward, including drafts</small></Link>
      <Link className="stat-card" to={`${base}/scheduling`}><span>Schedule drafts</span><strong>{count(scheduling, ({ draft_count }) => draft_count)}</strong><small>{scheduling.data ? `${scheduling.data.published_assignment_count} published assignments` : "Review and publish assignments"}</small></Link>
    </div>
    {scheduling.data?.published_needs_review && <div className="notice" role="alert"><strong>Published schedule needs review.</strong> Changes to volunteer or event data may affect assignments. <Link to={`${base}/scheduling`}>Review scheduling</Link></div>}
    {(events.error || volunteers.error || scheduling.error) && <div className="notice" role="status">Some summary information is temporarily unavailable. <button type="button" onClick={() => { if (events.error) events.retry(); if (volunteers.error) volunteers.retry(); if (scheduling.error) scheduling.retry(); }}>Retry dashboard summaries</button></div>}
    <section className="panel">
      <div className="section-heading"><div><p className="eyebrow">SCHEDULING AT A GLANCE</p><h2>{!scheduling.data ? "Scheduling overview" : scheduling.data.draft_count ? `${scheduling.data.draft_count} saved schedule draft${scheduling.data.draft_count === 1 ? "" : "s"}` : scheduling.data.published_assignment_count ? "Published schedule available" : "Start volunteer scheduling"}</h2></div><Link className="button primary" to={`${base}/scheduling`}>Open Scheduling</Link></div>
      <p>{scheduling.data ? `${scheduling.data.open_event_count} open events · ${scheduling.data.active_volunteer_count} active volunteers · ${scheduling.data.published_assignment_count} published assignments.` : "Review event readiness, generate a draft, make adjustments, and publish your schedule."}</p>
      {scheduling.data?.drafts.some((draft) => draft.stale) && <p className="notice">Saved drafts have changed inputs. <Link to={`${base}/scheduling`}>Review and regenerate stale drafts</Link>.</p>}
    </section>
    <div className="dashboard-grid">
      <section className="panel">
        <div className="section-heading"><div><p className="eyebrow">WHAT’S NEXT</p><h2>Upcoming events</h2></div><Link to={`${base}/events`}>View all events →</Link></div>
        {events.error ? <p>Unable to load upcoming events.</p> : !events.data ? <p role="status">Loading upcoming events…</p> : eventRows.length ? <div className="event-preview-list">{eventRows.slice(0, 4).map((event) => <Link className="event-preview" to={`${base}/events/${encodeURIComponent(event.id)}`} key={event.id}><span className="date-tile"><small>{new Date(`${event.date}T12:00:00`).toLocaleDateString("en-US", { month: "short" })}</small><strong>{Number(event.date.slice(-2))}</strong></span><span className="preview-content"><strong>{event.name}</strong><span>{event.start_time.slice(0, 5)}–{event.end_time.slice(0, 5)} · {event.location}</span><span>{event.required_volunteers} volunteer positions required</span></span><Badge>{event.status}</Badge></Link>)}</div> : <EmptyState title="No upcoming events">Create your first event to start planning.</EmptyState>}
      </section>
      <section className="panel"><div className="section-heading"><div><p className="eyebrow">YOUR WORKSPACE</p><h2>Quick actions</h2></div></div><div className="quick-actions">
        <Link to={`${base}/events/new`}><strong>Create an event <span aria-hidden="true">↗</span></strong><span>Set a date, location, and staffing roles.</span></Link>
        <Link to={`${base}/volunteers/new`}><strong>Add a volunteer <span aria-hidden="true">↗</span></strong><span>Create a volunteer profile and contact details.</span></Link>
        <Link to={`${base}/groups`}><strong>Manage scheduling groups <span aria-hidden="true">↗</span></strong><span>Coordinate volunteers who must be assigned together.</span></Link>
        <Link to={`${base}/scheduling`}><strong>Generate a schedule <span aria-hidden="true">↗</span></strong><span>Review draft assignments and publication readiness.</span></Link>
      </div></section>
    </div>
  </>;
}
