import { test, expect } from "@playwright/test";

async function openDemo(page) {
  await page.goto("/#/demo");
  await page.getByRole("link", { name: /Open Ann Arbor/ }).click();
  await expect(
    page.getByRole("heading", { name: "Dashboard", exact: true }),
  ).toBeVisible();
}
async function createOrganization(page, name = "Test Community") {
  await page.goto("/#/demo");
  await page.getByRole("link", { name: "+ Create organization" }).click();
  await page.getByLabel("Organization name").fill(name);
  await page.getByLabel("Contact email").fill("coordinator@example.org");
  await page
    .getByRole("button", { name: "Create organization", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Dashboard", exact: true }),
  ).toBeVisible();
}

test("organization creation is isolated, persistent, and reset is confirmed", async ({
  page,
}) => {
  await createOrganization(page);
  await expect(
    page.getByRole("link", { name: /Volunteer profiles 0/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "No upcoming events" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Events", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "No events have been created yet" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByText("Test Community", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Switch organization" }).click();
  await page.getByRole("link", { name: /Open Ann Arbor/ }).click();
  await expect(
    page.getByRole("link", { name: /Volunteer profiles 16/ }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Reset Demo Data" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Keep current data" }).click();
  await expect(
    page.getByRole("heading", { name: "Dashboard", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Reset Demo Data" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Reset Demo Data" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Choose an organization" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: /Open Test Community/ }),
  ).toHaveCount(0);
});

test("event create, validation, edit, list, calendar, and dashboard share state", async ({
  page,
}) => {
  await createOrganization(page);
  await page.getByRole("link", { name: "+ Create event", exact: true }).click();
  await page.getByLabel("Event name").fill("Community Reading Day");
  const today = new Date();
  const date = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  await page.getByLabel(/^Date/).fill(date);
  await page.getByLabel("Location").fill("Public Library");
  await page.getByLabel("Role name").fill("Reader");
  await page.getByLabel("Positions required").fill("3");
  await page.getByRole("button", { name: "+ Add role" }).click();
  await page.getByLabel("Role name").nth(1).fill("Greeter");
  await page.getByLabel("Positions required").nth(1).fill("2");
  await page.getByLabel("End time").fill("08:00");
  await page.getByRole("button", { name: "Create event", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("End time must be later");
  await page.getByLabel("End time").fill("12:00");
  await page.getByRole("button", { name: "Create event", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Community Reading Day", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("5 positions remain unfilled.")).toBeVisible();
  await page.getByRole("link", { name: "Edit event", exact: true }).click();
  await page.getByLabel("Event name").fill("Community Reading Morning");
  await page.getByRole("button", { name: "Remove role 2" }).click();
  await page.getByRole("button", { name: "Save event", exact: true }).click();
  await expect(page.getByText("3 positions remain unfilled.")).toBeVisible();
  await page.getByRole("link", { name: "All events" }).click();
  await page
    .getByRole("button", { name: "Calendar view", exact: true })
    .click();
  await expect(
    page
      .locator(".calendar-event")
      .filter({ hasText: "Community Reading Morning" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Next month" }).click();
  await expect(page.getByText("0 matching events this month.")).toBeVisible();
  await page.getByRole("button", { name: "Today", exact: true }).click();
  await page
    .locator(".calendar-event")
    .filter({ hasText: "Community Reading Morning" })
    .click();
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(
    page.getByRole("link", { name: /Unfilled positions 3/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: /Upcoming events 1/ }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("link", { name: /Community Reading Morning/ }),
  ).toBeVisible();
});

test("multi-person accounts, profile editing and reassociation update all screens", async ({
  page,
}) => {
  await createOrganization(page);
  await page.getByRole("link", { name: "+ Add volunteers" }).click();
  await page.getByLabel("Account contact name").fill("Taylor Family");
  await page.getByLabel("Account email").fill("taylor@example.org");
  await page.getByLabel("Volunteer name").fill("Taylor Parent");
  await page.getByRole("button", { name: "+ Add another person" }).click();
  await page.getByLabel("Volunteer name").nth(1).fill("Taylor Child");
  await page
    .getByRole("button", { name: "Create account & profiles", exact: true })
    .click();
  await expect(
    page.getByText(
      "2 individual volunteer profiles are linked to this account.",
    ),
  ).toBeVisible();
  await expect(page.getByText("password", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Taylor Child", exact: true }).click();
  await page.getByRole("link", { name: "Edit profile", exact: true }).click();
  await page.getByLabel("Volunteer name").fill("Taylor Teen");
  await page.getByLabel("Preferred roles").fill("Greeter, Setup");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(
    page.getByRole("heading", { name: "Taylor Teen", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(
    page.getByRole("link", { name: /Volunteer profiles 2 1 account/ }),
  ).toBeVisible();
  await page.getByRole("link", { name: "+ Add volunteers" }).click();
  await page.getByLabel("Account contact name").fill("Morgan Account");
  await page.getByLabel("Account email").fill("morgan@example.org");
  await page.getByLabel("Volunteer name").fill("Morgan Volunteer");
  await page
    .getByRole("button", { name: "Create account & profiles", exact: true })
    .click();
  await page.getByRole("link", { name: "Volunteers", exact: true }).click();
  await page.getByRole("link", { name: "Taylor Teen", exact: true }).click();
  await page.getByRole("link", { name: "Edit profile", exact: true }).click();
  await page
    .getByLabel("Associated account")
    .selectOption({ label: "Morgan Account — morgan@example.org" });
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.getByRole("link", { name: "Morgan Account", exact: true }).click();
  await expect(
    page.getByText(
      "2 individual volunteer profiles are linked to this account.",
    ),
  ).toBeVisible();
  await page.getByRole("link", { name: "Edit account", exact: true }).click();
  await page.getByLabel("Account phone").fill("734-555-0199");
  await page.getByRole("button", { name: "Save account", exact: true }).click();
  await expect(page.getByText("734-555-0199", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "+ Add profile", exact: true }).click();
  await page.getByLabel("Volunteer name").fill("Morgan Second Volunteer");
  await page.getByRole("button", { name: "Add profile", exact: true }).click();
  await expect(
    page.getByText("Managed by Morgan Account", { exact: false }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Morgan Second Volunteer", exact: true }),
  ).toBeVisible();
});

test("manual exclusions are symmetric and seeded roles cannot lose assignments", async ({
  page,
}) => {
  await openDemo(page);
  await page.screenshot({
    path: "test-results/dashboard-desktop.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "Events", exact: true }).click();
  await page
    .getByRole("link", {
      name: "Edit Community Food Distribution",
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("button", { name: "Remove role 1" }),
  ).toBeDisabled();
  await page.getByRole("checkbox", { name: /Riverside Park Cleanup/ }).check();
  await page.getByRole("button", { name: "Save event", exact: true }).click();
  await page
    .locator("section")
    .filter({
      has: page.getByRole("heading", {
        name: "Manual event exclusions",
        exact: true,
      }),
    })
    .getByRole("link", { name: "Riverside Park Cleanup" })
    .click();
  await expect(
    page
      .locator("section")
      .filter({
        has: page.getByRole("heading", {
          name: "Manual event exclusions",
          exact: true,
        }),
      })
      .getByRole("link", { name: "Community Food Distribution" }),
  ).toBeVisible();
});

test("future navigation is clearly marked and mobile layout stays inside viewport", async ({
  page,
}) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.setViewportSize({ width: 390, height: 844 });
  await openDemo(page);
  const currentUrl = page.url();
  await page.getByRole("link", { name: "Skip to main content" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  expect(page.url()).toBe(currentUrl);
  for (const name of [
    "Notifications Coming Soon",
    "Reports Coming Soon",
    "Organization Settings Coming Soon",
    "Volunteer Portal Preview Coming Soon",
  ]) {
    await page.getByRole("link", { name, exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "Planned for a later iteration" }),
    ).toBeVisible();
  }
  await page.getByRole("link", { name: "Events", exact: true }).click();
  await page
    .getByRole("button", { name: "Calendar view", exact: true })
    .click();
  await expect(page.locator(".calendar-grid")).toBeVisible();
  await page.screenshot({
    path: "test-results/calendar-mobile.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.getByRole("link", { name: "Volunteers", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Volunteer Directory", exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "test-results/directory-mobile.png",
    fullPage: true,
  });
  await page.getByLabel("Search volunteers").fill("Emma");
  await expect(
    page.getByRole("link", { name: "Emma Smith", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "John Smith", exact: true }),
  ).toHaveCount(1); // Account link only
  expect(errors).toEqual([]);
});
