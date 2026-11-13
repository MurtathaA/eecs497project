import { test, expect } from '@playwright/test';

async function signIn(page, email = 'browser@example.invalid') {
  await page.goto('/#/login');
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill(email);
  await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your organizations' })).toBeVisible();
}

test('create, edit, reload and discover a real organization without touching demo storage', async ({ page }) => {
  await signIn(page, 'management@example.invalid');
  await page.getByRole('link', { name: 'Create organization', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Create organization' })).toBeVisible();
  await page.getByLabel(/^Organization name/).fill('Created Through Browser');
  await page.getByLabel(/^Timezone/).fill('America/Chicago');
  await page.getByLabel(/^Contact email/).fill('organization@example.invalid');
  await page.getByRole('button', { name: 'Save organization' }).click();
  await expect(page.getByRole('heading', { name: 'Created Through Browser', exact: true })).toBeVisible();
  await expect(page.getByText('coordinator', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Edit organization' }).click();
  await expect(page.getByLabel(/^Contact email/)).toHaveValue('organization@example.invalid');
  await page.getByLabel(/^Organization name/).fill('Persisted Organization');
  await page.getByLabel(/^Contact phone/).fill('+1 555-0100');
  await page.getByRole('button', { name: 'Save organization' }).click();
  await expect(page.getByRole('heading', { name: 'Persisted Organization', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText('+1 555-0100', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Switch organization' }).click();
  await expect(page.getByRole('heading', { name: 'Persisted Organization', exact: true })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});

test('volunteers see a read-only view and server rejects forged edits', async ({ page }) => {
  await signIn(page, 'browser-volunteer@example.invalid');
  await page.getByRole('link', { name: 'Open workspace' }).click();
  await expect(page.getByText('volunteer', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Edit organization' })).toHaveCount(0);
  await page.goto('/#/organizations/browser-org/edit');
  await expect(page.getByRole('alert')).toContainText('Only active coordinators');
  const status = await page.evaluate(async () => {
    const { csrf_token } = await (await fetch('/api/auth/csrf')).json();
    const response = await fetch('/api/organizations/browser-org', { method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf_token }, body: JSON.stringify({ revision: 1, name: 'Unauthorized' }) });
    return response.status;
  });
  expect(status).toBe(403);
});

test('two coordinators cannot silently overwrite competing edits', async ({ browser, baseURL }) => {
  const first = await browser.newContext({ baseURL }), second = await browser.newContext({ baseURL });
  const a = await first.newPage(), b = await second.newPage();
  try {
    await signIn(a, 'race-a@example.invalid');
    await signIn(b, 'race-b@example.invalid');
    await a.goto('/#/organizations/race-org/edit');
    await b.goto('/#/organizations/race-org/edit');
    await expect(a.getByLabel(/^Organization name/)).toHaveValue('Concurrent Organization');
    await expect(b.getByLabel(/^Organization name/)).toHaveValue('Concurrent Organization');
    await a.getByLabel(/^Organization name/).fill('First coordinator update');
    await b.getByLabel(/^Organization name/).fill('Second coordinator draft');
    await a.getByRole('button', { name: 'Save organization' }).click();
    await expect(a.getByRole('heading', { name: 'First coordinator update', exact: true })).toBeVisible();
    await b.getByRole('button', { name: 'Save organization' }).click();
    await expect(b.getByRole('alert')).toContainText('Another coordinator');
    await expect(b.getByLabel(/^Organization name/)).toHaveValue('Second coordinator draft');
    await b.getByRole('button', { name: 'Reload latest organization' }).click();
    await expect(b.getByLabel(/^Organization name/)).toHaveValue('First coordinator update');
    await b.getByText('View your previous unsaved draft', { exact: true }).click();
    await expect(b.getByText('Second coordinator draft', { exact: true })).toBeVisible();
    await b.getByLabel(/^Organization name/).fill('Reviewed second update');
    await b.getByRole('button', { name: 'Save organization' }).click();
    await expect(b.getByRole('heading', { name: 'Reviewed second update', exact: true })).toBeVisible();
  } finally { await first.close(); await second.close(); }
});

test('creation handles server field validation and network errors without losing draft', async ({ page }) => {
  let network = false;
  await page.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/auth/me') return route.fulfill({ json: { user: { id: 'u', display_name: 'Test' } } });
    if (path.endsWith('/csrf')) return route.fulfill({ json: { csrf_token: 'test' } });
    if (route.request().method() === 'POST') {
      if (network) return route.abort();
      return route.fulfill({ status: 422, json: { error: 'validation_error', fields: { timezone: 'Use a valid IANA timezone.' } } });
    }
    return route.fulfill({ json: { organizations: [] } });
  });
  await page.goto('/#/organizations/new');
  await page.getByLabel(/^Organization name/).fill('Keep my draft');
  await page.getByLabel(/^Timezone/).fill('Invalid/Zone');
  await page.getByRole('button', { name: 'Save organization' }).click();
  await expect(page.getByText('Use a valid IANA timezone.')).toBeVisible();
  await expect(page.getByLabel(/^Organization name/)).toHaveValue('Keep my draft');
  network = true;
  await page.getByLabel(/^Timezone/).fill('UTC');
  await page.getByRole('button', { name: 'Save organization' }).click();
  await expect(page.getByRole('alert')).toContainText('Unable to contact');
  await expect(page.getByLabel(/^Organization name/)).toHaveValue('Keep my draft');
});
