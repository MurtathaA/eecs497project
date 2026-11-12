import { test } from "node:test";
import assert from "node:assert/strict";
import {
  availabilityFor,
  eligibilityFor,
  emptyAvailability,
  validateAvailability,
} from "../src/state/availability.js";
import { normalizeData } from "../src/state/migration.js";
import {
  createDemoData,
  emptyOrganization,
  statistics,
} from "../src/state/model.js";
import {
  adjustSchedule,
  assignmentIssues,
  combinedAssignments,
  eligibleEvents,
  eventConflict,
  generateSchedule,
  markSchedulesForReview,
  previewSummary,
  publishSchedule,
  saveGroup,
  scheduleIsStale,
  timeOverlap,
  validateGroup,
} from "../src/state/scheduling.js";

const clock = new Date(2099, 5, 1, 8);
const available = () => ({
  weekly: Array.from({ length: 7 }, (_, day) => ({
    id: `day${day}`,
    day,
    startTime: "08:00",
    endTime: "20:00",
  })),
  exceptions: [],
});
function fixture() {
  const org = emptyOrganization({
    id: "test",
    name: "Test organization",
    email: "test@example.org",
  });
  org.accounts = [{ id: "a", name: "Contact", email: "test@example.org" }];
  org.volunteers = ["a", "b", "c", "d"].map((id) => ({
    id,
    accountId: "a",
    name: `Volunteer ${id}`,
    status: "Active",
    preferredRoles: [],
    qualifications: [],
    availability: available(),
  }));
  org.events = [
    {
      id: "e1",
      name: "Morning event",
      date: "2099-06-01",
      startTime: "09:00",
      endTime: "12:00",
      priority: "High",
      status: "Open",
      location: "Hall",
      description: "",
      roles: [
        {
          id: "r1",
          name: "Greeter",
          count: 2,
          eligibility: "",
          requiredQualifications: [],
        },
      ],
      excludedEventIds: [],
      interestedVolunteerIds: [],
    },
  ];
  return org;
}
const generate = (org) =>
  generateSchedule(
    org,
    eligibleEvents(org, "2099-06-01").map((e) => e.id),
    { now: clock },
  );

function publishedSeparation() {
  let org = saveGroup(fixture(), {
    id: "g", name: "Together", memberVolunteerIds: ["a", "b"],
  });
  org.events.push({ ...structuredClone(org.events[0]), id: "e2", date: "2099-06-02" });
  const draft = generateSchedule(org, ["e1"], { now: clock });
  const assignment = draft.assignments.find((a) => a.volunteerId === "b");
  const confirmed = adjustSchedule(org, draft, {
    assignmentId: assignment.id, eventId: "e1", roleId: "r1", volunteerId: null,
  }, true).schedule;
  return publishSchedule(org, confirmed, { now: clock });
}

test("approved separation survives unrelated publication without changing assignments or warnings", () => {
  const first = publishedSeparation();
  const before = structuredClone(first.assignments.filter((a) => a.eventId === "e1"));
  const approved = first.publishedSchedule.overrides;
  const second = publishSchedule(first,
    generateSchedule(first, ["e2"], { now: clock }), { now: clock });
  assert.deepEqual(second.assignments.filter((a) => a.eventId === "e1"), before);
  assert.deepEqual(second.publishedOverrides, approved);
  assert.deepEqual(assignmentIssues(second, second.assignments, ["e1"], second.publishedOverrides), []);
  const reloaded = normalizeData(JSON.parse(JSON.stringify({ organizations: [second] })));
  assert.deepEqual(reloaded.organizations[0].publishedOverrides, approved);
});

