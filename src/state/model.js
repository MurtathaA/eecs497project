import { expandSchedulingDemo } from "./demoScheduling.js";
export const STORAGE_KEY = "eecs497-volunteer-desk-v1";
export const uid = () => crypto.randomUUID();
export const emptyOrganization = (fields) => ({
  ...fields,
  id: fields.id || uid(),
  events: [],
  volunteers: [],
  accounts: [],
  assignments: [],
  activity: [],
  schedulingGroups: [],
  schedule: null,
  publishedSchedule: null,
    publishedOverrides: [],
});

// Local dates deliberately avoid UTC conversions: all event times are local.
export function dateKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
export function localDate(value) {
  return new Date(`${value}T12:00:00`);
}
export function formatDate(value, options = {}) {
  return localDate(value).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    ...options,
  });
}
export function formatTime(value) {
  const [hours, minutes] = value.split(":");
  return `${Number(hours) % 12 || 12}:${minutes} ${Number(hours) >= 12 ? "PM" : "AM"}`;
}
export const requiredCount = (event) =>
  event.roles.reduce((sum, role) => sum + Number(role.count), 0);
export const eventAssignments = (org, eventId) =>
  org.assignments.filter((a) => a.eventId === eventId);
export const upcomingEvents = (org, today = dateKey(new Date())) =>
  org.events
    .filter((event) => event.date >= today && event.status !== "Cancelled")
    .sort((a, b) =>
      `${a.date}${a.startTime}`.localeCompare(`${b.date}${b.startTime}`),
    );
export function statistics(org, today) {
  const upcoming = upcomingEvents(org, today);
  return {
    volunteers: org.volunteers.length,
    accounts: org.accounts.length,
    events: upcoming.length,
    openPositions: upcoming.reduce(
      (sum, event) =>
        sum +
        Math.max(
          0,
          requiredCount(event) - eventAssignments(org, event.id).length,
        ),
      0,
    ),
  };
}

// Store relationships by ID. Accounts never imply scheduling group membership.
// Published assignments remain separate from a scheduling draft.
export function saveEvent(org, event) {
  const selected = new Set(event.excludedEventIds);
  const exists = org.events.some((item) => item.id === event.id);
  const events = org.events.map((item) => {
    if (item.id === event.id) return event;
    const exclusions = item.excludedEventIds.filter((id) => id !== event.id);
    if (selected.has(item.id)) exclusions.push(event.id);
    return { ...item, excludedEventIds: exclusions };
  });
  if (!exists) events.push(event);
  return { ...org, events };
}

export function validateEvent(event, org) {
  if (
    !event.name.trim() ||
    !event.date ||
    !event.startTime ||
    !event.endTime ||
    !event.location.trim()
  )
    return "Complete all required event fields.";
  if (event.endTime <= event.startTime)
    return "End time must be later than start time. Overnight events are not supported in this prototype.";
  if (!event.roles.length) return "Add at least one volunteer role.";
  const names = new Set();
  for (const role of event.roles) {
    if (
      !role.name.trim() ||
      !Number.isInteger(Number(role.count)) ||
      Number(role.count) < 1
    )
      return "Each role needs a name and a whole number of positions greater than zero.";
    const name = role.name.trim().toLowerCase();
    if (names.has(name)) return "Use a different name for each volunteer role.";
    names.add(name);
    const filled = org.assignments.filter(
      (a) => a.eventId === event.id && a.roleId === role.id,
    ).length;
    if (Number(role.count) < filled)
      return `${role.name} already has ${filled} assignments. Its required count cannot be lower than that. Remove assignments in Scheduling first.`;
  }
  const removedAssignedRole = org.assignments.some(
    (a) =>
      a.eventId === event.id && !event.roles.some((r) => r.id === a.roleId),
  );
  if (removedAssignedRole)
    return "A role with assignments cannot be removed. Remove its assignments in Scheduling first.";
  return "";
}

