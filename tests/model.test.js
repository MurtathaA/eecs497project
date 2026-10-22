import { test } from "node:test";
import assert from "node:assert/strict";
import {
  createDemoData,
  dateKey,
  emptyOrganization,
  requiredCount,
  saveEvent,
  statistics,
  upcomingEvents,
  validateEvent,
} from "../src/state/model.js";

const now = new Date(2026, 9, 22, 12);
const demo = () => createDemoData(now).organizations[0];

test("dashboard totals derive from individual profiles, accounts, and event assignments", () => {
  const org = demo();
  assert.deepEqual(statistics(org, "2026-10-22"), {
    volunteers: 16,
    accounts: 14,
    events: 8,
    openPositions: 33,
  });
  assert.equal(requiredCount(org.events[0]), 6);
  assert.equal(org.volunteers.filter((v) => v.accountId === "a1").length, 2);
  assert.equal(dateKey(now), "2026-10-22");
});

test("new organizations begin empty and independent of sample data", () => {
  const org = emptyOrganization({ name: "New org", email: "new@example.org" });
  org.events.push({ id: "test" });
  assert.equal(demo().events.length, 8);
  assert.equal(org.volunteers.length, 0);
  assert.equal(org.accounts.length, 0);
});

test("saving exclusions adds and removes both sides without changing the input", () => {
  const org = demo();
  const updated = saveEvent(org, {
    ...org.events[0],
    excludedEventIds: ["e2"],
  });
  assert.deepEqual(updated.events[1].excludedEventIds, ["e1"]);
  assert.deepEqual(org.events[1].excludedEventIds, []);
  const removed = saveEvent(updated, {
    ...updated.events[1],
    excludedEventIds: [],
  });
  assert.deepEqual(removed.events[0].excludedEventIds, []);
  const added = saveEvent(org, {
    ...org.events[2],
    id: "new",
    excludedEventIds: ["e1"],
  });
  assert.deepEqual(added.events[0].excludedEventIds, ["e6", "new"]);
  assert.equal(added.events.length, 9);
});

test("event validation protects role counts and read-only assignments", () => {
  const org = demo();
  const event = structuredClone(org.events[0]);
  assert.equal(validateEvent(event, org), "");
  assert.match(
    validateEvent({ ...event, endTime: event.startTime }, org),
    /later/,
  );
  assert.match(validateEvent({ ...event, roles: [] }, org), /at least one/);
  assert.match(
    validateEvent(
      { ...event, roles: [{ ...event.roles[0], count: 1.5 }] },
      org,
    ),
    /whole number/,
  );
  assert.match(
    validateEvent(
      {
        ...event,
        roles: [
          { ...event.roles[0] },
          { ...event.roles[1], name: " GREETER " },
        ],
      },
      org,
    ),
    /different name/,
  );
  assert.match(
    validateEvent({ ...event, roles: event.roles.slice(1) }, org),
    /cannot be removed/,
  );
});

test("cancelled and past events do not inflate upcoming counts", () => {
  const org = demo();
  org.events[0].status = "Cancelled";
  org.events[1].date = "2026-10-21";
  assert.equal(upcomingEvents(org, "2026-10-22").length, 6);
  assert.equal(statistics(org, "2026-10-22").openPositions, 26);
});