test("republishing the original event removes its obsolete approval and draft edits stay separate", () => {
  const org = publishedSeparation();
  const before = structuredClone(org);
  const fresh = generateSchedule(org, ["e1"], { now: clock });
  assert.deepEqual(fresh.overrides, []);
  assert.deepEqual(org, before);
  const next = publishSchedule(org, fresh, { now: clock });
  assert.deepEqual(next.publishedOverrides, []);
  assert.equal(next.assignments.filter((a) => a.eventId === "e1").length, 2);
  assert.deepEqual(normalizeData({ organizations: [next] }).organizations[0].publishedOverrides, []);
});

test("membership changes permanently invalidate approvals even when membership is restored", () => {
  const org = publishedSeparation();
  const group = org.schedulingGroups[0];
  const changed = saveGroup(org, { ...group, memberVolunteerIds: ["a", "c"] });
  assert.deepEqual(changed.publishedOverrides, []);
  const restored = saveGroup(changed, group);
  const loaded = normalizeData(JSON.parse(JSON.stringify({ organizations: [restored] }))).organizations[0];
  assert.deepEqual(loaded.publishedOverrides, []);
  assert.ok(assignmentIssues(loaded, loaded.assignments, ["e1"], loaded.publishedOverrides)
    .some((issue) => issue.groupId === "g"));
  // The old run still records its decision, but cannot authorize current data.
  assert.equal(loaded.publishedSchedule.overrides.length, 1);
  assert.ok(previewSummary(loaded, loaded.publishedSchedule).issues.some((issue) => issue.groupId === "g"));
});

test("group removal permanently invalidates its approvals", () => {
  const org = publishedSeparation();
  const removed = markSchedulesForReview({ ...org, schedulingGroups: [] });
  assert.deepEqual(removed.publishedOverrides, []);
  const restored = markSchedulesForReview({ ...removed, schedulingGroups: org.schedulingGroups });
  assert.deepEqual(normalizeData({ organizations: [restored] }).organizations[0].publishedOverrides, []);
});

test("removing a separation prunes approvals and restoring assignments cannot revive them", () => {
  const org = publishedSeparation();
  for (const assignments of [[], [...org.assignments, {
    id: "restored-b", eventId: "e1", roleId: "r1", volunteerId: "b",
  }]]) {
    const changed = markSchedulesForReview({ ...org, assignments });
    assert.deepEqual(changed.publishedOverrides, []);
    const restored = markSchedulesForReview({ ...changed, assignments: org.assignments });
    assert.deepEqual(normalizeData({ organizations: [restored] }).organizations[0].publishedOverrides, []);
  }
});

test("a different separation needs new explicit confirmation and cannot use the published approval", () => {
  const org = publishedSeparation();
  const draft = generateSchedule(org, ["e1"], { now: clock });
  const assignment = draft.assignments.find((a) => a.volunteerId === "a");
  const change = { assignmentId: assignment.id, eventId: "e1", roleId: "r1", volunteerId: null };
  const unconfirmed = adjustSchedule(org, draft, change);
  assert.equal(unconfirmed.requiredOverrides.length, 1);
  assert.notEqual(unconfirmed.requiredOverrides[0].key, org.publishedOverrides[0].key);
  assert.throws(() => publishSchedule(org, unconfirmed.schedule, { now: clock }), /separated/);
  assert.equal(org.publishedOverrides.length, 1);
  const confirmed = adjustSchedule(org, draft, change, true).schedule;
  const published = publishSchedule(org, confirmed, { now: clock });
  assert.deepEqual(published.publishedOverrides, confirmed.overrides);
  assert.deepEqual(published.publishedOverrides[0].presentVolunteerIds, ["b"]);
});

