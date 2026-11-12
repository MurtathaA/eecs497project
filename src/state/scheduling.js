import { availabilityFor, eligibilityFor } from "./availability.js";
import { dateKey, requiredCount } from "./model.js";

const priorityRank = { High: 0, Medium: 1, Low: 2 };
const stableOrder = (a, b) => a.id.localeCompare(b.id);
export const groupFor = (org, volunteerId) =>
  org.schedulingGroups.find((group) =>
    group.memberVolunteerIds.includes(volunteerId),
  );
export function validateGroup(org, group) {
  if (!group.name.trim()) return "Enter a group name.";
  const members = group.memberVolunteerIds;
  if (members.length < 2)
    return "Select at least two individual volunteer profiles.";
  if (new Set(members).size !== members.length)
    return "A person can appear only once in a group.";
  if (members.some((id) => !org.volunteers.some((v) => v.id === id)))
    return "Every group member must be a volunteer in this organization.";
  if (
    org.schedulingGroups.some(
      (other) =>
        other.id !== group.id &&
        other.memberVolunteerIds.some((id) => members.includes(id)),
    )
  )
    return "A volunteer can belong to only one required-together group. Edit their existing group first.";
  return "";
}
export function saveGroup(org, group) {
  const error = validateGroup(org, group);
  if (error) throw new Error(error);
  const saved = {
    ...group,
    name: group.name.trim(),
    rule: "required-together",
  };
  return reconcilePublishedOverrides({
    ...org,
    schedulingGroups: org.schedulingGroups.some((item) => item.id === group.id)
      ? org.schedulingGroups.map((item) =>
          item.id === group.id ? saved : item,
        )
      : [...org.schedulingGroups, saved],
  });
}
export function timeOverlap(a, b) {
  return (
    a.date === b.date && a.startTime < b.endTime && b.startTime < a.endTime
  );
}
export function eventConflict(a, b) {
  if (a.id === b.id) return "";
  if (timeOverlap(a, b))
    return `Overlaps with ${b.name}. Choose another event or volunteer.`;
  if (a.excludedEventIds.includes(b.id) || b.excludedEventIds.includes(a.id))
    return `Manually exclusive with ${b.name}. Both events may run, but must use different volunteers.`;
  return "";
}
export const eligibleEvents = (org, today = dateKey(new Date())) =>
  org.events
    .filter((event) => event.status === "Open" && event.date >= today)
    .sort((a, b) =>
      `${a.date}${a.startTime}${a.id}`.localeCompare(
        `${b.date}${b.startTime}${b.id}`,
      ),
    );

// Ignore account contact edits and activity entries; capture all actual inputs.
export function schedulingFingerprint(org) {
  return JSON.stringify({
    events: org.events.map((e) => [
      e.id,
      e.name,
      e.description,
      e.location,
      e.date,
      e.startTime,
      e.endTime,
      e.status,
      e.priority,
      e.roles,
      e.excludedEventIds,
    ]),
    volunteers: org.volunteers.map((v) => [
      v.id,
      v.name,
      v.status,
      v.availability,
      v.qualifications,
      v.preferredRoles,
    ]),
    groups: org.schedulingGroups,
    assignments: org.assignments,
  });
}
export function scheduleIsStale(org, schedule = org.schedule, today) {
  return Boolean(
    schedule &&
      (schedule.needsReview ||
        schedule.inputSignature !== schedulingFingerprint(org) ||
        schedule.eventIds.some(
          (id) => !eligibleEvents(org, today).some((event) => event.id === id),
        )),
  );
}
export function scheduleStatus(org) {
  if (!org.schedule) return "No schedule generated";
  if (scheduleIsStale(org)) return "Needs review / regeneration";
  return org.schedule.status === "published"
    ? "Published schedule"
    : "Draft scheduling preview";
}
export function markSchedulesForReview(org) {
  const signature = schedulingFingerprint(org);
  const mark = (schedule) =>
    schedule && schedule.inputSignature !== signature
      ? { ...schedule, needsReview: true }
      : schedule;
  return reconcilePublishedOverrides({
    ...org,
    schedule: mark(org.schedule),
    publishedSchedule: mark(org.publishedSchedule),
  });
}
export const combinedAssignments = (org, schedule) => [
  ...org.assignments.filter((a) => !schedule.eventIds.includes(a.eventId)),
  ...schedule.assignments,
];

