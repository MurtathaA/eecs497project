// Used only for fresh initialization and an explicit Reset Demo Data.
export function expandSchedulingDemo(org, onDay) {
  const names = [
    "Omar Brooks",
    "Lena Brooks",
    "Grace Park",
    "Noah Davis",
    "Avery Kim",
    "Jordan Lee",
    "Robin Green",
    "Jamie Morgan",
    "Casey Bell",
  ];
  names.forEach((name, index) => {
    const id = `v${index + 8}`;
    const accountId = `a${index < 2 ? 7 : index + 6}`;
    if (!org.accounts.some((a) => a.id === accountId))
      org.accounts.push({
        id: accountId,
        name,
        email: `volunteer${index + 8}@example.org`,
        phone: "",
        source: "Sample account",
      });
    org.volunteers.push({
      id,
      accountId,
      name,
      email: "",
      phone: "",
      status: "Active",
      preferredRoles:
        index % 2 ? ["Greeter", "Setup"] : ["Food preparation", "Cleanup crew"],
      availabilitySummary: "Structured sample availability",
    });
  });
  org.volunteers = org.volunteers.map((v, index) => ({
    ...v,
    availability: {
      weekly:
        v.id === "v6"
          ? []
          : Array.from({ length: 7 }, (_, day) => ({
              id: `${v.id}-day-${day}`,
              day,
              startTime: "08:00",
              endTime: v.id === "v4" ? "12:00" : "20:00",
            })),
      exceptions:
        v.id === "v10"
          ? [
              {
                id: "exception-v10",
                date: onDay(2),
                unavailable: true,
                intervals: [],
              },
            ]
          : [],
    },
    qualifications: ["v1", "v4", "v8", "v12"].includes(v.id)
      ? ["food-safety"]
      : ["v3", "v11"].includes(v.id)
        ? ["event-lead"]
        : [],
  }));
  org.events = org.events.map((event) => ({
    ...event,
    roles: event.roles.map((role) => ({
      ...role,
      requiredQualifications:
        role.id === "r2"
          ? ["food-safety"]
          : role.id === "r3"
            ? ["event-lead"]
            : [],
    })),
  }));
  const event = (id, name, offset, startTime, endTime, priority, roles) => ({
    id,
    name,
    description: "Fictional demonstration event for scheduling review.",
    date: onDay(offset),
    startTime,
    endTime,
    location: "Ann Arbor Community Center",
    priority,
    status: "Open",
    roles,
    excludedEventIds: [],
    interestedVolunteerIds: [],
  });
  org.events.push(
    event("e5", "Community Garden Morning", 2, "10:00", "13:00", "High", [
      {
        id: "r10",
        name: "Greeter",
        count: 3,
        eligibility: "",
        requiredQualifications: [],
      },
      {
        id: "r11",
        name: "Setup",
        count: 2,
        eligibility: "",
        requiredQualifications: [],
      },
    ]),
    event("e6", "Evening Wellness Clinic", 2, "17:00", "19:00", "Medium", [
      {
        id: "r12",
        name: "Health professional",
        count: 2,
        eligibility: "Current clinical credential",
        requiredQualifications: ["clinical-credential"],
      },
      {
        id: "r13",
        name: "Greeter",
        count: 2,
        eligibility: "",
        requiredQualifications: [],
      },
    ]),
    event("e7", "Neighborhood Supply Sort", 7, "09:00", "12:00", "Low", [
      {
        id: "r14",
        name: "Sorting crew",
        count: 6,
        eligibility: "",
        requiredQualifications: [],
      },
    ]),
    event("e8", "Community Breakfast", 12, "08:00", "11:00", "Medium", [
      {
        id: "r15",
        name: "Event leader",
        count: 1,
        eligibility: "Event leadership orientation",
        requiredQualifications: ["event-lead"],
      },
      {
        id: "r16",
        name: "Greeter",
        count: 3,
        eligibility: "",
        requiredQualifications: [],
      },
    ]),
  );
  org.events.find((e) => e.id === "e1").excludedEventIds = ["e6"];
  org.events.find((e) => e.id === "e6").excludedEventIds = ["e1"];
  org.schedulingGroups = [
    {
      id: "g1",
      name: "John & Emma — Required Together",
      memberVolunteerIds: ["v1", "v2"],
      rule: "required-together",
    },
  ];
  org.assignments.push(
    { id: "s5", eventId: "e4", roleId: "r8", volunteerId: "v3" },
    { id: "s6", eventId: "e8", roleId: "r15", volunteerId: "v3" },
  );
  return org;
}