test("legacy publication approvals migrate with metadata and normalization is idempotent", () => {
  const org = publishedSeparation();
  org.publishedSchedule.overrides[0].acknowledgedAt = "2026-01-02T03:04:05.000Z";
  org.publishedSchedule.overrides[0].reason = "Approved exception";
  delete org.publishedOverrides;
  const legacy = { version: 2, organizations: [org] };
  const before = structuredClone(legacy);
  const migrated = normalizeData(legacy);
  assert.deepEqual(legacy, before);
  assert.deepEqual(migrated.organizations[0].publishedOverrides, org.publishedSchedule.overrides);
  assert.deepEqual(normalizeData(migrated), migrated);
  for (const field of ["assignments", "events", "schedulingGroups", "volunteers"])
    assert.deepEqual(migrated.organizations[0][field], org[field]);
  // An explicit empty list is authoritative, even with a matching legacy run.
  migrated.organizations[0].publishedOverrides = [];
  assert.deepEqual(normalizeData(migrated).organizations[0].publishedOverrides, []);
});

test("migration drops obsolete legacy approvals, ignores draft acknowledgements and supports empty organizations", () => {
  const org = publishedSeparation();
  delete org.publishedOverrides;
  org.schedulingGroups = [];
  assert.deepEqual(normalizeData({ organizations: [org] }).organizations[0].publishedOverrides, []);
  const draftOnly = publishedSeparation();
  delete draftOnly.publishedOverrides;
  draftOnly.schedule = { ...draftOnly.schedule, status: "draft" };
  draftOnly.publishedSchedule = null;
  assert.deepEqual(normalizeData({ organizations: [draftOnly] }).organizations[0].publishedOverrides, []);
  const empty = emptyOrganization({ id: "empty" });
  delete empty.publishedOverrides;
  assert.deepEqual(normalizeData({ organizations: [empty] }).organizations[0].publishedOverrides, []);
});

test("weekly availability covers the full event and distinguishes missing information", () => {
  const org = fixture(),
    event = org.events[0],
    volunteer = org.volunteers[0];
  assert.equal(availabilityFor(volunteer, event).status, "Available");
  volunteer.availability.weekly.forEach((row) => (row.endTime = "11:59"));
  assert.equal(availabilityFor(volunteer, event).status, "Unavailable");
  volunteer.availability = emptyAvailability();
  assert.equal(
    availabilityFor(volunteer, event).status,
    "Availability not provided",
  );
  assert.match(
    validateAvailability({
      weekly: [{ day: 1, startTime: "12:00", endTime: "10:00" }],
      exceptions: [],
    }),
    /end time/,
  );
});

test("date exceptions override weekly times, including multiple explicit intervals", () => {
  const org = fixture(),
    event = org.events[0],
    volunteer = org.volunteers[0];
  volunteer.availability.exceptions = [
    { date: event.date, unavailable: true, intervals: [] },
  ];
  assert.equal(availabilityFor(volunteer, event).status, "Unavailable");
  volunteer.availability = {
    weekly: [],
    exceptions: [
      {
        date: event.date,
        unavailable: false,
        intervals: [
          { startTime: "09:00", endTime: "10:00" },
          { startTime: "09:00", endTime: "12:00" },
        ],
      },
    ],
  };
  assert.equal(availabilityFor(volunteer, event).status, "Available");
  volunteer.availability.exceptions[0].intervals = [
    { startTime: "09:00", endTime: "10:00" },
    { startTime: "10:00", endTime: "12:00" },
  ];
  assert.equal(availabilityFor(volunteer, event).status, "Unavailable");
  volunteer.availability.exceptions.push({
    ...volunteer.availability.exceptions[0],
  });
  assert.match(
    validateAvailability(volunteer.availability),
    /one exception per date/,
  );
});

test("time overlap uses strict endpoints and manual exclusions also cover non-overlapping events", () => {
  const a = fixture().events[0];
  const b = {
    ...a,
    id: "e2",
    name: "Other event",
    startTime: "11:00",
    endTime: "13:00",
  };
  assert.equal(timeOverlap(a, b), true);
  assert.match(eventConflict(a, b), /Overlaps/);
  b.startTime = "12:00";
  assert.equal(timeOverlap(a, b), false);
  b.excludedEventIds = ["e1"];
  assert.match(eventConflict(a, b), /Manually exclusive/);
  assert.match(eventConflict(b, a), /Manually exclusive/);
  b.excludedEventIds = [];
  b.date = "2099-06-02";
  assert.equal(eventConflict(a, b), "");
});