export function candidateReport(org, assignments, event, role, volunteer) {
  const availability = availabilityFor(volunteer, event);
  const eligibility = eligibilityFor(volunteer, role);
  const issues = [];
  if (volunteer.status !== "Active")
    issues.push(
      "Volunteer is inactive. Activate the profile before assigning.",
    );
  if (availability.status !== "Available")
    issues.push(`${availability.status}: ${availability.reason}`);
  if (eligibility.status !== "Qualified") issues.push(eligibility.reason);
  if (
    assignments.some(
      (a) => a.eventId === event.id && a.volunteerId === volunteer.id,
    )
  )
    issues.push(
      "Already fills a position at this event. Each person can fill only one position.",
    );
  if (
    assignments.filter((a) => a.eventId === event.id && a.roleId === role.id)
      .length >= Number(role.count)
  )
    issues.push(
      "This role is already full. Remove or replace an assignment first.",
    );
  for (const assignment of assignments.filter(
    (a) => a.volunteerId === volunteer.id && a.eventId !== event.id,
  )) {
    const other = org.events.find((e) => e.id === assignment.eventId);
    if (other) {
      const conflict = eventConflict(event, other);
      if (conflict) issues.push(conflict);
    }
  }
  return {
    availability,
    eligibility,
    issues: [...new Set(issues)],
    group: groupFor(org, volunteer.id),
    valid: !issues.length,
  };
}

function separationRecords(org, assignments, eventIds) {
  return eventIds.flatMap((eventId) =>
    org.schedulingGroups.flatMap((group) => {
      const present = group.memberVolunteerIds
        .filter((id) =>
          assignments.some(
            (a) => a.eventId === eventId && a.volunteerId === id,
          ),
        )
        .sort();
      if (!present.length || present.length === group.memberVolunteerIds.length)
        return [];
      return [
        {
          groupId: group.id,
          groupName: group.name,
          eventId,
          key: JSON.stringify([
            group.id,
            eventId,
            [...group.memberVolunteerIds].sort(),
            present,
          ]),
          presentVolunteerIds: present,
          missingVolunteerIds: group.memberVolunteerIds.filter(
            (id) => !present.includes(id),
          ),
        },
      ];
    }),
  );
}

// Only this organization-level list authorizes current published separations.
// Schedule overrides remain snapshots of decisions made in that run. Prune on
// every organization edit so a removed approval cannot revive if inputs revert.
export function reconcilePublishedOverrides(
  org,
  overrides = org.publishedOverrides || [],
) {
  const applicable = new Set(
    separationRecords(
      org,
      org.assignments,
      org.events.map((event) => event.id),
    ).map((record) => record.key),
  );
  const seen = new Set();
  return {
    ...org,
    publishedOverrides: overrides.filter((override) => {
      if (!applicable.has(override.key) || seen.has(override.key)) return false;
      seen.add(override.key);
      return true;
    }),
  };
}

export function assignmentIssues(
  org,
  assignments,
  eventIds,
  overrides = [],
  { groups = true, requireOpen = true } = {},
) {
  const issues = [];
  for (const assignment of assignments.filter((a) =>
    eventIds.includes(a.eventId),
  )) {
    const event = org.events.find((e) => e.id === assignment.eventId);
    const volunteer = org.volunteers.find(
      (v) => v.id === assignment.volunteerId,
    );
    const role = event?.roles.find((r) => r.id === assignment.roleId);
    if (!event || !volunteer || !role) {
      issues.push({
        eventId: assignment.eventId,
        volunteerId: assignment.volunteerId,
        message:
          "An assignment references a missing event, role, or volunteer. Remove it and assign an existing profile.",
      });
      continue;
    }
    const report = candidateReport(
      org,
      assignments.filter((a) => a !== assignment),
      event,
      role,
      volunteer,
    );
    if (requireOpen && event.status !== "Open")
      report.issues.push(
        "The event is not Open. Open the event or remove it from the schedule.",
      );
    report.issues.forEach((message) =>
      issues.push({
        eventId: event.id,
        volunteerId: volunteer.id,
        roleId: role.id,
        message: `${volunteer.name} · ${role.name}: ${message}`,
      }),
    );
  }
  if (groups)
    separationRecords(org, assignments, eventIds)
      .filter(
        (record) => !overrides.some((override) => override.key === record.key),
      )
      .forEach((record) =>
        issues.push({
          eventId: record.eventId,
          groupId: record.groupId,
          message: `${org.schedulingGroups.find((g) => g.id === record.groupId).name}: required group members are separated. Assign the complete group or explicitly confirm a group override.`,
        }),
      );
  return issues;
}

