import { randomBytes } from 'node:crypto';
import { test, expect } from '@playwright/test';

const credentials = () => ({
  name: 'New Coordinator', email: `registration-${randomBytes(12).toString('hex')}@example.invalid`,
  password: randomBytes(24).toString('hex'),
});

async function fillAccount(page, account) {
  await page.getByLabel(/^Name/).fill(account.name);
  await page.getByLabel(/^Email/).fill(account.email);
  await page.getByLabel(/^Password/).fill(account.password);
  await page.getByLabel(/^Confirm password/).fill(account.password);
}

async function register(page, account) {
  await page.goto('/#/register');
  await expect(page.getByRole('heading', { name: 'Create Account' })).toBeVisible();
  await fillAccount(page, account);
  await page.getByRole('button', { name: 'Create Account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Welcome to Volunteer Desk' })).toBeVisible();
}

async function createOrganization(page, name) {
  await page.getByRole('link', { name: 'Create your first organization' }).click();
  await page.getByLabel(/^Organization name/).fill(name);
  await page.getByLabel(/^Timezone/).fill('UTC');
  await page.getByRole('button', { name: 'Save organization' }).click();
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
  await expect(page.getByText('coordinator', { exact: true })).toBeVisible();
  return new URL(page.url()).hash.slice(1);
}

