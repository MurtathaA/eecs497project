import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, createApiClient } from "../src/api/client.js";

const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { "Content-Type": "application/json" },
});

test("unsafe requests obtain session-bound CSRF and send same-origin credentials", async () => {
  const calls = [];
  const client = createApiClient({ fetchImpl: async (path, options) => {
    calls.push({ path, options });
    if (path.endsWith("/csrf")) return json({ csrf_token: "first-token" });
    return json({ status: "ok" });
  } });
  await client.request("/api/future", { method: "PATCH", body: { name: "Example" } });
  await client.request("/api/future", { method: "DELETE" });
  assert.deepEqual(calls.map((call) => call.path), ["/api/auth/csrf", "/api/future", "/api/future"]);
  for (const { options } of calls) {
    assert.equal(options.credentials, "same-origin");
    assert.equal(options.mode, "same-origin");
    assert.equal(options.cache, "no-store");
    assert.equal(options.redirect, "error");
  }
  assert.equal(calls[1].options.headers.get("X-CSRFToken"), "first-token");
  assert.equal(calls[1].options.headers.get("Content-Type"), "application/json");
  assert.deepEqual(JSON.parse(calls[1].options.body), { name: "Example" });
});

test("login and logout fetch newly rotated tokens", async () => {
  let count = 0;
  const tokens = [];
  const client = createApiClient({ fetchImpl: async (path, options) => {
    if (path.endsWith("/csrf")) return json({ csrf_token: `token-${++count}` });
    tokens.push(options.headers.get("X-CSRFToken"));
    return json({ status: "ok" });
  } });
  await client.login("person@example.org", "test-only-password");
  await client.logout();
  await client.request("/api/future", { method: "POST" });
  assert.deepEqual(tokens, ["token-1", "token-2", "token-3"]);
});

test("registration sends confirmation and rotates CSRF before creating an organization", async () => {
  const calls = [];
  let count = 0;
  const client = createApiClient({ fetchImpl: async (path, options) => {
    calls.push({ path, options });
    if (path.endsWith('/csrf')) return json({ csrf_token: `token-${++count}` });
    return json({ user: { id: 'new' } }, 201);
  } });
  const fields = { display_name: 'New User', email: 'new@example.org', password: 'A test passphrase', password_confirmation: 'A test passphrase' };
  assert.deepEqual(await client.register(fields), { user: { id: 'new' } });
  await client.request('/api/organizations', { method: 'POST', body: { name: 'First', timezone: 'UTC' } });
  assert.deepEqual(calls.map((call) => call.path), ['/api/auth/csrf', '/api/auth/register', '/api/auth/csrf', '/api/organizations']);
  assert.deepEqual(JSON.parse(calls[1].options.body), fields);
  assert.equal(calls[1].options.headers.get('X-CSRFToken'), 'token-1');
  assert.equal(calls[3].options.headers.get('X-CSRFToken'), 'token-2');
});

test("concurrent unsafe requests share one CSRF retrieval", async () => {
  let count = 0;
  const client = createApiClient({ fetchImpl: async (path) => {
    if (path.endsWith("/csrf")) {
      count += 1;
      return json({ csrf_token: "shared-token" });
    }
    return json({ status: "ok" });
  } });
  await Promise.all([
    client.request("/api/future", { method: "POST" }),
    client.request("/api/future", { method: "PUT" }),
  ]);
  assert.equal(count, 1);
});

test("unauthenticated responses expose a typed error and notify the caller", async () => {
  let notification;
  const client = createApiClient({
    onUnauthorized: (error) => { notification = error; },
    fetchImpl: async () => json({ error: "authentication_required", message: "Authentication required." }, 401),
  });
  await assert.rejects(client.currentUser(), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 401);
    assert.equal(error.code, "authentication_required");
    assert.equal(notification, error);
    return true;
  });
});

test("CSRF failures invalidate the cached token without retrying a mutation", async () => {
  let tokens = 0;
  let posts = 0;
  const client = createApiClient({ fetchImpl: async (path) => {
    if (path.endsWith("/csrf")) return json({ csrf_token: `token-${++tokens}` });
    posts += 1;
    return json({ error: "csrf_failed", message: "CSRF validation failed." }, 403);
  } });
  await assert.rejects(client.request("/api/future", { method: "POST" }), { code: "csrf_failed" });
  assert.equal(posts, 1);
  assert.equal(await client.getCsrfToken(), "token-2");
});

test("external and escaping paths never send credentials or CSRF tokens", async () => {
  let requests = 0;
  const client = createApiClient({ fetchImpl: async () => { requests += 1; } });
  for (const path of ["https://evil.example/api/test", "//evil.example/api/test", "/api/../../outside", "outside", "/api/..\\outside"]) {
    await assert.rejects(client.request(path, { method: "POST" }), TypeError);
  }
  assert.equal(requests, 0);
});

test("network and invalid JSON failures have consistent error types", async () => {
  const offline = createApiClient({ fetchImpl: async () => { throw new TypeError("network failure"); } });
  await assert.rejects(offline.currentUser(), { status: 0, code: "network_error" });
  const html = createApiClient({ fetchImpl: async () => new Response("not JSON", { status: 502 }) });
  await assert.rejects(html.currentUser(), { status: 502, code: "invalid_response" });
});

test("safe reads and empty success responses need no CSRF token", async () => {
  const calls = [];
  const client = createApiClient({ fetchImpl: async (path, options) => {
    calls.push({ path, options });
    return new Response(null, { status: 204 });
  } });
  assert.equal(await client.request("/api/future"), null);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].options.headers.has("X-CSRFToken"), false);
});