export function createDemoData(now = new Date()) {
  const onDay = (offset) => {
    const d = new Date(now);
    d.setDate(d.getDate() + offset);
    return dateKey(d);
  };
  const org = emptyOrganization({
    id: "community",
    name: "Ann Arbor Community Collective",
    description:
      "Neighbors helping neighbors through food access, community care, and shared spaces.",
    email: "hello@example.org",
    location: "Ann Arbor, Michigan",
  });
  org.accounts = [
    {
      id: "a1",
      name: "John Smith",
      email: "john@example.org",
      phone: "734-555-0101",
      source: "Sample account",
    },
    {
      id: "a2",
      name: "Maya Patel",
      email: "maya@example.org",
      phone: "734-555-0102",
      source: "Sample account",
    },
    {
      id: "a3",
      name: "Robert Chen",
      email: "robert@example.org",
      phone: "734-555-0103",
      source: "Sample account",
    },
    {
      id: "a4",
      name: "Alex Johnson",
      email: "alex@example.org",
      phone: "734-555-0104",
      source: "Sample account",
    },
    {
      id: "a5",
      name: "Sam Rivera",
      email: "sam@example.org",
      phone: "734-555-0105",
      source: "Sample account",
    },
    {
      id: "a6",
      name: "Diane Williams",
      email: "diane@example.org",
      phone: "734-555-0106",
      source: "Sample account",
    },
  ];
  org.volunteers = [
    {
      id: "v1",
      accountId: "a1",
      name: "John Smith",
      email: "john@example.org",
      phone: "734-555-0101",
      preferredRoles: ["Food preparation", "Greeter"],
      status: "Active",
      availabilitySummary: "Weekday mornings (sample)",
    },
    {
      id: "v2",
      accountId: "a1",
      name: "Emma Smith",
      email: "",
      phone: "",
      preferredRoles: ["Greeter"],
      status: "Active",
      availabilitySummary: "Saturday mornings (sample)",
    },
    {
      id: "v3",
      accountId: "a2",
      name: "Maya Patel",
      email: "maya@example.org",
      phone: "",
      preferredRoles: ["Event leader"],
      status: "Active",
      availabilitySummary: "Weekends (sample)",
    },
    {
      id: "v4",
      accountId: "a3",
      name: "Robert Chen",
      email: "robert@example.org",
      phone: "",
      preferredRoles: ["Food preparation"],
      status: "Active",
      availabilitySummary: "Weekday mornings (sample)",
    },
    {
      id: "v5",
      accountId: "a4",
      name: "Alex Johnson",
      email: "alex@example.org",
      phone: "",
      preferredRoles: ["Setup", "Greeter"],
      status: "Active",
      availabilitySummary: "Weekends (sample)",
    },
    {
      id: "v6",
      accountId: "a5",
      name: "Sam Rivera",
      email: "sam@example.org",
      phone: "",
      preferredRoles: ["Setup"],
      status: "Active",
      availabilitySummary: "Not provided",
    },
    {
      id: "v7",
      accountId: "a6",
      name: "Diane Williams",
      email: "diane@example.org",
      phone: "",
      preferredRoles: ["Greeter"],
      status: "Inactive",
      availabilitySummary: "Not provided",
    },
  ];
  org.events = [
    {
      id: "e1",
      name: "Community Food Distribution",
      description:
        "Welcome neighbors and help prepare and distribute fresh food boxes.",
      date: onDay(2),
      startTime: "09:00",
      endTime: "12:00",
      location: "Community Center · Main hall",
      priority: "High",
      status: "Open",
      roles: [
        { id: "r1", name: "Greeter", count: 2, eligibility: "" },
        {
          id: "r2",
          name: "Food preparation",
          count: 3,
          eligibility: "Food safety orientation",
        },
        {
          id: "r3",
          name: "Event leader",
          count: 1,
          eligibility: "Prior event experience",
        },
      ],
      excludedEventIds: [],
      interestedVolunteerIds: ["v5", "v6"],
    },
    {
      id: "e2",
      name: "Riverside Park Cleanup",
      description:
        "Help care for our shared outdoor spaces. Supplies will be provided.",
      date: onDay(5),
      startTime: "10:00",
      endTime: "13:00",
      location: "Riverside Park · North entrance",
      priority: "Medium",
      status: "Open",
      roles: [
        { id: "r4", name: "Cleanup crew", count: 4, eligibility: "" },
        { id: "r5", name: "Event leader", count: 1, eligibility: "" },
      ],
      excludedEventIds: [],
      interestedVolunteerIds: ["v1"],
    },
    {
      id: "e3",
      name: "Winter Coat Drive",
      description:
        "Sort donated coats and set up the collection area for our winter drive.",
      date: onDay(9),
      startTime: "13:00",
      endTime: "16:00",
      location: "Westside Resource Center",
      priority: "High",
      status: "Draft",
      roles: [
        { id: "r6", name: "Setup", count: 3, eligibility: "" },
        { id: "r7", name: "Greeter", count: 2, eligibility: "" },
      ],
      excludedEventIds: [],
      interestedVolunteerIds: [],
    },
    {
      id: "e4",
      name: "Neighborhood Welcome Lunch",
      description: "Set tables and greet new members of the neighborhood.",
      date: onDay(15),
      startTime: "11:00",
      endTime: "14:00",
      location: "Community Center · Courtyard",
      priority: "Low",
      status: "Open",
      roles: [
        { id: "r8", name: "Greeter", count: 2, eligibility: "" },
        { id: "r9", name: "Setup", count: 2, eligibility: "" },
      ],
      excludedEventIds: [],
      interestedVolunteerIds: [],
    },
  ];
  org.assignments = [
    { id: "s1", eventId: "e1", roleId: "r1", volunteerId: "v2" },
    { id: "s2", eventId: "e1", roleId: "r2", volunteerId: "v1" },
    { id: "s3", eventId: "e1", roleId: "r3", volunteerId: "v3" },
    { id: "s4", eventId: "e2", roleId: "r4", volunteerId: "v5" },
  ];
  org.activity = [
    {
      id: "initial",
      text: "Sample organization loaded for your walkthrough.",
      at: now.toISOString(),
    },
  ];
  return { version: 2, organizations: [expandSchedulingDemo(org, onDay)] };
}
