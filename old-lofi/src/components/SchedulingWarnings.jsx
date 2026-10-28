import { Link } from "react-router-dom";
import { assignmentIssues, eventConflict } from "../state/scheduling.js";

export default function SchedulingWarnings({ org, event }) {
  const related = org.events.filter((other) => eventConflict(event, other));
  const issues = assignmentIssues(
    org,
    org.assignments,
    [event.id],
    org.publishedSchedule?.overrides || [],
    { requireOpen: false },
  );
  return (
    <section className="panel">
      <div className="section-heading">
        <h2>Scheduling warnings & review</h2>
        <Link
          className="button"
          to={`/org/${org.id}/scheduling?event=${event.id}`}
        >
          Review event in Scheduling
        </Link>
      </div>
      {issues.length ? (
        <div className="notice error">
          <strong>Current assignments need attention.</strong>
          <ul>
            {issues.map((issue, index) => (
              <li key={index}>{issue.message}</li>
            ))}
          </ul>
        </div>
      ) : (
        <p>No blocking issues found in this event’s current assignments.</p>
      )}
      {related.length > 0 && (
        <>
          <h3>Events that cannot share an individual volunteer</h3>
          <ul>
            {related.map((other) => (
              <li key={other.id}>
                <Link to={`/org/${org.id}/events/${other.id}`}>
                  {other.name}
                </Link>
                : {eventConflict(event, other)}
              </li>
            ))}
          </ul>
          <p className="muted">
            These relationships restrict an individual’s assignments. Both
            events can still take place with different volunteers.
          </p>
        </>
      )}
    </section>
  );
}