test("groups validate references, unique membership, and independence from accounts", () => {
  let org = fixture();
  assert.equal(org.schedulingGroups.length, 0);
  const group = {
    id: "g",
    name: "Parent and child",
    memberVolunteerIds: ["a", "b"],
  };
  assert.equal(validateGroup(org, group), "");
  org = saveGroup(org, group);
  assert.match(
    validateGroup(org, { ...group, id: "g2", memberVolunteerIds: ["a", "c"] }),
    /only one/,
  );
  assert.match(
    validateGroup(org, { ...group, memberVolunteerIds: ["a", "a"] }),
    /only once/,
  );
  assert.match(
    validateGroup(org, { ...group, memberVolunteerIds: ["a", "missing"] }),
    /must be a volunteer/,
  );
  assert.match(
    validateGroup(org, { ...group, memberVolunteerIds: ["a"] }),
    /at least two/,
  );
  assert.equal(org.volunteers.length, 4);
});

test("generator stages group placements atomically across different eligible roles", () => {
  let org = fixture();
  org.volunteers = org.volunteers.slice(0, 2);
  org = saveGroup(org, {
    id: "g",
    name: "Together",
    memberVolunteerIds: ["a", "b"],
  });
  org.events[0].roles = [
    {
      id: "lead",
      name: "Leader",
      count: 1,
      eligibility: "Orientation",
      requiredQualifications: ["leader"],
    },
    {
      id: "greeter",
      name: "Greeter",
      count: 1,
      eligibility: "",
      requiredQualifications: [],
    },
  ];
  org.volunteers[0].qualifications = ["leader"];
  const schedule = generate(org);
  assert.equal(schedule.assignments.length, 2);
  assert.equal(
    schedule.assignments.find((a) => a.volunteerId === "a").roleId,
    "lead",
  );
  org.volunteers[1].availability = emptyAvailability();
  assert.equal(generate(org).assignments.length, 0);
  org.volunteers[1].availability = available();
  org.events[0].roles = [
    {
      id: "greeter",
      name: "Greeter",
      count: 1,
      eligibility: "",
      requiredQualifications: [],
    },
  ];
  assert.equal(generate(org).assignments.length, 0);
});

test("eligibility is explicit, capacity is respected, inactive and unknown volunteers are excluded", () => {
  const org = fixture();
  const role = org.events[0].roles[0];
  role.eligibility = "Orientation";
  assert.equal(
    eligibilityFor(org.volunteers[0], role).status,
    "Eligibility not confirmed",
  );
  assert.equal(generate(org).assignments.length, 0);
  role.requiredQualifications = ["trained"];
  org.volunteers[0].qualifications = ["TRAINED"];
  assert.equal(eligibilityFor(org.volunteers[0], role).status, "Qualified");
  assert.equal(generate(org).assignments.length, 1);
  org.volunteers[0].status = "Inactive";
  assert.equal(generate(org).assignments.length, 0);
  role.eligibility = "";
  role.requiredQualifications = [];
  org.volunteers.forEach((v) => (v.availability = emptyAvailability()));
  assert.equal(generate(org).assignments.length, 0);
});