test('a new user registers, enters their workspace, creates an organization and logs back in', async ({ page }) => {
  const account = credentials();
  const organization = `New Community ${randomBytes(6).toString('hex')}`;
  await page.goto('/#/login');
  await page.getByRole('link', { name: 'Create Account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Create Account' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Log in', exact: true })).toBeVisible();
  await fillAccount(page, account);
  await page.getByLabel('Show passwords').check();
  await expect(page.getByLabel(/^Password/)).toHaveAttribute('type', 'text');
  await expect(page.getByLabel(/^Confirm password/)).toHaveAttribute('type', 'text');
  await page.getByLabel('Show passwords').uncheck();
  await expect(page.getByLabel(/^Password/)).toHaveAttribute('type', 'password');
  await expect(page.getByLabel(/^Confirm password/)).toHaveAttribute('type', 'password');
  await page.getByRole('button', { name: 'Create Account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Welcome to Volunteer Desk' })).toBeVisible();
  await expect(page).toHaveURL(/#\/organizations$/);
  expect((await page.request.get('/api/auth/me')).status()).toBe(200);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Welcome to Volunteer Desk' })).toBeVisible();
  const workspace = await createOrganization(page, organization);
  await page.getByRole('link', { name: 'Edit organization', exact: true }).click();
  await page.getByLabel(/^Description/).fill('Our new community workspace.');
  await page.getByRole('button', { name: 'Save organization' }).click();
  await expect(page.getByRole('heading', { name: organization, exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  expect((await page.request.get('/api/auth/me')).status()).toBe(401);
  await page.goto('/#/organizations');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await page.getByLabel(/^Email/).fill(account.email);
  await page.getByLabel(/^Password/).fill(account.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.getByRole('link', { name: 'Open workspace' }).click();
  await expect(page).toHaveURL(new RegExp(`#${workspace}$`));
  await expect(page.getByRole('heading', { name: organization, exact: true })).toBeVisible();
  await expect(page.getByText('Our new community workspace.').first()).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: organization, exact: true })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});

test('duplicate registration shows a useful error without changing the account', async ({ page }) => {
  const account = credentials();
  await register(page, account);
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await page.getByRole('link', { name: 'Create Account', exact: true }).click();
  await fillAccount(page, { ...account, email: account.email.toUpperCase() });
  await page.getByRole('button', { name: 'Create Account', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Unable to create an account with these details');
  await expect(page.getByRole('alert')).toBeFocused();
  await expect(page.getByLabel(/^Email/)).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByLabel(/^Name/)).toHaveValue(account.name);
  await expect(page.getByLabel(/^Password/)).toHaveValue('');
  await expect(page.getByLabel(/^Confirm password/)).toHaveValue('');
  expect((await page.request.get('/api/auth/me')).status()).toBe(401);
  await page.getByRole('link', { name: 'Log in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
});

test('required fields, invalid email, password length and confirmation are accessible', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#/register');
  const button = page.getByRole('button', { name: 'Create Account', exact: true });
  await expect(button).toBeEnabled();
  await page.screenshot({ path: test.info().outputPath('registration-mobile.png'), fullPage: true });
  let submissions = 0;
  page.on('request', (request) => { if (request.url().endsWith('/api/auth/register')) submissions += 1; });
  await button.click();
  await expect(page.getByRole('alert')).toBeFocused();
  await expect(page.getByLabel(/^Name/)).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByLabel(/^Name/)).toHaveAccessibleDescription('Enter your name.');
  await expect(page.getByLabel(/^Email/)).toHaveAccessibleDescription('Enter a valid email address.');
  const account = credentials();
  await fillAccount(page, { ...account, email: 'not-an-email', password: 'short' });
  await button.click();
  await expect(page.getByLabel(/^Email/)).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByLabel(/^Password/)).toHaveAccessibleDescription('Use a password with 12 to 128 characters.');
  await fillAccount(page, account);
  await page.getByLabel(/^Confirm password/).fill('A different valid passphrase');
  await button.click();
  await expect(page.getByLabel(/^Confirm password/)).toHaveAccessibleDescription('Passwords do not match.');
  expect(submissions).toBe(0);
  // This syntax passes the browser's email control, and is rejected by the backend.
  await fillAccount(page, { ...account, email: 'a..b@example.invalid' });
  await button.click();
  await expect(page.getByLabel(/^Email/)).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByLabel(/^Email/)).toHaveAccessibleDescription('Enter a valid email address.');
  expect(submissions).toBe(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await fillAccount(page, account);
  await button.click();
  await expect(page.getByRole('heading', { name: 'Welcome to Volunteer Desk' })).toBeVisible();
});

test('independent new users see only their own organizations', async ({ page, browser, baseURL }) => {
  const otherContext = await browser.newContext({ baseURL });
  const other = await otherContext.newPage();
  try {
    await register(page, credentials());
    const firstName = `First Private Community ${randomBytes(6).toString('hex')}`;
    const firstPath = await createOrganization(page, firstName);
    await register(other, credentials());
    await expect(other.getByText(firstName, { exact: true })).toHaveCount(0);
    const secondName = `Second Private Community ${randomBytes(6).toString('hex')}`;
    const secondPath = await createOrganization(other, secondName);
    await other.goto(`/#${firstPath}`);
    await expect(other.getByRole('alert')).toContainText('do not have access');
    await expect(other.getByText(firstName, { exact: true })).toHaveCount(0);
    await page.goto(`/#${secondPath}`);
    await expect(page.getByRole('alert')).toContainText('do not have access');
    await expect(page.getByText(secondName, { exact: true })).toHaveCount(0);
  } finally { await otherContext.close(); }
});

test('a failed registration request allows a retry while preserving name and email', async ({ page }) => {
  const account = credentials();
  await page.goto('/#/register');
  await fillAccount(page, account);
  await page.getByLabel('Show passwords').check();
  await page.route('**/api/auth/register', (route) => route.abort());
  await page.getByRole('button', { name: 'Create Account', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Unable to contact the service');
  await expect(page.getByLabel(/^Name/)).toHaveValue(account.name);
  await expect(page.getByLabel(/^Email/)).toHaveValue(account.email);
  await expect(page.getByLabel(/^Password/)).toHaveValue('');
  await expect(page.getByLabel('Show passwords')).not.toBeChecked();
  await page.unroute('**/api/auth/register');
  await fillAccount(page, account);
  await page.getByRole('button', { name: 'Create Account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Welcome to Volunteer Desk' })).toBeVisible();
});
