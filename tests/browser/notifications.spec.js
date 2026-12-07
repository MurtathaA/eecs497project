import { randomBytes } from 'node:crypto';
import { test, expect } from '@playwright/test';

async function request(page, path, method = 'GET', body) {
  return page.evaluate(async ({ path, method, body }) => {
    const headers = { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() };
    if (method !== 'GET') headers['X-CSRFToken'] = (await (await fetch('/api/auth/csrf')).json()).csrf_token;
    const response = await fetch(path, { method, headers, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    const result = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(`${response.status}: ${JSON.stringify(result)}`);
    return result;
  }, { path, method, body });
}

async function setup(page) {
  const password = randomBytes(24).toString('hex'), email = `notify-${randomBytes(10).toString('hex')}@example.invalid`;
  await page.goto('/#/register');
  await page.getByLabel(/^Name/).fill('Notification Owner');
  await page.getByLabel(/^Email/).fill(email);
  await page.getByLabel(/^Password/).fill(password);
  await page.getByLabel(/^Confirm password/).fill(password);
  await page.getByRole('button', { name: 'Create Account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Welcome to Volunteer Desk' })).toBeVisible();
  const { organization } = await request(page, '/api/organizations', 'POST', { name: 'Notification Community', timezone: 'UTC' });
  const api = `/api/organizations/${organization.id}`, base = `/organizations/${organization.id}`;
  await page.goto(`/#${base}/notifications`);
  await expect(page.getByRole('heading', { name: 'Notifications', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'No notifications to show' })).toBeVisible();
  return { api, base, email, password };
}

async function person(page, api, name, extra = {}) {
  return (await request(page, `${api}/volunteers`, 'POST', { name, email: `${randomBytes(8).toString('hex')}@example.invalid`, ...extra })).volunteer;
}

async function available(page, api, volunteer) {
  return request(page, `${api}/volunteers/${volunteer.id}/availability`, 'PATCH', { revision: volunteer.revision,
    weekly: Array.from({ length: 7 }, (_, weekday) => ({ weekday, intervals: [{ start_time: '08:00', end_time: '18:00' }] })), exceptions: [] });
}

async function preview(page) {
  await page.getByRole('button', { name: 'Preview personalized messages', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Review before sending' })).toBeVisible();
  return page.getByRole('region', { name: 'Notification preview' });
}

async function authorize(page) {
  await page.getByRole('checkbox', { name: /I have reviewed the recipients/ }).check();
  await page.getByRole('button', { name: 'Confirm and send notification', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('Simulation never sends real messages');
  await dialog.getByRole('button', { name: 'Authorize delivery', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Back to history', exact: true })).toBeVisible();
}

test('new owner adds contact preferences, previews both channels, sends simulations and retains history after login', async ({ page }) => {
  const { api, base, email, password } = await setup(page);
  await page.goto(`/#${base}/volunteers/new`);
  await page.getByLabel(/^Name/).fill('Ready Volunteer');
  await page.getByLabel(/^Email/).fill('ready@example.invalid');
  await page.getByLabel(/^Phone/).fill('+15550100100');
  await page.getByLabel('This volunteer has agreed to receive SMS notifications').check();
  await page.getByRole('button', { name: 'Save volunteer', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Ready Volunteer', exact: true })).toBeVisible();
  await person(page, api, 'Needs Contact', { email: null });
  await page.goto(`/#${base}/notifications?compose=1`);
  await page.getByLabel(/^Subject(?:\s+\*)?$/).fill('Greeting {volunteer_name}');
  await page.getByLabel(/^Message(?:\s+\*)?$/).fill('Hello {volunteer_name}. <script>window.notificationInjection=true</script>');
  await page.getByLabel('All active volunteers').check();
  await page.getByRole('checkbox', { name: /SMS ·/ }).check();
  const reviewed = await preview(page);
  await expect(reviewed).toContainText('2 selected volunteers · 4 channel deliveries · 2 blocked');
  await expect(reviewed).toContainText('Hello Ready Volunteer. <script>');
  expect(await page.evaluate(() => window.notificationInjection)).toBeUndefined();
  await authorize(page);
  if (await page.getByRole('button', { name: /Continue pending deliveries/ }).isVisible()) {
    await page.getByRole('button', { name: /Continue pending deliveries/ }).click();
    await expect(page.getByRole('button', { name: /Continue pending deliveries/ })).toHaveCount(0);
  }
  await expect(page.getByText(/Custom Announcement · Partially failed/)).toBeVisible();
  const delivery = page.locator('details').filter({ has: page.locator('summary').filter({ hasText: 'Ready Volunteer · email' }) });
  await delivery.locator('summary').click();
  await expect(delivery).toContainText('Simulated only. No email or SMS was sent.');
  await expect(delivery).toContainText('Delivery attempts (1)');
  await page.reload();
  await expect(page.getByText(/Custom Announcement · Partially failed/)).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await page.goto('/#/login');
  await page.getByLabel(/^Email/).fill(email);
  await page.getByLabel(/^Password/).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.goto(`/#${base}/notifications`);
  await page.getByLabel('Delivery status', { exact: true }).selectOption('partially_failed');
  await expect(page.getByRole('link', { name: 'Greeting {volunteer_name}', exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Notification summary' })).toContainText('Simulated notifications1');
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});

test('template customization, duplication, deletion and organization settings persist', async ({ page }) => {
  const { base } = await setup(page);
  await page.getByRole('link', { name: 'Message Templates', exact: true }).click();
  await page.getByRole('button', { name: 'Create message template', exact: true }).click();
  await page.getByLabel(/^Template name(?:\s+\*)?$/).fill('Community greeting');
  await page.getByLabel(/^Template subject(?:\s+\*)?$/).fill('Hello {volunteer_name}');
  await page.getByLabel(/^Template message(?:\s+\*)?$/).fill('A message from {organization_name}');
  await page.getByRole('button', { name: 'Save template', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Community greeting', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Duplicate Community greeting', exact: true }).click();
  await page.getByRole('button', { name: 'Save template', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Community greeting copy', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Delete Community greeting copy', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete template', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Community greeting copy', exact: true })).toHaveCount(0);
  await page.getByRole('link', { name: 'Notification Settings', exact: true }).click();
  await page.getByLabel('Default communication channel').selectOption('both');
  await page.getByLabel('Offer notifications for changed published assignments').uncheck();
  await page.getByLabel('Custom Announcement default template').selectOption({ label: 'Community greeting' });
  await page.getByRole('button', { name: 'Save notification settings', exact: true }).click();
  await expect(page.getByText('Notification settings saved.', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Default communication channel')).toHaveValue('both');
  await expect(page.getByLabel('Offer notifications for changed published assignments')).not.toBeChecked();
  await page.goto(`/#${base}/notifications?compose=1`);
  await expect(page.getByLabel(/^Subject(?:\s+\*)?$/)).toHaveValue('Hello {volunteer_name}');
  await expect(page.getByRole('checkbox', { name: /SMS ·/ })).toBeChecked();
});

test('draft editing, deletion, invalid placeholders and mobile accessibility', async ({ page }) => {
  const { api, base } = await setup(page);
  await person(page, api, 'No Contact', { email: null });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/#${base}/notifications?compose=1`);
  await page.getByLabel('All active volunteers').check();
  await page.getByLabel(/^Message(?:\s+\*)?$/).fill('Hello {unsupported}');
  await page.getByRole('button', { name: 'Preview personalized messages', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Use only the listed placeholders');
  await expect(page.getByRole('alert')).toBeFocused();
  await page.getByLabel(/^Message(?:\s+\*)?$/).fill('Hello {volunteer_name}');
  const reviewed = await preview(page);
  await expect(reviewed).toContainText('1 selected volunteers · 1 channel deliveries · 1 blocked');
  await expect(page.getByRole('button', { name: 'Confirm and send notification', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await page.getByRole('link', { name: 'Edit and preview draft', exact: true }).click();
  await page.getByLabel(/^Subject(?:\s+\*)?$/).fill('Edited unsent message');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Edited unsent message', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Delete unsent draft', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete draft', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'No notifications to show' })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('notifications-mobile.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('publication, changes, cancellation, reminders and replacement requests use real saved workflow data', async ({ page }) => {
  const { api, base } = await setup(page);
  const first = await person(page, api, 'First Assigned'), second = await person(page, api, 'Second Assigned');
  await available(page, api, first); await available(page, api, second);
  await request(page, `${api}/groups`, 'POST', { name: 'Travel together', member_ids: [first.id, second.id] });
  const { event } = await request(page, `${api}/events`, 'POST', { name: 'Notification Dinner', date: '2099-07-15', start_time: '09:00', end_time: '12:00', location: 'Community Hall', status: 'open', roles: [{ name: 'Serving', required_count: 3 }] });
  await page.goto(`/#${base}/scheduling`);
  await page.getByLabel(/Notification Dinner ·/).check();
  await page.getByRole('button', { name: 'Generate proposed schedule', exact: true }).click();
  await page.getByLabel('I approve this proposed schedule and its unfilled positions').check();
  await page.getByRole('button', { name: 'Publish approved schedule', exact: true }).click();
  await page.getByRole('link', { name: 'Review assignment confirmations', exact: true }).click();
  const confirmations = await preview(page);
  await expect(confirmations).toContainText('2 selected volunteers');
  await expect(confirmations).toContainText('You are assigned to Serving');
  await authorize(page);
  await expect(page.getByText(/Assignment Confirmation · Simulated/)).toBeVisible();
  await page.goto(`/#${base}/events/${event.id}`);
  await page.getByRole('link', { name: 'Send event reminders', exact: true }).click();
  await expect(await preview(page)).toContainText('2 selected volunteers');
  const spare = await person(page, api, 'Eligible Replacement'); await available(page, api, spare);
  await page.goto(`/#${base}/events/${event.id}`);
  await page.getByRole('link', { name: 'Contact eligible replacements for Serving', exact: true }).click();
  const replacements = await preview(page);
  await expect(replacements).toContainText('1 selected volunteers');
  await expect(replacements).toContainText('Eligible Replacement');
  await expect(replacements).toContainText('This request is not an assignment');
  const { draft } = await request(page, `${api}/scheduling/drafts`, 'POST', { event_ids: [event.id] });
  const changed = await request(page, `${api}/scheduling/drafts/${draft.id}`, 'PATCH', { revision: draft.revision, assignments: [first, spare].map(v => ({ event_id: event.id, role_id: event.roles[0].id, volunteer_id: v.id })), acknowledge_groups: true, reason: 'Coordinator approved separate transport' });
  await request(page, `${api}/scheduling/drafts/${draft.id}/publish`, 'POST', { revision: changed.draft.revision, approve: true });
  await page.goto(`/#${base}/scheduling?draft=${draft.id}`);
  await page.getByRole('link', { name: 'Review schedule change notification', exact: true }).click();
  const changes = await preview(page);
  await expect(changes).toContainText('2 selected volunteers');
  await expect(changes.locator('summary').filter({ hasText: 'First Assigned' })).toHaveCount(0);
  await expect(changes).toContainText('No current assignment');
  await page.goto(`/#${base}/events/${event.id}/edit`);
  await page.getByLabel('Event status', { exact: true }).selectOption('cancelled');
  await page.getByRole('button', { name: 'Save event', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Confirm event cancellation', exact: true }).click();
  await page.getByRole('link', { name: 'Review cancellation notification', exact: true }).click();
  const cancelled = await preview(page);
  await expect(cancelled).toContainText('2 selected volunteers');
  await expect(cancelled).toContainText('has been cancelled');
  await authorize(page);
  expect((await request(page, `${api}/scheduling/published`)).assignments).toHaveLength(0);
  const history = await request(page, `${api}/notifications`);
  expect(history.notifications).toHaveLength(2);
  expect(history.notifications.every(n => n.status === 'simulated')).toBe(true);
});

test('independent new owners cannot see or modify another organization’s communications', async ({ page, browser, baseURL }) => {
  const first = await setup(page);
  await person(page, first.api, 'Private Recipient');
  await page.goto(`/#${first.base}/notifications?compose=1`);
  await page.getByLabel('All active volunteers').check();
  await page.getByLabel(/^Subject(?:\s+\*)?$/).fill('Private draft');
  await page.getByRole('button', { name: 'Save draft', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Private draft' })).toBeVisible();
  const privateUrl = page.url();
  const context = await browser.newContext({ baseURL });
  try {
    const other = await context.newPage(); const second = await setup(other);
    await expect(other.getByRole('heading', { name: 'No notifications to show' })).toBeVisible();
    await other.goto(privateUrl);
    await expect(other.getByRole('alert')).toContainText('do not have access');
    await expect(other.getByText('Private draft', { exact: true })).toHaveCount(0);
    await other.goto(`/#${second.base}/notifications?tab=settings`);
    await expect(other.getByLabel('Default communication channel')).toHaveValue('email');
  } finally { await context.close(); }
});