test("deterministic generation respects overlaps, exclusions, priority and external commitments", () => {
  const org = fixture();
  org.volunteers = org.volunteers.slice(0, 1);
  org.events[0].roles[0].count = 1;
  org.events.push({
    ...structuredClone(org.events[0]),
    id: "e2",
    name: "Low priority",
    priority: "Low",
    startTime: "10:00",
    endTime: "13:00",
  });
  const first = generate(org),
    second = generate(org);
  assert.deepEqual(first.assignments, second.assignments);
  assert.deepEqual(
    first.assignments.map((a) => a.eventId),
    ["e1"],
  );
  org.events[1].startTime = "13:00";
  org.events[1].endTime = "14:00";
  org.events[0].excludedEventIds = ["e2"];
  assert.equal(generate(org).assignments.length, 1);
  org.events[0].excludedEventIds = [];
  org.assignments = [
    { id: "existing", eventId: "e2", roleId: "r1", volunteerId: "a" },
  ];
  const preview = generateSchedule(org, ["e1"], { now: clock });
  assert.equal(preview.assignments.length, 1);
  assert.equal(combinedAssignments(org, preview).length, 2);
  org.events[1].startTime = "11:00";
  assert.equal(
    generateSchedule(org, ["e1"], { now: clock }).assignments.length,
    0,
  );
});

test("fairness uses existing workloads and valid existing placements keep their IDs", () => {
  const org = fixture();
  org.events[0].roles[0].count = 1;
  org.events.push({
    ...structuredClone(org.events[0]),
    id: "past",
    date: "2099-05-30",
  });
  org.assignments = [
    { id: "history", volunteerId: "a", eventId: "past", roleId: "r1" },
  ];
  assert.equal(generate(org).assignments[0].volunteerId, "b");
  org.assignments.push({
    id: "stable",
    volunteerId: "c",
    eventId: "e1",
    roleId: "r1",
  });
  assert.equal(generate(org).assignments[0].id, "stable");
});

test("manual replacement and removal recalculate counts without changing current assignments", () => {
  const org = fixture();
  let schedule = generate(org);
  const original = structuredClone(org.assignments);
  const replaced = schedule.assignments[0];
  schedule = adjustSchedule(org, schedule, {
    assignmentId: replaced.id,
    eventId: "e1",
    roleId: "r1",
    volunteerId: "d",
  }).schedule;
  assert.ok(schedule.assignments.some((a) => a.volunteerId === "d"));
  assert.deepEqual(org.assignments, original);
  assert.equal(previewSummary(org, schedule).filled, 2);
  schedule = adjustSchedule(org, schedule, {
    assignmentId: schedule.assignments[0].id,
    eventId: "e1",
    roleId: "r1",
    volunteerId: null,
  }).schedule;
  assert.equal(previewSummary(org, schedule).unfilled, 1);
  const unknown = {
    ...org,
    volunteers: org.volunteers.map((v) =>
      v.id === "c" ? { ...v, availability: emptyAvailability() } : v,
    ),
  };
  const fresh = generate(unknown);
  assert.throws(
    () =>
      adjustSchedule(unknown, fresh, {
        assignmentId: fresh.assignments[0].id,
        eventId: "e1",
        roleId: "r1",
        volunteerId: "c",
      }),
    /Availability not provided/,
  );
});

test("group overrides require acknowledgement and never bypass hard constraints", () => {
  let org = fixture();
  org = saveGroup(org, {
    id: "g",
    name: "Together",
    memberVolunteerIds: ["a", "b"],
  });
  const draft = generate(org);
  const assignment = draft.assignments.find((a) => a.volunteerId === "a");
  const change = {
    assignmentId: assignment.id,
    eventId: "e1",
    roleId: "r1",
    volunteerId: null,
  };
  const proposed = adjustSchedule(org, draft, change);
  assert.equal(proposed.requiredOverrides.length, 1);
  assert.ok(previewSummary(org, proposed.schedule).issues.length);
  const confirmed = adjustSchedule(org, draft, change, true).schedule;
  assert.equal(confirmed.overrides.length, 1);
  assert.equal(previewSummary(org, confirmed).issues.length, 0);
  assert.equal(
    publishSchedule(org, confirmed, { now: clock }).assignments.length,
    1,
  );
  const invalid = {
    ...org,
    volunteers: org.volunteers.map((v) =>
      v.id === "d" ? { ...v, status: "Inactive" } : v,
    ),
  };
  const fresh = generate(invalid);
  assert.throws(
    () =>
      adjustSchedule(
        invalid,
        fresh,
        {
          assignmentId: fresh.assignments[0].id,
          eventId: "e1",
          roleId: "r1",
          volunteerId: "d",
        },
        true,
      ),
    /inactive/,
  );
});

