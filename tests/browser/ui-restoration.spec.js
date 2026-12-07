import { test, expect } from '@playwright/test';

async function signIn(page, email) {
  await page.goto('/#/login');
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill(email);
  await page.getByLabel(/^Password/).fill(process.env.VD_E2E_PASSWORD);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your organizations' })).toBeVisible();
}

test('Stage 2 coordinator navigation is restored around the authenticated API pages', async ({ page }) => {
  await signIn(page, 'browser@example.invalid');
  await page.getByRole('link', { name: 'Open workspace' }).click();
  const sidebar = page.getByRole('complementary', { name: 'Coordinator navigation' });
  await expect(sidebar).toBeVisible();
  await expect(sidebar.getByText('COORDINATOR WORKSPACE')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Database Test Organization', exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Organization statistics' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Switch organization' })).toBeVisible();
  await sidebar.getByRole('link', { name: 'Events', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Events', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Calendar view', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Event calendar' })).toBeVisible();
  await sidebar.getByRole('link', { name: 'Volunteers', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Volunteer directory', exact: true })).toBeVisible();
  await sidebar.getByRole('link', { name: 'Scheduling', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Scheduling readiness', exact: true })).toBeVisible();
  await sidebar.getByRole('link', { name: 'Organization Settings', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Edit organization', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Switch organization' }).click();
  await expect(page.getByRole('heading', { name: 'Your organizations', exact: true })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});

test('volunteer members keep an accessible workspace without coordinator editing links', async ({ page }) => {
  await signIn(page, 'browser-volunteer@example.invalid');
  await page.getByRole('link', { name: 'Open workspace' }).click();
  await expect(page.getByRole('complementary', { name: 'Organization navigation' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Volunteer Portal' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Organization Settings' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Create event' })).toHaveCount(0);
  await expect(page.getByText('volunteer', { exact: true })).toBeVisible();
  const privateRequests = [];
  page.on('request', (request) => {
    if (/\/api\/organizations\/browser-org\/(events|volunteers|contacts|scheduling|groups|qualifications)(?:[/?]|$)/.test(request.url())) privateRequests.push(request.url());
  });
  for (const path of ['events', 'events/new', 'volunteers', 'contacts', 'groups', 'qualifications', 'scheduling', 'notifications', 'reports']) {
    await page.goto(`/#/organizations/browser-org/${path}`);
    await expect(page.getByRole('alert')).toContainText('Only active coordinators');
    await expect(page.getByRole('button', { name: 'Generate proposed schedule', exact: true })).toHaveCount(0);
  }
  expect(privateRequests).toEqual([]);
});

test('calendar uses the organization date, server filters, pagination, and linked event details', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2035-07-01T00:30:00Z'));
  await signIn(page, 'ui-restoration@example.invalid');
  await page.goto('/#/organizations/ui-org/events');
  await page.getByRole('button', { name: 'Calendar view', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'June 2035', exact: true })).toBeVisible();
  const calendar = page.getByRole('region', { name: 'Event calendar', exact: true });
  await expect(calendar.locator('[aria-current="date"]')).toHaveAttribute('datetime', '2035-06-30');
  await expect(calendar.getByRole('link')).toHaveCount(100);
  await expect(page.getByText('Showing 1–100 of 102', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Next calendar page', exact: true }).click();
  await expect(page.getByText('Showing 101–102 of 102', { exact: true })).toBeVisible();
  await expect(calendar.getByRole('link', { name: /^Month boundary event,/ })).toBeVisible();
  await page.getByLabel('From date', { exact: true }).fill('2035-06-30');
  await page.getByLabel('Through date', { exact: true }).fill('2035-07-01');
  const filtered = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === '/api/organizations/ui-org/events' && url.searchParams.get('date_from') === '2035-06-30' && url.searchParams.get('date_to') === '2035-06-30';
  });
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click();
  await filtered;
  await expect(calendar.getByRole('link')).toHaveCount(1);
  await page.getByRole('button', { name: 'Next month', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'July 2035', exact: true })).toBeVisible();
  await expect(calendar.getByRole('link', { name: /^Next month event,/ })).toBeVisible();
  await page.getByRole('button', { name: 'Next month', exact: true }).click();
  await expect(calendar.getByRole('link')).toHaveCount(0);
  await expect(page.getByRole('status')).toContainText('0 matching events this month');
  await page.getByRole('button', { name: 'Today', exact: true }).click();
  await calendar.getByRole('link', { name: /^Month boundary event,/ }).click();
  await expect(page.getByRole('heading', { name: 'Month boundary event', exact: true })).toBeVisible();
  await expect(page.getByText(/2035-06-30.*09:00:00.*12:00:00.*America\/Los_Angeles/)).toBeVisible();
});

test('switching organizations clears form state, updates metrics and retains server persistence', async ({ page }) => {
  await signIn(page, 'ui-restoration@example.invalid');
  await page.locator('article').filter({ has: page.getByRole('heading', { name: 'UI Community', exact: true }) }).getByRole('link', { name: 'Open workspace' }).click();
  const stats = page.getByRole('region', { name: 'Organization statistics' });
  await expect(stats.getByRole('link', { name: /Volunteer profiles/ })).toContainText('1');
  await expect(stats.getByRole('link', { name: /Upcoming events/ })).toContainText('103');
  await expect(stats.getByRole('link', { name: /Schedule drafts/ })).toContainText('0');
  await page.screenshot({ path: '/tmp/volunteer-desk-dashboard.png', fullPage: true });
  await page.getByRole('complementary').getByRole('link', { name: 'Volunteers', exact: true }).click();
  await page.getByLabel('Search by name', { exact: true }).fill('private search draft');
  await page.evaluate(() => { window.location.hash = '/organizations/ui-other/volunteers'; });
  await expect(page.getByRole('link', { name: 'ui-other volunteer', exact: true })).toBeVisible();
  await expect(page.getByLabel('Search by name', { exact: true })).toHaveValue('');
  await expect(page.getByRole('link', { name: 'ui-org volunteer', exact: true })).toHaveCount(0);
  await page.getByRole('complementary').getByRole('link', { name: 'Organization Settings', exact: true }).click();
  await page.getByLabel(/^Contact phone/).fill('+1 555-0123');
  await page.getByRole('button', { name: 'Save organization', exact: true }).click();
  await expect(page.getByText('+1 555-0123', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Edit organization', exact: true }).click();
  await page.getByLabel(/^Organization name/).fill('Renamed UI Community');
  await page.getByRole('button', { name: 'Save organization', exact: true }).click();
  await expect(page.locator('.topbar')).toContainText('Renamed UI Community');
  await page.reload();
  await expect(page.locator('.topbar')).toContainText('Renamed UI Community');
  await page.getByRole('link', { name: 'Switch organization', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Renamed UI Community', exact: true })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});

test('dashboard summary failures can be retried without hiding navigation', async ({ page }) => {
  await signIn(page, 'browser@example.invalid');
  let fail = true;
  await page.route('**/api/organizations/browser-org/scheduling', (route) => fail ? route.fulfill({ status: 503, json: { error: 'unavailable' } }) : route.continue());
  await page.goto('/#/organizations/browser-org');
  await expect(page.getByRole('status').filter({ hasText: 'Some summary information' })).toBeVisible();
  const drafts = page.getByRole('region', { name: 'Organization statistics' }).getByRole('link', { name: /Schedule drafts/ });
  await expect(drafts).toContainText('—');
  await expect(page.getByRole('complementary', { name: 'Coordinator navigation' })).toBeVisible();
  fail = false;
  await page.getByRole('button', { name: 'Retry dashboard summaries', exact: true }).click();
  await expect(drafts).toContainText('0');
  await expect(page.getByText('Some summary information', { exact: false })).toHaveCount(0);
});

test('keyboard skip navigation preserves hash routes and production pages fit a mobile viewport', async ({ page }) => {
  await signIn(page, 'browser@example.invalid');
  await page.goto('/#/organizations/browser-org/events');
  await expect(page.getByRole('heading', { name: 'Events', exact: true })).toBeFocused();
  const path = page.url();
  await page.getByRole('link', { name: 'Skip to main content', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('main')).toBeFocused();
  expect(page.url()).toBe(path);
  await expect(page.getByRole('complementary').getByRole('link', { name: 'Events', exact: true })).toHaveAttribute('aria-current', 'page');
  await page.setViewportSize({ width: 390, height: 844 });
  for (const route of ['', '/events', '/volunteers', '/scheduling', '/groups', '/qualifications', '/edit', '/portal']) {
    await page.goto(`/#/organizations/browser-org${route}`);
    await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.goto('/#/organizations/browser-org/events');
  await page.getByRole('button', { name: 'Calendar view', exact: true }).click();
  const calendar = page.getByRole('region', { name: 'Event calendar', exact: true });
  await expect(calendar).toBeVisible();
  expect(await calendar.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: '/tmp/volunteer-desk-mobile.png', fullPage: true });
});
