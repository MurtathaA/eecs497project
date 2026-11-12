import { test, expect } from '@playwright/test';

const user = { id: 'u', display_name: 'Test User', email: 'test@example.org', status: 'active' };
async function mockApi(page, { signedIn = false, organizations = [{ id: 'a', name: 'Real Organization', timezone: 'UTC' }], outage = false, denied = false, loginError = false, logoutError = false, delay = 0 } = {}) {
  let loggedIn = signedIn;
  await page.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (outage) return route.abort();
    if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
    let status = 200, body;
    if (path.endsWith('/csrf')) body = { csrf_token: 'test-token' };
    else if (path.endsWith('/login')) {
      if (loginError) { status = 401; body = { error: 'invalid_credentials' }; }
      else { loggedIn = true; body = { user }; }
    } else if (path.endsWith('/logout')) {
      if (logoutError) { status = 500; body = { error: 'internal_server_error' }; }
      else { loggedIn = false; body = { status: 'ok' }; }
    } else if (!loggedIn) { status = 401; body = { error: 'authentication_required' }; }
    else if (path.endsWith('/me') && !path.includes('memberships')) body = { user };
    else if (path === '/api/organizations') body = { organizations };
    else if (denied) { status = 404; body = { error: 'not_found' }; }
    else if (path.endsWith('memberships/me')) body = { membership: { role: 'volunteer', status: 'active' } };
    else body = { organization: organizations[0] };
    await route.fulfill({ status, json: body });
  });
  return { expire: () => { loggedIn = false; } };
}
async function fillLogin(page) {
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill('test@example.org');
  await page.getByLabel(/^Password/).fill('test-only-password');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
}

test('real login, database workspace, refresh, and logout through Flask and Vite', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill('browser@example.invalid');
  await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Database Test Organization', exact: true })).toBeVisible();
  await expect(page.getByText('Ann Arbor Community Collective')).toHaveCount(0);
  await page.getByRole('link', { name: 'Open workspace' }).click();
  await expect(page.getByText('coordinator', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Database Test Organization', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await page.goto('/#/organizations/browser-org');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});

test('redirect preserves destination and displays membership', async ({ page }) => {
  await mockApi(page);
  await page.goto('/#/organizations/a');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await fillLogin(page);
  await expect(page.getByText('volunteer', { exact: true })).toBeVisible();
});

test('incorrect credentials remain generic and clear the password', async ({ page }) => {
  await mockApi(page, { loginError: true }); await page.goto('/');
  await fillLogin(page);
  await expect(page.getByRole('alert')).toContainText('Invalid email or password');
  await expect(page.getByLabel(/^Password/)).toHaveValue('');
});

test('session loading and restored session do not flash login', async ({ page }) => {
  await mockApi(page, { signedIn: true, delay: 350 }); await page.goto('/#/organizations');
  await expect(page.getByRole('status')).toContainText('Checking');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Real Organization', exact: true })).toBeVisible();
});

test('empty membership list', async ({ page }) => {
  await mockApi(page, { signedIn: true, organizations: [] }); await page.goto('/');
  await expect(page.getByText('No organization memberships')).toBeVisible();
});

test('network outage is distinct from being signed out', async ({ page }) => {
  await mockApi(page, { outage: true }); await page.goto('/#/organizations');
  await expect(page.getByRole('alert')).toContainText('Unable to reach');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toHaveCount(0);
});

test('unauthorized organization and session expiration', async ({ page }) => {
  const session = await mockApi(page, { signedIn: true, denied: true });
  await page.goto('/#/organizations/a');
  await expect(page.getByRole('alert')).toContainText('do not have access');
  session.expire();
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
});

test('failed logout keeps the authenticated workspace', async ({ page }) => {
  await mockApi(page, { signedIn: true, logoutError: true }); await page.goto('/');
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Unable to contact');
  await expect(page.getByRole('heading', { name: 'Real Organization', exact: true })).toBeVisible();
});

test('demo is labeled and keeps its fictional records separate', async ({ page }) => {
  await page.goto('/#/demo');
  await expect(page.getByText('Ann Arbor Community Collective', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Return to sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await expect(page.getByText('Ann Arbor Community Collective')).toHaveCount(0);
});