test("publication updates shared counts, keeps unselected assignments, and regeneration keeps publication intact", () => {
  const org = fixture();
  const draft = generate(org);
  const published = publishSchedule(org, draft, { now: clock });
  assert.equal(published.assignments.length, 2);
  assert.equal(statistics(published, "2099-06-01").openPositions, 0);
  assert.equal(published.schedule.status, "published");
  assert.ok(published.publishedSchedule.publishedAt);
  assert.equal(
    scheduleIsStale(published, published.schedule, "2099-06-01"),
    false,
  );
  const regenerated = generate(published);
  assert.equal(regenerated.status, "draft");
  assert.equal(published.assignments.length, 2);
  const changed = markSchedulesForReview({
    ...published,
    volunteers: published.volunteers.map((v, i) =>
      i ? v : { ...v, qualifications: ["new-tag"] },
    ),
  });
  assert.equal(changed.schedule.needsReview, true);
  assert.throws(
    () => publishSchedule(changed, { ...regenerated }, { now: clock }),
    /changed/,
  );
});

test("Priority 1 migration preserves all records, IDs, exclusions, assignments, and unknown eligibility", () => {
  const org = fixture();
  delete org.schedulingGroups;
  delete org.schedule;
  delete org.publishedSchedule;
  org.events[0].excludedEventIds = ["custom"];
  org.events[0].roles[0].eligibility = "Human-readable requirement";
  delete org.events[0].roles[0].requiredQualifications;
  org.volunteers.forEach((v) => {
    delete v.availability;
    delete v.qualifications;
    v.availabilitySummary = "Weekends (legacy)";
  });
  org.assignments = [
    { id: "legacy", volunteerId: "a", eventId: "e1", roleId: "r1" },
  ];
  const v1 = { version: 1, organizations: [org] };
  const before = structuredClone(v1);
  const migrated = normalizeData(v1);
  assert.deepEqual(v1, before);
  assert.equal(migrated.version, 2);
  assert.equal(migrated.organizations[0].volunteers.length, 4);
  assert.deepEqual(migrated.organizations[0].assignments, org.assignments);
  assert.deepEqual(migrated.organizations[0].events[0].excludedEventIds, [
    "custom",
  ]);
  assert.equal(
    availabilityFor(migrated.organizations[0].volunteers[0], org.events[0])
      .status,
    "Availability not provided",
  );
  assert.deepEqual(normalizeData(migrated), migrated);
  assert.deepEqual(
    normalizeData({ ...v1, version: 99 }).organizations[0].accounts,
    org.accounts,
  );
});

test("expanded sample supports the complete demonstration without invalid generated assignments", () => {
  const org = createDemoData().organizations[0];
  assert.ok(org.volunteers.length >= 15);
  assert.ok(org.events.length >= 8);
  assert.ok(
    org.accounts.filter(
      (a) => org.volunteers.filter((v) => v.accountId === a.id).length > 1,
    ).length >= 2,
  );
  const schedule = generateSchedule(
    org,
    eligibleEvents(org).map((e) => e.id),
  );
  assert.equal(
    assignmentIssues(org, combinedAssignments(org, schedule), schedule.eventIds)
      .length,
    0,
  );
  assert.ok(previewSummary(org, schedule).unfilled > 0);
  for (const event of org.events)
    for (const role of event.roles)
      assert.ok(
        schedule.assignments.filter(
          (a) => a.eventId === event.id && a.roleId === role.id,
        ).length <= role.count,
      );
  assert.ok(!schedule.eventIds.includes("e3"));
});