// A small deterministic, greedy demonstration. A group placement is staged in
// memory and committed only if every member can fill a distinct valid position.
function placeUnit(org, event, members, assignments, previous) {
  let staged = [...assignments];
  const choices = (member) =>
    event.roles.filter(
      (role) => candidateReport(org, staged, event, role, member).valid,
    );
  const ordered = [...members].sort(
    (a, b) => choices(a).length - choices(b).length || stableOrder(a, b),
  );
  for (const member of ordered) {
    const previousRole = previous.find(
      (a) => a.volunteerId === member.id && a.eventId === event.id,
    )?.roleId;
    const roles = choices(member).sort(
      (a, b) =>
        Number(b.id === previousRole) - Number(a.id === previousRole) ||
        Number(
          member.preferredRoles.some(
            (name) => name.toLowerCase() === b.name.toLowerCase(),
          ),
        ) -
          Number(
            member.preferredRoles.some(
              (name) => name.toLowerCase() === a.name.toLowerCase(),
            ),
          ) ||
        stableOrder(a, b),
    );
    if (!roles.length) return null;
    const role = roles[0];
    const existing = previous.find(
      (a) =>
        a.volunteerId === member.id &&
        a.eventId === event.id &&
        a.roleId === role.id,
    );
    staged.push(
      existing || {
        id: `assignment:${event.id}:${role.id}:${member.id}`,
        eventId: event.id,
        roleId: role.id,
        volunteerId: member.id,
      },
    );
  }
  return staged;
}

export function generateSchedule(
  org,
  selectedIds,
  { now = new Date(), today = dateKey(now) } = {},
) {
  const events = eligibleEvents(org, today)
    .filter((e) => selectedIds.includes(e.id))
    .sort(
      (a, b) =>
        priorityRank[a.priority] - priorityRank[b.priority] ||
        `${a.date}${a.startTime}${a.id}`.localeCompare(
          `${b.date}${b.startTime}${b.id}`,
        ),
    );
  if (!events.length)
    throw new Error("Select at least one upcoming Open event.");
  const eventIds = events.map((event) => event.id);
  let working = org.assignments.filter((a) => !eventIds.includes(a.eventId));
  const units = [];
  const seen = new Set();
  for (const volunteer of [...org.volunteers].sort(stableOrder)) {
    if (seen.has(volunteer.id)) continue;
    const group = groupFor(org, volunteer.id);
    const members = group
      ? group.memberVolunteerIds
          .map((id) => org.volunteers.find((v) => v.id === id))
          .filter(Boolean)
      : [volunteer];
    members.forEach((member) => seen.add(member.id));
    units.push(members);
  }
  for (const event of events) {
    const workload = (unit) =>
      unit.reduce(
        (sum, v) => sum + working.filter((a) => a.volunteerId === v.id).length,
        0,
      ) / unit.length;
    const hadAssignment = (unit) =>
      unit.some((v) =>
        org.assignments.some(
          (a) => a.eventId === event.id && a.volunteerId === v.id,
        ),
      );
    const ordered = [...units].sort(
      (a, b) =>
        Number(hadAssignment(b)) - Number(hadAssignment(a)) ||
        workload(a) - workload(b) ||
        stableOrder(a[0], b[0]),
    );
    for (const unit of ordered) {
      const placed = placeUnit(org, event, unit, working, org.assignments);
      if (placed) working = placed;
    }
  }
  return {
    id: `schedule:${org.id}:${now.getTime()}`,
    status: "draft",
    eventIds,
    assignments: working.filter((a) => eventIds.includes(a.eventId)),
    overrides: [],
    generatedAt: now.toISOString(),
    publishedAt: null,
    needsReview: false,
    inputSignature: schedulingFingerprint(org),
  };
}

