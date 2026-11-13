import { test, expect } from '@playwright/test';

test.use({ timezoneId: 'Asia/Tokyo' });
async function login(page, email = 'events-user@example.invalid') {
  await page.goto('/#/login');
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill(email);
  await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your organizations' })).toBeVisible();
}
async function fillEvent(page, name) {
  await page.getByLabel(/^Event name/).fill(name);
  await page.getByLabel(/^Event date/).fill('2027-07-15');
  await page.getByLabel(/^Start time/).fill('09:30');
  await page.getByLabel(/^End time/).fill('12:30');
  await page.getByLabel(/^Location/).fill('Community Hall');
  await page.getByLabel(/^Role 1 name/).fill('Preparation');
  await page.getByLabel(/^Role 1 required count/).fill('3');
}

test('real event/roles, local time persistence, filters, explicit role removal and cancellation', async ({ page, browser, baseURL }) => {
  await login(page);
  await page.getByRole('link', { name: 'Open workspace' }).click();
  await page.getByRole('link', { name: 'Events', exact: true }).click();
  await page.getByRole('link', { name: 'Create event', exact: true }).click();
  await expect(page.getByText(/All dates and times are local to America\/New_York/)).toBeVisible();
  await fillEvent(page, 'Managed Community Dinner');
  await page.getByLabel('Event status', { exact: true }).selectOption('open');
  await page.getByLabel('Priority', { exact: true }).selectOption('high');
  await page.getByRole('button', { name: 'Add staffing role' }).click();
  await page.getByLabel(/^Role 2 name/).fill('Serving');
  await page.getByLabel(/^Role 2 required count/).fill('4');
  await page.getByLabel(/^End time/).fill('08:00');
  await page.getByRole('button', { name: 'Save event', exact: true }).click();
  await expect(page.getByText(/End must follow start on the same local date/)).toBeVisible();
  await page.getByLabel(/^End time/).fill('12:30');
  await page.getByRole('button', { name: 'Save event', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Managed Community Dinner', exact: true })).toBeVisible();
  const id = page.url().split('/').at(-1);
  await page.reload();
  await expect(page.getByText(/2027-07-15.*09:30:00.*12:30:00.*America\/New_York/)).toBeVisible();
  await expect(page.getByText('Preparation', { exact: true })).toBeVisible();
  await expect(page.getByText('Serving', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Edit event', exact: true }).click();
  await page.getByLabel(/^Event name/).fill('Updated Managed Dinner');
  await page.getByLabel(/^Role 1 required count/).fill('5');
  await page.getByRole('button', { name: 'Add staffing role' }).click();
  await page.getByLabel(/^Role 3 name/).fill('Cleanup');
  await page.getByLabel(/^Role 3 required count/).fill('2');
  await page.getByRole('button', { name: 'Remove role 2', exact: true }).click();
  await page.getByRole('button', { name: 'Remove staffing role', exact: true }).click();
  await page.getByRole('button', { name: 'Save event', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Updated Managed Dinner', exact: true })).toBeVisible();
  await expect(page.getByText('Cleanup', { exact: true })).toBeVisible();
  await expect(page.getByText('Serving', { exact: true })).toHaveCount(0);
  await page.getByRole('link', { name: 'Edit event', exact: true }).click();
  await page.getByLabel('Event status', { exact: true }).selectOption('cancelled');
  await page.getByRole('button', { name: 'Save event', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Cancel this event?');
  await page.getByRole('button', { name: 'Keep current data', exact: true }).click();
  expect(await page.evaluate(async (eventId) => (await (await fetch(`/api/organizations/events-org/events/${eventId}`)).json()).event.status, id)).toBe('open');
  await page.getByRole('button', { name: 'Save event', exact: true }).click();
  await page.getByRole('button', { name: 'Confirm event cancellation', exact: true }).click();
  await expect(page.getByText('cancelled', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText('cancelled', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Back to events', exact: true }).click();
  await page.getByLabel('Search events').fill('updated managed');
  await page.getByLabel('Event status', { exact: true }).selectOption('cancelled');
  await page.getByLabel('Priority', { exact: true }).selectOption('high');
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Updated Managed Dinner', exact: true })).toBeVisible();
  await page.getByLabel('Date period').selectOption('upcoming');
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click();
  await expect(page.getByText('No events found.', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
  const context = await browser.newContext({ baseURL });
  try {
    const other = await context.newPage();
    await login(other, 'race-a@example.invalid');
    expect(await other.evaluate(async (eventId) => (await fetch(`/api/organizations/events-org/events/${eventId}`)).status, id)).toBe(404);
  } finally { await context.close(); }
});

test('stale staffing edits preserve drafts without overwriting the winner', async ({ browser, baseURL }) => {
  const a = await browser.newContext({ baseURL }), b = await browser.newContext({ baseURL });
  try {
    const first = await a.newPage(), second = await b.newPage();
    await login(first); await login(second, 'events-peer@example.invalid');
    await first.goto('/#/organizations/events-org/events/new');
    await fillEvent(first, 'Concurrent Event');
    await first.getByRole('button', { name: 'Save event', exact: true }).click();
    await expect(first.getByRole('heading', { name: 'Concurrent Event', exact: true })).toBeVisible();
    const edit = first.url() + '/edit';
    await first.goto(edit); await second.goto(edit);
    await expect(first.getByLabel(/^Role 1 required count/)).toHaveValue('3');
    await expect(second.getByLabel(/^Role 1 required count/)).toHaveValue('3');
    await first.getByLabel(/^Role 1 required count/).fill('6');
    await second.getByLabel(/^Role 1 required count/).fill('8');
    await first.getByRole('button', { name: 'Save event', exact: true }).click();
    await expect(first.getByRole('heading', { name: 'Concurrent Event', exact: true })).toBeVisible();
    await second.getByRole('button', { name: 'Save event', exact: true }).click();
    await expect(second.getByRole('alert')).toContainText('Another coordinator');
    await expect(second.getByLabel(/^Role 1 required count/)).toHaveValue('8');
    await second.getByRole('button', { name: 'Reload latest event' }).click();
    await expect(second.getByLabel(/^Role 1 required count/)).toHaveValue('6');
    await second.getByText('View previous unsaved draft', { exact: true }).click();
    await expect(second.getByText('Preparation: 8 required', { exact: false })).toBeVisible();
  } finally { await a.close(); await b.close(); }
});

test('volunteer event browsing and editing remain deferred', async ({ page }) => {
  await login(page, 'browser-volunteer@example.invalid');
  await page.goto('/#/organizations/browser-org/events');
  await expect(page.getByRole('alert')).toContainText('Only active coordinators');
  expect(await page.evaluate(async () => (await fetch('/api/organizations/browser-org/events')).status)).toBe(403);
});
