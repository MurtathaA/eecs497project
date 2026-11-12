import { test, expect } from "@playwright/test";

const storageKey = "eecs497-volunteer-desk-v1";
async function openSample(page) {
  await page.goto("/#/demo");
  await page.getByRole("link", { name: /Open Ann Arbor/ }).click();
  await expect(
    page.getByRole("heading", { name: "Dashboard", exact: true }),
  ).toBeVisible();
}
async function readOrg(page) {
  return page.evaluate(
    (key) => JSON.parse(localStorage.getItem(key)).organizations[0],
    storageKey,
  );
}
async function scheduling(page) {
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Scheduling", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Scheduling", exact: true }),
  ).toBeVisible();
}

test("approved group separation survives unrelated publication and reload, but not membership changes", async ({ page }) => {
  await openSample(page);
  await scheduling(page);
  const selectOnly = async (name) => {
    const boxes = page.getByRole("checkbox", { name: /^Include / });
    for (let i = 0; i < await boxes.count(); i++) await boxes.nth(i).uncheck();
    await page.getByRole("checkbox", { name: `Include ${name}`, exact: true }).check();
  };
  const publish = async () => {
    await page.getByRole("button", { name: "Approve and Publish Schedule", exact: true }).click();
    await page.getByRole("button", { name: "Confirm publication", exact: true }).click();
    await expect(page.locator(".publication-panel h2")).toHaveText("Published schedule");
  };
  await selectOnly("Community Food Distribution");
  await page.getByRole("button", { name: "Generate Schedule", exact: true }).click();
  await page.getByRole("button", { name: "Remove Emma Smith from Community Food Distribution", exact: true }).click();
  await page.getByRole("button", { name: "Confirm group override", exact: true }).click();
  // Draft approval must not affect the current published state.
  expect((await readOrg(page)).publishedOverrides).toEqual([]);
  await publish();
  const first = await readOrg(page);
  const assignments = first.assignments.filter((a) => a.eventId === "e1");
  expect(first.publishedOverrides).toHaveLength(1);

  await selectOnly("Riverside Park Cleanup");
  await page.getByRole("button", { name: "Generate Schedule", exact: true }).click();
  await page.getByRole("button", { name: "Generate preview", exact: true }).click();
  await publish();
  const second = await readOrg(page);
  expect(second.assignments.filter((a) => a.eventId === "e1")).toEqual(assignments);
  expect(second.publishedSchedule.eventIds).toEqual(["e2"]);
  expect(second.publishedSchedule.overrides).toEqual([]);
  expect(second.publishedOverrides).toEqual(first.publishedOverrides);
  await page.goto("/#/demo/org/community/events/e1");
  await expect(page.getByText("No blocking issues found in this event’s current assignments.")).toBeVisible();
  await page.reload();
  await expect(page.getByText("No blocking issues found in this event’s current assignments.")).toBeVisible();
  expect((await readOrg(page)).publishedOverrides).toEqual(first.publishedOverrides);
  await page.goto("/#/demo/org/community/volunteers/v1");
  await expect(page.getByText(/required group members are separated/)).toHaveCount(0);

  // Invalidate through the actual group editor, restore membership, and reload.
  for (const restore of [false, true]) {
    await page.goto("/#/demo/org/community/groups/g1/edit");
    await page.getByRole("checkbox", { name: /Emma Smith/ }).setChecked(restore);
    await page.getByRole("checkbox", { name: /Casey Bell/ }).setChecked(!restore);
    await page.getByRole("button", { name: "Save scheduling group", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Scheduling groups", exact: true })).toBeVisible();
    expect((await readOrg(page)).publishedOverrides).toEqual([]);
  }
  await page.reload();
  expect((await readOrg(page)).publishedOverrides).toEqual([]);
  await page.goto("/#/demo/org/community/events/e1");
  await expect(page.getByText(/required group members are separated/)).toBeVisible();
});

test("availability, groups, simulated review, manual changes, override, publication and persistence", async ({
  page,
}) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await openSample(page);
  const firstEvent = (await readOrg(page)).events.find((e) => e.id === "e1");
  await page.goto("/#/demo/org/community/volunteers/v6");
  await page
    .getByRole("link", { name: "Edit availability", exact: true })
    .click();
  await page.getByRole("button", { name: "+ Add weekly interval" }).click();
  await page
    .getByLabel("Day of week")
    .selectOption(String(new Date(`${firstEvent.date}T12:00:00`).getDay()));
  await page.getByLabel("Start time", { exact: false }).fill("08:00");
  await page.getByLabel("End time", { exact: false }).fill("20:00");
  await page.getByRole("button", { name: "+ Add date exception" }).click();
  await page.getByLabel("Exception date").fill(firstEvent.date);
  await page.getByLabel("Availability on this date").selectOption("available");
  await page.getByLabel("Start time").nth(1).fill("08:00");
  await page.getByLabel("End time").nth(1).fill("20:00");
  await page
    .getByRole("button", { name: "Save availability", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Sam Rivera", exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/1 date exceptions/)).toBeVisible();
  await page.goto("/#/demo/org/community/groups");
  await page
    .getByRole("link", { name: "+ Create scheduling group", exact: true })
    .click();
  await page.getByLabel("Group name").fill("Sam and Casey");
  await page.getByRole("checkbox", { name: /Sam Rivera/ }).check();
  await page.getByRole("checkbox", { name: /Casey Bell/ }).check();
  await expect(
    page.getByRole("checkbox", { name: /John Smith/ }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Save scheduling group" }).click();
  await expect(
    page.getByRole("heading", { name: "Sam and Casey", exact: true }),
  ).toBeVisible();
  await scheduling(page);
  await expect(
    page.getByRole("checkbox", { name: /Include Winter Coat Drive/ }),
  ).toHaveCount(0);
  await expect(
    page.getByText(/Overlaps with Community Garden Morning/),
  ).toBeVisible();
  const baseline = (await readOrg(page)).assignments;
  await page
    .getByRole("button", { name: "Generate Schedule", exact: true })
    .click();
  await expect(
    page.getByRole("heading", {
      name: "Simulated Scheduling Preview",
      exact: true,
    }),
  ).toBeVisible();
  expect((await readOrg(page)).assignments).toEqual(baseline);
  await page.locator(".schedule-metrics").scrollIntoViewIfNeeded();
  await page.screenshot({ path: "test-results/scheduling-desktop.png" });
  const clinic = page.locator("#schedule-event-e6");
  await clinic.locator("summary").click();
  await expect(
    clinic.getByText("2 unfilled positions", { exact: true }),
  ).toBeVisible();
  await clinic
    .getByRole("button", {
      name: "Assign Health professional at Evening Wellness Clinic",
    })
    .click();
  await expect(page.getByText(/No valid candidate is available/)).toBeVisible();
  await expect(
    page
      .getByRole("cell", {
        name: /Missing qualifications: clinical-credential/,
      })
      .first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close candidate review" }).click();
  await page
    .getByRole("button", {
      name: "Remove Maya Patel from Community Food Distribution",
    })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Remove assignment", exact: true })
    .click();
  await page
    .getByRole("button", {
      name: "Assign Event leader at Community Food Distribution",
    })
    .click();
  await page
    .getByRole("button", { name: "Assign Maya Patel", exact: true })
    .click();
  await page
    .getByRole("button", {
      name: "Remove Emma Smith from Community Food Distribution",
    })
    .click();
  await expect(
    page.getByRole("dialog", {
      name: "Separate required-together group members?",
    }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Confirm group override", exact: true })
    .click();
  await expect(
    page.getByText(
      "Confirmed group override: John & Emma — Required Together",
      { exact: true },
    ),
  ).toBeVisible();
  await page.getByRole("button", { name: "By volunteer", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Volunteer workload in this preview" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Approve and Publish Schedule", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "positions remain unfilled",
  );
  await page
    .getByRole("button", { name: "Confirm publication", exact: true })
    .click();
  await expect(page.locator(".publication-panel h2")).toHaveText(
    "Published schedule",
  );
  const published = await readOrg(page);
  expect(published.schedule.overrides.length).toBeGreaterThan(0);
  expect(
    published.assignments.some(
      (a) => a.eventId === "e1" && a.volunteerId === "v2",
    ),
  ).toBe(false);
  const count = published.assignments.filter((a) => a.eventId === "e1").length;
  await page.goto("/#/demo/org/community/events/e1");
  await expect(page.locator(".coverage-large")).toContainText(`${count} / 6`);
  await expect(
    page.getByRole("heading", { name: "Assigned volunteers", exact: true }),
  ).toBeVisible();
  await page.goto("/#/demo/org/community/volunteers/v1");
  await expect(
    page.getByRole("link", {
      name: "Community Food Distribution",
      exact: true,
    }),
  ).toBeVisible();
  await page.reload();
  expect((await readOrg(page)).assignments).toEqual(published.assignments);
  await scheduling(page);
  await expect(page.locator(".publication-panel h2")).toHaveText(
    "Published schedule",
  );
  await page
    .getByRole("button", { name: "Generate Schedule", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Generate preview", exact: true })
    .click();
  expect((await readOrg(page)).assignments).toEqual(published.assignments);
  await expect(
    page.getByText("A published schedule remains active.", { exact: true }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("Priority 1 local data migrates without reseeding or dropping user records", async ({
  page,
}) => {
  const legacy = {
    version: 1,
    organizations: [
      {
        id: "legacy",
        name: "Legacy Community",
        email: "legacy@example.org",
        description: "Existing user workspace",
        location: "Ann Arbor",
        accounts: [
          {
            id: "user-account",
            name: "Legacy Contact",
            email: "contact@example.org",
            phone: "",
            source: "Coordinator-created (demo)",
          },
        ],
        volunteers: [
          {
            id: "user-person",
            accountId: "user-account",
            name: "Legacy Person",
            email: "",
            phone: "",
            status: "Active",
            preferredRoles: ["Greeter"],
            availabilitySummary: "Weekends only",
          },
        ],
        events: [
          {
            id: "user-event",
            name: "User-created event",
            date: "2099-06-01",
            startTime: "09:00",
            endTime: "12:00",
            location: "Library",
            priority: "High",
            status: "Open",
            description: "Do not replace me",
            roles: [
              { id: "user-role", name: "Greeter", count: 1, eligibility: "" },
            ],
            excludedEventIds: [],
            interestedVolunteerIds: [],
          },
        ],
        assignments: [
          {
            id: "user-assignment",
            eventId: "user-event",
            roleId: "user-role",
            volunteerId: "user-person",
          },
        ],
        activity: [],
      },
    ],
  };
  await page.addInitScript(
    ({ key, data }) => {
      if (!localStorage.getItem(key))
        localStorage.setItem(key, JSON.stringify(data));
    },
    { key: storageKey, data: legacy },
  );
  await page.goto("/#/demo");
  await page
    .getByRole("link", { name: "Open Legacy Community", exact: false })
    .click();
  const org = await readOrg(page);
  expect(org.id).toBe("legacy");
  expect(org.events).toHaveLength(1);
  expect(org.volunteers).toHaveLength(1);
  expect(org.assignments).toEqual(legacy.organizations[0].assignments);
  expect(org.volunteers[0].availabilitySummary).toBe("Weekends only");
  expect(org.volunteers[0].availability.weekly).toEqual([]);
  expect(
    await page.evaluate(
      (key) => JSON.parse(localStorage.getItem(`${key}-backup-v1`)),
      storageKey,
    ),
  ).toEqual(legacy);
  await scheduling(page);
  await page
    .getByRole("button", { name: "Generate Schedule", exact: true })
    .click();
  expect((await readOrg(page)).schedule.assignments).toEqual([]);
  expect((await readOrg(page)).assignments).toEqual(
    legacy.organizations[0].assignments,
  );
  await page
    .getByRole("button", { name: "Assign Greeter at User-created event" })
    .click();
  await expect(
    page
      .getByRole("cell", { name: "Availability not provided", exact: false })
      .first(),
  ).toBeVisible();
  await page.reload();
  expect((await readOrg(page)).events[0].id).toBe("user-event");
});

test("profile changes mark a draft for review and group deletion keeps the people", async ({
  page,
}) => {
  await openSample(page);
  await scheduling(page);
  await page
    .getByRole("button", { name: "Generate Schedule", exact: true })
    .click();
  await page.goto("/#/demo/org/community/volunteers/v3/edit");
  await page.getByLabel("Qualification tags").fill("event-lead, food-safety");
  await page.getByRole("button", { name: "Save profile", exact: true }).click();
  await scheduling(page);
  await expect(
    page.getByText("Needs review / regeneration.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", {
      name: "Approve and Publish Schedule",
      exact: true,
    }),
  ).toBeDisabled();
  const count = (await readOrg(page)).volunteers.length;
  await page.goto("/#/demo/org/community/groups");
  await page.getByRole("button", { name: "Remove group", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Remove group", exact: true })
    .click();
  expect((await readOrg(page)).volunteers).toHaveLength(count);
  await expect(
    page.getByRole("heading", { name: "No scheduling groups yet" }),
  ).toBeVisible();
});

test("scheduling configuration, preview and candidate review fit a mobile viewport", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openSample(page);
  await scheduling(page);
  await page
    .getByRole("button", { name: "Generate Schedule", exact: true })
    .click();
  await expect(
    page.getByRole("heading", {
      name: "Simulated Scheduling Preview",
      exact: true,
    }),
  ).toBeVisible();
  await page
    .getByRole("button", {
      name: "Replace Emma Smith at Community Food Distribution",
    })
    .click();
  await expect(
    page.getByRole("heading", { name: /Replace Greeter/ }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "test-results/scheduling-mobile.png",
    fullPage: false,
  });
});

test("unreadable browser data is preserved until an explicit confirmed reset", async ({
  page,
}) => {
  await page.addInitScript((key) => {
    if (!localStorage.getItem(key))
      localStorage.setItem(key, "unreadable existing entry");
  }, storageKey);
  await page.goto("/#/demo");
  await expect(page.getByRole("alert")).toContainText(
    "The original entry is preserved",
  );
  expect(
    await page.evaluate((key) => localStorage.getItem(key), storageKey),
  ).toBe("unreadable existing entry");
  await page
    .getByRole("button", { name: "Reset Demo Data", exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Reset Demo Data", exact: true })
    .click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect((await readOrg(page)).volunteers).toHaveLength(16);
});
