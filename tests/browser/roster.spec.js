import { test, expect } from '@playwright/test';

async function login(page, email = 'roster@example.invalid') {
  await page.goto('/#/login');
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill(email);
  await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your organizations' })).toBeVisible();
}
async function createContact(page, name) {
  await page.goto('/#/organizations/roster-org/contacts/new');
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill(name);
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill('household@example.invalid');
  await page.getByRole('button', { name: 'Save contact', exact: true }).click();
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
  return page.url().split('/').at(-1);
}
async function createVolunteer(page, name, contact) {
  await page.goto('/#/organizations/roster-org/volunteers/new');
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill(name);
  if (contact) await page.getByLabel('Contact account', { exact: true }).selectOption(contact);
  await page.getByRole('button', { name: 'Save volunteer', exact: true }).click();
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
  return page.url().split('/').at(-1);
}

test('real contact, shared volunteers, editing, filtering and deactivation persist', async ({ page, browser, baseURL }) => {
  await login(page);
  await page.getByRole('link', { name: 'Open workspace' }).click();
  await page.getByRole('link', { name: 'Contact accounts', exact: true }).click();
  await expect(page.getByText('No contacts found.')).toBeVisible();
  const contact = await createContact(page, 'Roster Household');
  await page.getByRole('link', { name: 'Edit contact', exact: true }).click();
  await page.getByRole('textbox', { name: 'Phone', exact: true }).fill('+1 555-0100');
  await page.getByRole('button', { name: 'Save contact' }).click();
  await expect(page.getByText('+1 555-0100', { exact: true })).toBeVisible();
  const first = await createVolunteer(page, 'Avery Roster', contact);
  const second = await createVolunteer(page, 'Blake Roster', contact);
  await page.getByRole('link', { name: 'Edit volunteer', exact: true }).click();
  await page.getByLabel('Status', { exact: true }).selectOption('inactive');
  await page.getByRole('button', { name: 'Save volunteer' }).click();
  await expect(page.getByRole('heading', { name: 'Blake Roster', exact: true })).toBeVisible();
  await expect(page.getByText('inactive', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText('inactive', { exact: true })).toBeVisible();
  await page.goto(`/#/organizations/roster-org/volunteers/${first}/edit`);
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill('Avery Updated');
  await page.getByRole('button', { name: 'Save volunteer' }).click();
  await expect(page.getByRole('heading', { name: 'Avery Updated' })).toBeVisible();
  await page.getByRole('link', { name: 'View associated contact' }).click();
  await expect(page.getByRole('link', { name: 'Avery Updated', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Blake Roster', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Volunteers', exact: true }).click();
  await page.getByLabel('Search by name').fill('blake');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByLabel('Volunteer status').selectOption('inactive');
  await expect(page.getByRole('link', { name: 'Blake Roster', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Avery Updated', exact: true })).toHaveCount(0);
  await page.goto(`/#/organizations/roster-org/volunteers/${first}/edit`);
  await page.getByLabel('Contact account', { exact: true }).selectOption('');
  await page.getByRole('button', { name: 'Save volunteer' }).click();
  await expect(page.getByText('No contact account associated.')).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
  const outsider = await browser.newContext({ baseURL });
  try {
    const other = await outsider.newPage();
    await login(other, 'race-a@example.invalid');
    const status = await other.evaluate(async (id) => (await fetch(`/api/organizations/roster-org/volunteers/${id}`)).status, second);
    expect(status).toBe(404);
  } finally { await outsider.close(); }
});

test('stale volunteer edits preserve drafts and recover to the latest revision', async ({ browser, baseURL }) => {
  const a = await browser.newContext({ baseURL }), b = await browser.newContext({ baseURL });
  try {
    const first = await a.newPage(), second = await b.newPage();
    await login(first); await login(second, 'roster-peer@example.invalid');
    const id = await createVolunteer(first, 'Concurrent Volunteer');
    const edit = `/#/organizations/roster-org/volunteers/${id}/edit`;
    await first.goto(edit); await second.goto(edit);
    await expect(first.getByRole('textbox', { name: 'Name', exact: true })).toHaveValue('Concurrent Volunteer');
    await expect(second.getByRole('textbox', { name: 'Name', exact: true })).toHaveValue('Concurrent Volunteer');
    await first.getByRole('textbox', { name: 'Name', exact: true }).fill('Winner Volunteer');
    await second.getByRole('textbox', { name: 'Name', exact: true }).fill('Preserved Draft');
    await first.getByRole('button', { name: 'Save volunteer' }).click();
    await expect(first.getByRole('heading', { name: 'Winner Volunteer' })).toBeVisible();
    await second.getByRole('button', { name: 'Save volunteer' }).click();
    await expect(second.getByRole('alert')).toContainText('Another coordinator');
    await expect(second.getByRole('textbox', { name: 'Name', exact: true })).toHaveValue('Preserved Draft');
    await second.getByRole('button', { name: 'Reload latest record' }).click();
    await expect(second.getByRole('textbox', { name: 'Name', exact: true })).toHaveValue('Winner Volunteer');
    await second.getByText('View previous unsaved draft', { exact: true }).click();
    await expect(second.getByText('Preserved Draft', { exact: true })).toBeVisible();
  } finally { await a.close(); await b.close(); }
});

test('volunteer users cannot enter coordinator-only roster screens or retrieve roster JSON', async ({ page }) => {
  await login(page, 'browser-volunteer@example.invalid');
  await page.goto('/#/organizations/browser-org/volunteers');
  await expect(page.getByRole('alert')).toContainText('Only active coordinators');
  await expect(page.getByRole('link', { name: 'Create volunteer' })).toHaveCount(0);
  expect(await page.evaluate(async () => (await fetch('/api/organizations/browser-org/contacts')).status)).toBe(403);
});

test('field errors and uncertain submission retries keep values and request identity', async ({ page }) => {
  let failNetwork = false;
  const keys = [];
  await page.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: { user: { id: 'u', display_name: 'Coordinator' } } });
    if (path === '/api/organizations/roster-org') return route.fulfill({ json: { organization: { id: 'roster-org', name: 'Roster Organization', timezone: 'UTC', revision: 1 } } });
    if (path.endsWith('/memberships/me')) return route.fulfill({ json: { membership: { role: 'coordinator' } } });
    if (path.endsWith('/csrf')) return route.fulfill({ json: { csrf_token: 'test' } });
    if (route.request().method() === 'POST') {
      keys.push(route.request().headers()['idempotency-key']);
      if (failNetwork) return route.abort();
      return route.fulfill({ status: 422, json: { error: 'validation_error', fields: { phone: 'Use a valid phone number.' } } });
    }
    return route.fulfill({ json: { contacts: [], page: { limit: 50, offset: 0, total: 0, has_more: false } } });
  });
  await page.goto('/#/organizations/roster-org/contacts/new');
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill('Keep Contact Draft');
  await page.getByRole('textbox', { name: 'Phone', exact: true }).fill('invalid');
  await page.getByRole('button', { name: 'Save contact' }).click();
  await expect(page.getByText('Use a valid phone number.')).toBeVisible();
  failNetwork = true;
  await page.getByRole('textbox', { name: 'Phone', exact: true }).fill('+1 555-0100');
  await page.getByRole('button', { name: 'Save contact' }).click();
  await expect(page.getByRole('alert')).toContainText('Unable to contact');
  await page.getByRole('button', { name: 'Save contact' }).click();
  await expect(page.getByRole('alert')).toContainText('Unable to contact');
  await expect(page.getByRole('textbox', { name: 'Name', exact: true })).toHaveValue('Keep Contact Draft');
  expect(keys.length).toBe(3);
  expect(new Set(keys).size).toBe(1);
});