export function adjustSchedule(
  org,
  schedule,
  change,
  acknowledgeGroups = false,
) {
  if (
    !schedule ||
    schedule.status !== "draft" ||
    scheduleIsStale(org, schedule)
  )
    throw new Error("Generate a fresh draft before changing assignments.");
  if (!schedule.eventIds.includes(change.eventId))
    throw new Error("This event is not in the current preview.");
  const existing = schedule.assignments.find(
    (a) => a.id === change.assignmentId,
  );
  if (change.assignmentId && (!existing || existing.eventId !== change.eventId))
    throw new Error("The assignment has changed. Reopen its review controls.");
  let assignments = schedule.assignments.filter(
    (a) => a.id !== change.assignmentId,
  );
  if (change.volunteerId)
    assignments = [
      ...assignments,
      {
        id: `assignment:${change.eventId}:${change.roleId}:${change.volunteerId}`,
        eventId: change.eventId,
        roleId: change.roleId,
        volunteerId: change.volunteerId,
      },
    ];
  const combined = combinedAssignments(org, { ...schedule, assignments });
  const issues = assignmentIssues(org, combined, schedule.eventIds, [], {
    groups: false,
  });
  if (issues.length) throw new Error(issues[0].message);
  const separations = separationRecords(org, combined, schedule.eventIds);
  const requiredOverrides = separations.filter(
    (record) =>
      !schedule.overrides.some((override) => override.key === record.key),
  );
  const overrides = separations.map(
    (record) =>
      schedule.overrides.find((override) => override.key === record.key) || {
        ...record,
        acknowledgedAt: new Date().toISOString(),
        reason:
          "Coordinator explicitly confirmed required-together separation.",
      },
  );
  return {
    requiredOverrides,
    schedule: {
      ...schedule,
      assignments,
      overrides:
        acknowledgeGroups || !requiredOverrides.length
          ? overrides
          : schedule.overrides,
    },
  };
}

export function previewSummary(org, schedule) {
  const overrides = schedule.status === "published"
    ? org.publishedOverrides || []
    : schedule.overrides;
  const events = schedule.eventIds
    .map((id) => org.events.find((e) => e.id === id))
    .filter(Boolean);
  const required = events.reduce((sum, event) => sum + requiredCount(event), 0);
  const filled = schedule.assignments.length;
  const issues = assignmentIssues(
    org,
    combinedAssignments(org, schedule),
    schedule.eventIds,
    overrides,
  );
  const full = events.filter(
    (event) =>
      schedule.assignments.filter((a) => a.eventId === event.id).length ===
      requiredCount(event),
  ).length;
  const attention = events.filter(
    (event) =>
      schedule.assignments.filter((a) => a.eventId === event.id).length <
        requiredCount(event) ||
      issues.some((issue) => issue.eventId === event.id) ||
      overrides.some((override) => override.eventId === event.id),
  ).length;
  return {
    required,
    filled,
    unfilled: Math.max(0, required - filled),
    fullyStaffed: full,
    attention,
    issues,
  };
}
export function publishSchedule(org, schedule, { now = new Date() } = {}) {
  if (
    !schedule ||
    schedule.status !== "draft" ||
    scheduleIsStale(org, schedule, dateKey(now))
  )
    throw new Error(
      "The scheduling data changed. Generate and review a fresh draft before publishing.",
    );
  const summary = previewSummary(org, schedule);
  if (summary.issues.length) throw new Error(summary.issues[0].message);
  const next = reconcilePublishedOverrides(
    { ...org, assignments: combinedAssignments(org, schedule) },
    [
      ...(org.publishedOverrides || []).filter(
        (override) => !schedule.eventIds.includes(override.eventId),
      ),
      ...schedule.overrides.filter((override) =>
        schedule.eventIds.includes(override.eventId),
      ),
    ],
  );
  const published = {
    ...schedule,
    status: "published",
    publishedAt: now.toISOString(),
    inputSignature: schedulingFingerprint(next),
    needsReview: false,
  };
  return { ...next, schedule: published, publishedSchedule: published };
}
