# Volunteer Desk backend

Flask serves the authenticated React coordinator application. The development-only
prototype remains independent and uses localStorage; only that demo can run without Flask. Python **3.10 or later** is required (verified with Python 3.12).

Current communications functionality is documented in [Notifications (0010)](#notifications-0010),
and read-only analytics in [Reports and Statistics](#reports-and-statistics).
Earlier milestone sections below retain their historical scope and are superseded by later implementations.

## Architecture

- `volunteer_scheduler/__init__.py`: `create_app(test_config=None)` loads fresh
  environment configuration, binds extensions, registers the API, and installs
  JSON error handlers. No database connections, schema creation, or migrations
  run at import or normal startup. Only the default database directory is created.
- `config.py`: absolute local SQLite path and environment settings.
- `extensions.py`: unbound SQLAlchemy, Flask-Login, and Flask-Migrate objects;
  models can import `db` here without importing the application; Flask-WTF binds CSRF protection.
- `api/`: `/api` blueprint with health, authentication, and authorized organization management routes.
- `models/`: eight core entities, revocable login sessions, five readiness tables, eight scheduling tables, two portal tables, seven notification tables, and shared validation conventions (31 tables total).
- `services/authentication.py`: credential verification and session lifecycle.
- `services/authorization.py`: database membership, role, profile grant, and scope guards.
- `services/reporting.py`: scoped bulk reads, reusable metrics, filters, detailed reports, and reporting limits.
- `services/report_exports.py`: full filtered CSV exports, definitions, and formula-injection protection.
- `services/organizations.py`: validated atomic creation, conditional editing, and timezone rules.
- `services/readiness.py`: transactional availability/qualification collections and catalog.
- `services/groups.py`: revisioned required-together membership and decision revocation.
- `services/scheduling.py`: snapshots, explicit proposal validation/persistence, and readiness.
- `services/scheduling_inputs.py`: shared organization writer lock and published lifecycle guards.
- `services/evaluation.py`: request-independent availability and qualification calculations.
- `security.py`: Origin/Referer checks, JSON security errors, and private API response headers.
- `cli.py`: trusted operator provisioning commands.
- `migrations/`: Alembic environment configured through Flask-Migrate.
- `tests/`: pytest tests using isolated memory or temporary SQLite databases.

## Linux / WSL setup

Run from the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
```

For runtime dependencies only, install `backend/requirements.txt` instead.
No Docker is required.

## Configuration

Configuration is read for each application instance. Export variables in your
shell; `.env` and `.env.example` are **not** loaded automatically.

| Variable | Local default | Purpose |
| --- | --- | --- |
| `SQLALCHEMY_DATABASE_URI` | `sqlite:////absolute/repo/backend/var/volunteer_desk.sqlite3` | SQLAlchemy connection URI |
| `APP_ENV` | `development` | Explicit `production` enables mandatory production security validation |
| `SECRET_KEY` | `dev` in development only | Production requires a securely generated value of at least 32 characters |
| `SESSION_COOKIE_SECURE` | `false` in development | Forced `true` in production |
| `TRUSTED_HOSTS` | unset | Comma-separated hostnames validated by Flask; set for deployment |

Cookies are HttpOnly and use SameSite=Lax. SQLAlchemy modification tracking is
disabled. Database files, SQLite sidecars, environment secrets, and virtual
environments are ignored by Git. For a custom SQLite location, create its parent
directory yourself. Relative SQLite URIs resolve under Flask's instance directory;
absolute paths avoid ambiguity.

Example PostgreSQL preparation (no application code changes):

```sh
python -m pip install 'psycopg[binary]'
export SQLALCHEMY_DATABASE_URI='postgresql+psycopg://user:password@localhost/volunteer_desk'
export APP_ENV=production
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export TRUSTED_HOSTS='volunteer.example.org'
export RATELIMIT_STORAGE_URI='rediss://user:password@redis.example.org:6379/0'
export SESSION_COOKIE_SECURE=true
```

The PostgreSQL driver and Gunicorn are included in runtime requirements. Live hosted PostgreSQL connectivity remains unverified; see the Render deployment guide.
Never commit production credentials or use the development secret in production.

## Start the backend

```sh
source .venv/bin/activate
python -m flask --app backend/volunteer_scheduler run --debug --host 127.0.0.1 --port 5000
```

In another terminal:

```sh
curl http://127.0.0.1:5000/api/health
```

`GET /api/health` returns HTTP 200 and
`{"status":"ok","service":"volunteer-desk-api"}`. It reports application
liveness; it does not query the database or imply other services are implemented.
Unknown routes return JSON 404, unsupported methods return JSON 405 with an Allow
header, and unhandled production errors return generic JSON 500. Flask logs the
exception on the server. Debug mode is for local use only; its debugger may show
exception details. The Render configuration now supplies Gunicorn and a trusted HTTPS proxy boundary; see the deployment guide below.

## Core entities and relationships

```text
User --< OrganizationMembership >-- Organization
                                      |--< ContactAccount --< VolunteerProfile
                                      |---------------------< VolunteerProfile
                                      |--< Event --< EventRole
OrganizationMembership --< ProfileAccess >-- VolunteerProfile
```

| Model / table | Purpose |
| --- | --- |
| `User` / `users` | Individual login identity; normalized unique email, display name, status |
| `Organization` / `organizations` | Organization name, description, contact details, location, explicit IANA timezone |
| `OrganizationMembership` / `organization_memberships` | One membership per user/organization, role and status |
| `ContactAccount` / `contact_accounts` | Household or contact grouping within one organization |
| `VolunteerProfile` / `volunteer_profiles` | Schedulable individual with optional contact account and personal contact details |
| `ProfileAccess` / `profile_access` | Explicit user-to-profile management grant within a membership's organization |
| `Event` / `events` | Organization's opportunity, local date/times, name, description, location, status, priority |
| `EventRole` / `event_roles` | Event-specific position with name, description, and positive integer required count |

A ninth table, `auth_sessions`, stores digests of random login tokens, user references,
and creation/expiry timestamps. It contains no plaintext cookie tokens or passwords.

A contact account is not a login identity. Neither matching emails nor contact
account association grants profile access. Profiles need not have their own
user identity. A user can have memberships in multiple organizations and explicit
access to multiple profiles, including delegated/household profiles.

### Persistence conventions and organization isolation

Core domain records have string primary keys (up to 36 characters), with new UUID4 values
generated by the application, plus `created_at` and `updated_at` timestamps. IDs
are immutable references. Existing browser IDs are **not assumed globally unique**:
a future import must map `(source organization, entity type, legacy ID)` to new
IDs and rewrite references. This milestone performs no import.

Database foreign keys are enabled for **every SQLite connection**, including
outside tests. PostgreSQL enforces them natively. Composite foreign keys enforce:

- A profile's `(organization_id, contact_account_id)` references a contact account
  in that same organization. A null contact reference is allowed; organization is required.
- Profile access's `(organization_id, user_id)` references a real membership, and
  `(organization_id, volunteer_profile_id)` references a profile in the same scope.
- A role's `(organization_id, event_id)` references an event in the same organization.

Memberships also reference valid users and organizations. Unique constraints reject
duplicate memberships, duplicate profile access, and duplicate normalized user
emails. Organization-scoped unique keys on contacts, profiles, events, and roles
allow future assignment schemas to enforce the same organization boundaries.
The scheduling tables described below additionally enforce that each selected role belongs
to the referenced event, including for raw SQL writes.

All foreign keys use `RESTRICT` for deletion and key updates. There are no delete
cascades or broad deletion APIs. ORM relationships are **read-only navigation**
(`viewonly=True`), so assigning a relationship cannot silently rewrite organization
IDs or clear foreign keys on deletion. Write explicit foreign-key fields, flush
new parents before their children, and expire/reload navigation after changing
foreign keys. Database constraints remain authoritative for those writes.

Indexes cover organization/date queries and scoped foreign-key lookups. Statuses
are lowercase checked strings, rather than database-native enums:

| Entity | Allowed values |
| --- | --- |
| User, membership, profile status | `active`, `inactive` |
| Membership role | `coordinator`, `volunteer` |
| Event status | `draft`, `open`, `cancelled` |
| Event priority | `low`, `medium`, `high` |

These values correspond to the frontend's title-case labels; there is no automatic
browser synchronization. Prototype labels such as contact-account source, derived
coverage counts, and transient draft UI state do not become database fields.
Role preferences, event exclusions, and interest remain prototype-only. Availability,
qualifications, groups, drafts, assignments, and separation decisions now have relational
persistence described below; generation and publication workflows remain deferred.

### Validation boundaries and time policy

Database checks enforce nonblank names, normalized ASCII user email casing/outer
spaces, allowed roles/statuses/priorities, positive integer role capacity, and
`end_time > start_time`. Uniqueness and scoped foreign keys apply even to raw SQL.
ORM validators trim names and normalize user emails with `strip().lower()`;
authenticated-user emails currently support ASCII only, with basic structural
validation rather than deliverability verification. Other contact emails are
optional, nonunique contact data, and are never used to infer permissions.

**Application-only checks:** IANA timezone existence (Python `zoneinfo`), calendar
date/time types, ASCII/basic email syntax, and DST gap/overlap resolution. SQLite
has no native timezone catalog, strict date type, or Unicode-aware `lower()`;
raw SQL writers must use the same validation policy. Its VARCHAR length limits
are also not enforced. PostgreSQL DDL compilation is tested; live PostgreSQL and
its driver are not tested. Linux/WSL needs system IANA timezone data (`tzdata`).

Event `date`, `start_time`, and `end_time` are local wall values in the owning
organization's explicitly supplied IANA timezone. They are never interpreted in
the backend host's timezone. Overnight events are unsupported. ORM event inserts
and updates reject nonexistent spring-forward times and ambiguous fall-back times;
`event.utc_interval()` returns aware UTC instants using the same policy. Raw SQL
bypasses that DST check. Explicit DST-fold selection is deferred. Changing an
organization timezone would reinterpret its events; organization management blocks
this while events or availability definitions exist.

Audit timestamps use aware UTC in Python, TIMESTAMP WITH TIME ZONE on PostgreSQL,
and UTC storage restored to aware UTC on SQLite. Naive audit timestamps are
rejected by the SQLAlchemy type. Creation defaults are available at the database
level; update timestamps advance on SQLAlchemy writes, **not arbitrary raw SQL**.
Raw SQL clients must explicitly maintain `updated_at`.

Database profile access records ensure structural scope. The authorization service
also checks authenticated active users, active memberships, coordinator roles or
explicit volunteer grants on each request. An inactive membership can retain a grant
without authorizing its use. Grant creation/revocation HTTP workflows are deferred.
Organization-scoped foreign keys do not automatically filter queries or provide
row-level security; all future routes must use the authorization helpers below.

## Database initialization and migrations

The reviewed initial revision is
`migrations/versions/0001_core_add_core_relational_models.py`. It creates the eight
core tables, their constraints, and indexes independently of frontend localStorage.
Revision `0002_auth_add_credentials_and_sessions.py` adds a nullable password hash
to existing users and creates indexed `auth_sessions`. Existing users and all
organization/profile records are preserved. Users with no password hash cannot
log in; an operator can provision them with `auth set-password`.
From the repository root, with your virtual environment active:

```sh
python -m flask --app backend/volunteer_scheduler db upgrade
python -m flask --app backend/volunteer_scheduler db current
python -m flask --app backend/volunteer_scheduler db check
```

Only these explicit commands apply migrations. Import and normal startup never
call `create_all`, `drop_all`, or `upgrade` and never reset existing databases.
The initial migration refuses existing core tables before creating domain tables;
Alembic may initialize its own empty version table before reporting that refusal.
An unversioned existing schema requires a reviewed baseline strategy; do not stamp
it as current without checking every constraint and column.

For later model changes, register any new model in `models/__init__.py`, then:

```sh
python -m flask --app backend/volunteer_scheduler db migrate -m "Describe schema change"
# Review the generated revision and back up existing data before applying it.
python -m flask --app backend/volunteer_scheduler db upgrade
```

Commit reviewed migration scripts. Do not rerun `db init`; the environment exists.
The initial rollback supports **empty schemas only** and refuses to drop any core
table if any core records exist. The authentication downgrade refuses any database
containing users so that password hashes and login records cannot be lost. For a disposable empty database:

```sh
python -m flask --app backend/volunteer_scheduler db downgrade base
```

Do not use rollback as a data-cleanup mechanism. SQLite has limited ALTER TABLE
support, so future Alembic changes may require reviewed batch-table rebuilds;
SQLite DDL is not reliably transactional and backups remain necessary. No foreign
keys are disabled during migrations. The initial schema uses portable strings,
checks, composite foreign keys, and date/time types suitable for PostgreSQL.

## Frontend development integration

Start Flask on `127.0.0.1:5000`, then start the frontend in a separate terminal:

```sh
npm run dev
```

Vite proxies `/api` to Flask, so `fetch('/api/health')` uses the current frontend
origin without a production hostname or development CORS configuration. Existing
frontend flows make no mandatory backend requests. The proxy applies to the Vite
development server; deployment must route `/api` to the backend at the same origin.

## Tests

From the repository root, with the virtual environment active:

```sh
python -m pytest backend/tests
npm test
npm run test:e2e
npm run build
```

`pytest.ini` adds `backend` to the Python import path. `create_app({'TESTING': True})`
uses an isolated in-memory SQLite database even if an environment URI is present;
a test may explicitly pass `SQLALCHEMY_DATABASE_URI` for a temporary file database.
Tests cover app/extension setup, configuration isolation, connectivity,
API contracts, password hashing, real login/logout, cookie replay revocation, CSRF,
organization/profile permissions, operator provisioning, migration upgrades/empty
rollback, schema drift, and preservation of records during startup. Model tests use migrated isolated databases,
including direct SQLAlchemy Core writes that bypass ORM validators.
Playwright starts Vite automatically; install its Chromium browser if missing
(`npx playwright install chromium`).

## Authentication architecture and provisioning

Flask-Login verifies identity using its signed, host-only session cookie plus an
`AuthSession` row checked on every authenticated request. Cookies contain user ID,
random session token, CSRF secret, and Flask-Login metadata; no passwords, password
hashes, emails, organization IDs, or role lists. Flask cookies are signed, not encrypted.
The database stores only SHA-256 digests of 256-bit random session tokens. Passwords
are independently salted and hashed with Werkzeug **scrypt:32768:8:1** (its supported
scrypt configuration); SHA-256 is used only to digest high-entropy login tokens.

New passwords must contain 12–128 characters. Passwords are not trimmed or truncated.
Credential errors use the same JSON 401 for unknown emails, wrong passwords, inactive
users, and legacy users without hashes. Unknown/no-hash identities run a dummy scrypt
verification to reduce timing differences; this is not a constant-time account lookup.
Password hashes are never included in response serializers.

After migrations, a trusted Linux/WSL operator can run:

```sh
source .venv/bin/activate
python -m flask --app backend/volunteer_scheduler auth create-user --email coordinator@example.org --display-name 'Coordinator'
# Password and confirmation are hidden interactive prompts, never command arguments.
python -m flask --app backend/volunteer_scheduler auth grant-coordinator --email coordinator@example.org --organization-id EXISTING_ORGANIZATION_ID
# Provision an existing legacy identity or rotate credentials:
python -m flask --app backend/volunteer_scheduler auth set-password --email coordinator@example.org
# Periodic housekeeping; deletes only expired login-session metadata:
python -m flask --app backend/volunteer_scheduler auth prune-sessions
```

The CLI requires trusted shell/database access. It is not a privilege available to
ordinary authenticated users. Duplicate users/memberships are rejected; the grant
command does not silently promote or reactivate an existing membership. These CLI
commands remain available for trusted provisioning and credential maintenance. Users
can also register through the public account form described below, and create their
own organizations through the authenticated UI. Membership in an existing organization
still requires an explicit grant. No default account or HTTP administrative route exists.

## Public account registration

`POST /api/auth/register` accepts exactly `display_name`, `email`, `password`, and
`password_confirmation` as a JSON object. Name and email are trimmed, email is normalized
to lowercase ASCII, and passwords are preserved exactly. Names allow 1–200 characters;
emails allow up to 320 characters with basic address syntax validation; passwords require
12–128 characters and an exact confirmation. Unknown fields (including IDs, roles, account
status, membership, profile grants, or hashes) are rejected. The endpoint requires the
same CSRF token and same-origin checks as login. Bodies are limited to 16 KiB before CSRF
processing. Already authenticated users must sign out before registering another account.

Successful registration returns HTTP 201 with the same `{user: ...}` DTO as login and
`Location: /api/auth/me`. `User.set_password` applies the existing salted scrypt policy.
The account and revocable session commit together, and the existing session lifecycle
clears pre-login state and rotates the CSRF secret. The API client discards its old token
before the next mutation. Neither password field nor the password hash is serialized or
stored in browser storage. HTTP 422 returns field validation errors, 409 `email_exists`
returns a duplicate-email error, and 429 includes Retry-After. The database's existing
`uq_users_email` constraint handles concurrent duplicate requests without changing existing
accounts, including inactive and legacy accounts.

The UI at `/#/register` provides password visibility, confirmation, field errors, and a
login link. After registration it opens `/#/organizations`, where an empty workspace
welcomes the user and offers to create their first organization. Only that creation
grants a coordinator membership, scoped to the new organization. Registration itself
creates no memberships, profile grants, volunteer records, or system privileges; matching
contact/profile emails have no effect on access.

No schema change or new migration is required. If the installation is behind the current
schema, apply the existing non-destructive migrations before starting the backend:

```sh
.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
npm run build
```

Restart/deploy the backend and serve the rebuilt frontend using the existing deployment
procedure. `REGISTRATION_RATE_LIMIT='5 per minute;20 per hour'` is optional; the existing
Redis configuration and trusted proxy boundary apply. Invitations, email verification,
and password recovery remain separate future features.

Tests cover successful and concurrent registration, normalized duplicates, required and
invalid fields, confirmation, hashing, automatic login/session rotation, atomic rollback,
logout and login with persisted credentials, organization management, cross-user resource
isolation, privilege-field rejection, CSRF/Origin checks, size limits, and abuse throttling.
Run `python -m pytest backend/tests`, `npm test`, `npm run test:e2e`, `npm run build`, and
`git diff --check`. No command in the test suites opens the developer database.

## Session and CSRF design

Sessions have a fixed **8-hour maximum lifetime**, checked in both the signed
cookie and the database, without sliding renewal. No remember-me cookie is issued.
Login replaces the current browser's server session, clears pre-login cookie state,
and creates a new random token; the CSRF secret rotates too. Logout deletes that
browser's row and clears the cookie, so replaying its old signed cookie fails.
Other browsers remain signed in. ORM password changes and account deactivation
revoke all that user's server sessions. The loader also checks current account
status, so even a direct database deactivation denies subsequent requests.
Raw SQL password changes must explicitly revoke that user's sessions; future
credential administration should use the model/service and never bypass this rule.

Cookies are HttpOnly, SameSite=Lax, host-only, and Path=/. With `APP_ENV=production`,
Secure is mandatory and the cookie uses the `__Host-` prefix. Production startup
rejects absent/short signing keys, debug mode, insecure cookies, and disabled CSRF.
Keep the key outside source control, shared across workers, and stable across
restarts. Rotating it signs all users out. Default `dev` is for local HTTP only.
Use a production WSGI server behind HTTPS, set `TRUSTED_HOSTS`, and configure the
server/trusted reverse proxy to convey the correct external scheme and Host.
The application does not blindly trust `X-Forwarded-*` or install a permissive ProxyFix.
Never run the Flask debugger in production.

CSRF uses Flask-WTF's globally registered synchronizer-token protection. **Every
routed POST/PUT/PATCH/DELETE is protected by default**, including login/logout and
future routes; tests keep protection enabled. Fetch `/api/auth/csrf` using the same
cookie jar and send its signed session-bound token in `X-CSRFToken`. Tokens expire
after one hour. Re-fetch after successful login/logout (which rotate/clear the
secret), or after a `csrf_failed` response. Mutations are never automatically retried.

Unsafe API requests also reject a provided cross-origin Origin or Referer, including
`Origin: null`. HTTPS requests additionally require a same-origin Referer via
Flask-WTF's strict SSL check. Same-origin Vite proxy requests retain their frontend
Host and work over local HTTP. CLI HTTP clients may omit Origin/Referer on HTTP,
but still need the CSRF token; HTTPS CLI clients must supply a matching Referer.
There are no permissive CORS headers. A separate production frontend origin would
require an explicit deployment design for credentials, exact origin allowlists,
cookies, and CSRF; it is not supported by changing CORS to `*`.
All API responses use `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.

## API contracts

All responses are JSON. Errors have `{ "error": "code", "message": "message" }`.

| Method/path | Success | Authentication |
| --- | --- | --- |
| `GET /api/health` | 200 `{status, service}` | Public, unchanged |
| `GET /api/auth/csrf` | 200 `{csrf_token}` | Public, binds token to this cookie jar |
| `POST /api/auth/login` | 200 `{user: {id, email, display_name, status}}` | JSON `{email, password}` plus CSRF |
| `POST /api/auth/logout` | 200 `{status: "ok"}` | Current session plus CSRF |
| `GET /api/auth/me` | 200 `{user: {id, email, display_name, status}}` | Current session |
| `GET /api/organizations` | 200 `{organizations: [...]}` | Active memberships only; empty array allowed |
| `GET /api/organizations/<organization_id>` | 200 `{organization: {...}}` | Active membership in that organization |
| `GET /api/organizations/<organization_id>/memberships/me` | 200 `{membership: {id, organization_id, user_id, role, status}}` | Active membership |

Organization output includes ID, name, description, timezone, and location, with no
rosters or volunteer contact data. Login returns 400 for malformed JSON/field types
and generic 401 `invalid_credentials` for unsuccessful credential verification.
Missing/invalid/expired CSRF or wrong origin returns 403 `csrf_failed`, including
on an otherwise unauthenticated mutation. Unsupported methods still return 405;
unknown routes return 404. Payloads are limited to 1 MiB with a JSON 413 response.

## Authorization conventions for future endpoints

Authentication establishes identity; authorization is checked separately from
current database records on each request. Session role labels and client-supplied
organization IDs/headers never confer permission. No permissions are inferred from
matching contact emails, names, or shared households.

Use `services.authorization`:

- `require_authenticated` / `authenticated_user()` require an active authenticated identity.
- `active_membership(organization_id, roles=None)` requires an active membership;
  `roles={"volunteer"}` can explicitly constrain volunteer-only operations.
- `@require_membership()` checks the route's `organization_id` keyword and sets
  `g.membership`; optionally pass `roles={...}`.
- `@require_coordinator` requires an active coordinator membership in that organization.
- `scoped_resource(Model, resource_id, organization_id)` checks membership and queries
  **both** resource ID and organization, for models with an organization ID column.
  Scope alone does not grant operation-specific permission: combine it with a
  coordinator guard or the profile-access helper when accessing sensitive resources.
- `authorized_profile(organization_id, profile_id)` allows coordinators to manage
  profiles in their own organization, and requires an explicit matching ProfileAccess
  grant for volunteers. A grant to one household member does not grant another.
  Volunteer status affects scheduling, not whether an explicitly authorized profile
  may be managed. This helper remains reserved for future volunteer self-service; the current roster API independently requires coordinator permission.

Place route decorators below Flask's routing decorator. The default policy is:
**401** without valid authentication; **403** for insufficient role inside a known
accessible organization; **404** for missing/unrelated/inactive-membership scopes
or inaccessible profiles/resources. Inaccessible and nonexistent resources return
identical errors to limit cross-organization enumeration. Membership removal,
inactivation, role changes, and grant revocation take effect on subsequent requests.
No organization/roster access is granted just because a user can log in.

## Optional React integration and next milestone

`src/api/client.js` exports `api` and `createApiClient({onUnauthorized})` without
adding another React state store or making requests during import. It sends
same-origin `/api/` requests with session cookies, acquires/submits CSRF tokens,
parses JSON, and throws `ApiError` with `status` and `code`. External paths and paths
escaping `/api/` are rejected before sending credentials. Tokens live only in memory,
not localStorage. Concurrent token fetches are shared. A 401 `authentication_required`
can notify a future login screen through `onUnauthorized`; incorrect credentials
are displayed as login errors. Network/protocol failures are typed errors too.

A future login screen can use:

```js
import { createApiClient } from './api/client.js';
const client = createApiClient({ onUnauthorized: () => showSignedOutState() });
const { user } = await client.login(email, password); // obtains CSRF first
const { user: restored } = await client.currentUser(); // refresh/session restore
const { organizations } = await client.request('/api/organizations');
await client.logout(); // obtains the rotated CSRF token first
```

Use `error.code === 'csrf_failed'` to ask the user to retry an action after token
refresh, rather than blindly retrying mutations. Existing React routes, coordinator
screens, scheduling, and localStorage data remain independent and unchanged.
The React login screen is now available at `/#/login`; authenticated organization
discovery uses `/#/organizations` and each workspace shows real membership details.
The coordinator prototype is isolated at `/#/demo` on the development server only.

Deferred: invitation delivery, password-recovery emails,
email verification, MFA, membership/profile grant administration APIs, organization/event deletion,
and database-backed scheduling/browser-data import. There is no security audit trail yet; production deployment still needs operational
monitoring. Login rate limiting is now implemented as described below.
Live PostgreSQL remains untested. The next milestone should add
availability or assignment services using these guards, with explicit grant-management
policy and authorization tests, while keeping browser migration a separate task.

The CSRF and cookie defaults follow the maintained
[Flask-WTF CSRF documentation](https://flask-wtf.readthedocs.io/en/1.2.x/csrf/) and
[Flask security guidance](https://flask.palletsprojects.com/en/stable/web-security/).

## React workspace development and authentication throttling

From the repository root in WSL:

```sh
source .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
python -m flask --app backend/volunteer_scheduler db upgrade
python -m flask --app backend/volunteer_scheduler run --host 127.0.0.1 --port 5000
# Separate terminal, repository root:
npm run dev
```

Open `http://localhost:5173/#/login` and choose **Create Account**, or sign in with an
existing account. A new account sees a welcome screen with **Create your first organization**.
No CLI provisioning is required. The workspace lists only active database
memberships; no localStorage records are shown. Login preserves an intended
workspace destination, restores the server session across refresh, and reports
network outages separately from unauthorized access. Logout waits for the server
before clearing authenticated state. The Vite development-only demo is at
`/#/demo`; it is absent in production builds and never serves authenticated data.

Flask-Limiter now limits every CSRF-valid login or registration attempt (including successes and
malformed input) by `request.remote_addr`, independent of email/account existence.
Login and registration have separate counters. CSRF runs first and is not exempted.
Limits return JSON HTTP 429 with Retry-After.

| Setting | Development default | Production requirement |
| --- | --- | --- |
| `LOGIN_RATE_LIMIT` | `10 per minute;100 per hour` | Valid positive limits |
| `REGISTRATION_RATE_LIMIT` | `5 per minute;20 per hour` | Valid positive limits; same shared store as login |
| `RATELIMIT_STORAGE_URI` | `memory://` | Explicit `redis://...` or `rediss://...` shared by all workers |
| `API_PROXY_TARGET` (Vite only) | `http://127.0.0.1:5000` | Development/test override only; deployed `/api` routing belongs to the web server |

Production fails startup if a shared Redis URI is missing, limiting is disabled,
or in-memory fallback/error swallowing is enabled. Redis outages fail closed
with a generic server error rather than silently removing the throttle. Redis is
not required for basic development. Install the requirements (including the Redis
client), configure a reachable shared Redis service, and use TLS/authentication
as appropriate. Live Redis integration has not been verified here. Configure a
trusted proxy/WSGI server to supply the genuine remote address; arbitrary
X-Forwarded-For headers are not trusted. Behind the local Vite proxy, all browsers
share the proxy's IP limit. Do not use per-process memory counters in production.

`npm run test:e2e` now starts a temporary-database backend on port 5058 and Vite on
5173, provisions a random test-only account, and runs a real browser login/workspace/
refresh/logout flow. Both ports must be free; existing servers are not reused.
The additional UI failure-state tests intercept API responses in the browser;
the real flow keeps authentication, CSRF, and authorization fully enabled.

## Database-backed organization management

Authenticated users can create organizations from `/#/organizations/new`, including
users with no existing memberships. Creation adds an **active coordinator** membership
for the creator in the same transaction. The organization and membership either both
persist or both roll back. The client cannot supply IDs, owners, roles, or memberships.
Names need not be globally unique; stable organization IDs distinguish workspaces.

| Method | Endpoint | Authorization / result |
| --- | --- | --- |
| GET | `/api/organizations` | Active memberships only; existing response wrapper preserved |
| POST | `/api/organizations` | Authenticated user + CSRF; 201 `{organization, membership}` and Location header |
| GET | `/api/organizations/<id>` | Active membership; `{organization}` |
| PATCH | `/api/organizations/<id>` | Active coordinator + CSRF + current revision; 200 `{organization}` |

Organization representations now include `email`, `phone`, and integer `revision`
in addition to the previous ID/name/description/location/timezone fields. The existing
membership endpoint is unchanged. There is no organization DELETE endpoint.

Create example (send with the same authenticated cookies and `X-CSRFToken`):

```json
{"name":"Neighborhood Volunteers","timezone":"America/Chicago","email":"contact@example.org","phone":"+1 555-0100","location":"Community Center","description":"Local volunteers"}
```

A new organization starts at revision 1. Update only the fields you intend to change:

```json
{"revision":1,"name":"Neighborhood Volunteer Desk","phone":null}
```

The editable allowlist is name, timezone, description, email, phone, and location.
Create requires name and timezone. Names/timezones cannot be null or blank. Optional
fields may explicitly be null (clearing the value); omitted fields remain unchanged
on PATCH. Blank optional strings normalize to null. Text is trimmed. Length limits:
name 200, timezone 100, email 320, phone 40, location 300, description 5000 characters.
Email uses the existing ASCII normalization/basic structure policy, not deliverability
verification. Phone accepts digits and standard international/extension punctuation,
not free text. Timezones use the existing IANA validator. Unknown/prohibited fields,
invalid JSON objects, and invalid revisions are rejected rather than mass-assigned.

Validation returns HTTP 422, for example:

```json
{"error":"validation_error","message":"Check the organization fields.","fields":{"timezone":"Use a valid IANA timezone"}}
```

The API client preserves the field map on `ApiError.fields`; React uses it as accessible
field hints. Authentication failures remain 401, insufficient role in an accessible
organization is 403, and unrelated/inactive-membership scopes are concealed with 404.
CSRF remains required for both mutations. Membership roles are always database-derived.

### Concurrency and timezone rules

Migration `0003_org_revision.py` adds a nonnull positive revision defaulted to 1 for
existing organizations. It uses ADD COLUMN to preserve populated SQLite parent tables
and foreign keys. Apply it explicitly with the existing `flask ... db upgrade` command;
normal startup does not migrate/reset data. Downgrade refuses populated organizations.

PATCH requires the exact revision read by the editor. The service issues a conditional
UPDATE using both organization ID and revision and increments the revision atomically.
A stale update returns HTTP 409 `stale_revision`, leaving all data unchanged. Ordinary
ORM writes also use SQLAlchemy version checking. Raw SQL/bulk writers must follow the
same revision protocol; a writer that deliberately bypasses it is outside this API's
concurrency guarantee. Revision protection is independent of timestamp precision.

Changing timezone is rejected while **any** events exist, including cancelled/past
events. A same-timezone submission is allowed. Timezone rejection rolls back every
field and the revision increment; no event times are modified. SQLite obtains its
write lock before querying events; PostgreSQL locks the organization row with FOR
UPDATE. Future event creation/timezone services must coordinate on that same parent
lock and policy. No event API is introduced by this milestone.

The edit screen is available at `/#/organizations/<id>/edit` to coordinators only.
The workspace shows real organization contacts, timezone, and membership role. A
successful save navigates to fresh database details; returning to discovery fetches
the current list. It never creates/updates a localStorage organization. On a stale
edit, the draft stays visible and save is blocked. “Reload latest organization” loads
the current revision and values while retaining the previous draft in an expandable
comparison, so the coordinator can review and deliberately reapply changes. Network
and validation failures retain typed input. Cancel does not issue a mutation.

Verification commands remain `python -m pytest backend/tests`, `npm test`,
`npm run test:e2e`, `npm run build`, and `git diff --check`. Browser tests use separate
isolated accounts for management, volunteer access, and two-coordinator contention;
the existing local demo scheduling tests still run. No developer credentials or
existing databases are used.

Remaining scope: no deletion/archival policy, membership administration,
event deletion, scheduling service, or browser-data import. Production Redis
requirements still apply. Live PostgreSQL/Redis remain unverified. The next milestone
can extend this service/validation/conditional-update pattern to availability
management with explicit permission and retention policies.

## Coordinator contact and volunteer management

The authenticated workspace now has **Organization overview**, **Volunteers**, and
**Contact accounts** navigation. Every roster endpoint is coordinator-only, including
GET/list operations. Active volunteer memberships and ProfileAccess grants do not
permit roster access. An authenticated non-coordinator in an accessible organization
receives 403; an unrelated/inactive-membership scope receives the same 404 as a
missing resource. Missing authentication returns 401 (unsafe requests first require
CSRF). No volunteer self-service endpoint, invitation, login identity, or access
grant is created by these operations. Contact emails/names never imply access.

For each collection below, GET lists, POST creates, GET `/<id>` retrieves, and PATCH
`/<id>` conditionally edits. There is no DELETE endpoint:

```text
/api/organizations/<organization_id>/contacts
/api/organizations/<organization_id>/volunteers
```

POST and PATCH require the existing cookie session and `X-CSRFToken`. POST additionally
requires a UUID `Idempotency-Key` header. The React form generates one key per creation
request and retains it for uncertain network retries. Same organization + collection
+ key + normalized original payload replays the saved record with 200; first creation
returns 201 and a Location header. Both return `{contact: {...}}` or `{volunteer: {...}}`.
Different values with an already-used key return 409 `idempotency_conflict`. Keys have
no automatic expiry: they remain attached to the record. A replay after an edit
returns the current record without reverting it. Different keys may create similar
records; there is no matching-email/name merge. Internal keys/fingerprints are never
serialized. Unique database indexes also protect concurrent duplicate submissions.

Example contact POST body:

```json
{"name":"Household Contact","email":"household@example.org","phone":"+1 555-0100"}
```

Example volunteer POST body:

```json
{"name":"Individual Volunteer","email":null,"phone":null,"status":"active","contact_account_id":"CONTACT_ID"}
```

Contact representations contain `id`, `organization_id`, `name`, `email`, `phone`,
and `revision`. Volunteer representations additionally contain `status` and nullable
`contact_account_id`. The required name is trimmed, nonblank, and at most 200 characters;
optional email (320) and phone (40) use the same shared validation as organizations.
Blank optional text normalizes to null. Status is exactly `active` or `inactive`.
Creating without a status defaults to active; contacts are optional. Profile/contact
references must belong to the route's organization, with both service validation
and the existing composite foreign key. Cross-scope contact references receive a
field-level validation error without exposing the foreign contact's details.

Unknown body fields, IDs, organization ownership, timestamps, revisions on creation,
and permission/access fields are rejected with structured 422 `validation_error` and
`fields`. Missing PATCH fields remain unchanged; explicit null clears optional text
or the contact association. Required names/statuses cannot be null.

PATCH must supply the current positive integer revision:

```json
{"revision":1,"status":"inactive","contact_account_id":null}
```

Each successful edit uses an atomic UPDATE matching ID, organization ID, and revision,
then increments the revision. Stale updates return 409 `stale_revision`; no values are
overwritten. Both models also enable ORM version checking. Raw SQL/bulk writers must
follow this same revision protocol. Contact edits never rewrite associated profiles.
Reassociation, removal, deactivation, and reactivation preserve profile IDs and explicit
grants; no scheduling assignments are introduced or removed. Future scheduling lifecycle
rules remain a separate milestone.

### Bounded directories and association navigation

List responses are `{contacts: [...], page: {...}}` or `{volunteers: [...], page: {...}}`.
The page contains `limit`, `offset`, `total`, and `has_more`. Default limit is 50, maximum
100; offset is bounded to 0–1000000. Both directories accept literal name search `q`
(maximum 200 characters), with case-insensitive matching subject to the database's
case folding (SQLite is primarily ASCII). Percent/underscore are literal search text,
not wildcard instructions. Results sort by lowercase name then stable ID.
Volunteers support `status=all|active|inactive` and organization-scoped
`contact_account_id=...` filtering. A foreign contact filter returns concealed 404.

The UI uses server-side search/filtering and next/previous controls, never an unbounded
roster download. The contact selector has bounded paging/name search and an explicit
“No contact account” option. Contact detail pages fetch associated volunteers through
the same paginated volunteer endpoint and link to individual profiles. Profiles link
back to their contact. Personal contact fields are not silently populated from a
household record, and a household is not treated as a schedulable person.

Forms show field errors and loading/submission feedback, prevent double submission,
and retain input on errors. Stale edits block saving until a latest-version reload;
the old draft remains available for comparison. If an uncertain create retry uses
changed values, the idempotency conflict asks the coordinator to inspect the directory
before explicitly starting a new creation request. No automatic mutation retries occur.

### Migration, testing, and scope

Apply `0004_roster.py` with the existing command, after backing up deployment data:

```sh
source .venv/bin/activate
python -m flask --app backend/volunteer_scheduler db upgrade
python -m pytest backend/tests
npm test
npm run test:e2e
npm run build
git diff --check
```

The migration adds positive revisions defaulting to 1 plus nullable internal creation
key/fingerprint fields and scoped unique indexes to both roster tables. ADD COLUMN
preserves populated SQLite parents, contact/profile links, and existing ProfileAccess
records with foreign keys enabled. Existing records require no creation key. Downgrade
refuses populated rosters. Fresh upgrade, populated upgrade, schema drift, permission,
idempotency, and simultaneous conditional-write cases are tested on isolated databases.

The browser backend uses temporary data and random passwords. Its login and registration
quotas are raised to 100/minute for parallel regression tests, with authentication, CSRF, and rate limiting
still enabled; development/production defaults are unchanged. Tests cover real household
creation with two individuals, editing, contact removal, filtering, deactivation/reload,
cross-organization rejection, and stale-edit recovery, alongside the existing demo suite.

The localStorage demo, its scheduling algorithm, and stored browser records are unchanged.
Compared with that prototype, the database profile allows a missing contact and currently
supports separate availability, qualifications, groups, and assignment persistence as
described below. Preferred roles remain deferred. No permanent profile deletion,
household login, or self-service delegation is implemented. Live PostgreSQL/Redis
remain unverified. Generation, publication, and volunteer self-service remain later milestones.

## Database-backed events and staffing roles

Active coordinators can now open **Events** from organization navigation, create an
event with staffing roles, edit details/requirements, and cancel/reopen it. All event
GET/list/POST/PATCH routes are coordinator-only. Volunteer-facing opportunity browsing
is deferred; neither volunteer memberships nor ProfileAccess grants expose draft event
information. Existing authentication, CSRF, 403 role checks, and concealed 404 scope
rules remain authoritative. Group management and a read-only scheduling-readiness API
are described below; generation/publication/signup APIs do not exist.

```text
GET, POST    /api/organizations/<organization_id>/events
GET, PATCH   /api/organizations/<organization_id>/events/<event_id>
```

There is no event DELETE or independent role-mutation endpoint. Creation requires the
same UUID `Idempotency-Key` header as roster creation. It uses the same shared identity/
payload-fingerprint helper; events additionally namespace the stored key by authenticated
actor ID. The database unique index scopes that identity to the organization. Equivalent
normalized event/role payloads replay with 200; first creation returns 201 and Location.
Reusing an actor's key with different values returns 409 `idempotency_conflict`. Different
actors' requests do not replay one another. Role order is not significant to the create
fingerprint. Keys/fingerprints are internal and never serialized. Replaying a create
returns the current saved event, without reverting later edits.

Example POST (same-origin cookie session and CSRF header required):

```json
{
  "name": "Community Dinner",
  "description": "Neighborhood meal",
  "date": "2027-07-15",
  "start_time": "09:30",
  "end_time": "12:30",
  "location": "Community Hall",
  "status": "open",
  "priority": "high",
  "roles": [
    {"name": "Preparation", "required_count": 3, "description": "Prepare food"},
    {"name": "Serving", "required_count": 4}
  ]
}
```

Responses use `{event: {...}}`. Each event includes ID, organization ID, editable fields,
integer revision, local date/time strings, organization timezone, aware UTC created/updated
timestamps, roles, and `required_volunteers` (the sum of required counts, **not filled
positions**). Roles include stable ID, name, nullable description, and required count.
No volunteer identities or fictional assignments are returned. Directory results use
`{events: [...], page: {limit, offset, total, has_more}}` and omit full role objects.

Name (200), location (300), date, start/end time, and at least one role are required.
Description is optional (5000 characters; blank/null clears). Default status is draft,
default priority medium. Unknown fields, client ownership/IDs/timestamps, invalid calendar
dates or times, invalid statuses/priorities, and malformed role collections return a
structured 422 `validation_error` with `fields`, including indexed `roles.0.name` errors.
Role names are nonblank (200), descriptions optional (5000), and required counts are
positive integers at most 1000000 (booleans/fractions rejected). Events have 1–100 roles;
role names are case-insensitively distinct by application validation. No assignments or publication fields are introduced. Structured qualification
requirements are now supported as described in the readiness section below.

### Atomic role-delta and revision contract

PATCH requires the latest event revision. Editable event fields may be omitted to
preserve them. `roles` is an explicit **upsert list**, not a replacement collection:

- Existing role updates include that event's stable `id`, name, and required count;
  description is optional and defaults to null for the submitted role.
- New roles omit ID; the server generates it.
- Roles omitted from the payload remain unchanged.
- Removal requires a separate explicit `remove_role_ids` list of distinct existing
  role IDs. A role cannot be both updated and removed in the same request.

Example PATCH:

```json
{
  "revision": 1,
  "location": "Larger Hall",
  "roles": [
    {"id": "EXISTING_ROLE_ID", "name": "Preparation", "required_count": 5},
    {"name": "Cleanup", "required_count": 2}
  ],
  "remove_role_ids": ["ROLE_TO_REMOVE"]
}
```

All role IDs must already belong to this exact event and organization; duplicates or
cross-event/cross-organization IDs are rejected. IDs on initial create are prohibited.
The entire request is validated before persistence. An atomic conditional UPDATE matches
parent event ID, organization, and expected revision before any role mutation. Every
successful edit, including role-only edits, increments the event revision exactly once.
Stale edits return 409 `stale_revision` and leave all fields/roles untouched. Any later
role constraint failure rolls back the event update, removals, and insertions together.
There are no separate role endpoints to bypass the parent revision. Ordinary ORM event
writes also use version checking; raw SQL/bulk tools must follow the same aggregate
revision policy, including when changing roles directly.

The UI confirms removal of persisted roles; unsaved rows can be discarded directly.
Assignment foreign keys now restrict removal of referenced roles (including draft proposals).
The aggregate edit rolls back on a restricted removal, preserving roles and requirements.
There are no implicit reassignment or assignment-deletion side effects.

### Local times and event lifecycle

Date/time fields represent the organization's local wall clock and are never parsed as
browser/host-local instants. API dates use strict YYYY-MM-DD; clock strings use HH:MM or
HH:MM:SS with optional microseconds, without offsets. Responses preserve local values
(time strings normally include seconds). End must follow start on the same date; overnight
intervals remain unsupported. The shared ZoneInfo conversion rejects DST gaps and overlaps
rather than choosing an offset. This validation applies to API edits including role-only
changes, since Core conditional updates bypass ORM mapper hooks.

Event creation coordinates with organization edits on the same parent row: PostgreSQL
uses FOR UPDATE; SQLite acquires a parent write lock then refreshes/revalidates the zone.
Existing organization timezone changes remain blocked once **any** event exists. A
browser in Asia/Tokyo viewing an America/New_York event still sees the saved local date
and time labelled America/New_York; no implicit browser-timezone conversion occurs.

Supported statuses remain draft, open, and cancelled. All transitions among these values
are permitted explicitly, matching the prototype. Draft/open are editable planning states;
open does not publish a schedule. Cancelled events remain stored and can be annotated or
explicitly reopened to draft/open. No completed status is introduced. A transition to
cancelled (or creation initially cancelled) requires JSON `confirm_cancel: true`, plus a
confirmation dialog in React. Unrelated edits preserve status. Roles and event IDs remain
stored after cancellation; no assignments are generated, removed, or notified.

### Directory and UI behavior

Server-side filters compose with bounded pagination (default 50, maximum 100, offset
0–1000000): `q` literal name search (200), `status`, `priority`, `period=all|upcoming|past`,
and inclusive `date_from`/`date_to`. Results sort by date, start time, then ID. Upcoming
means local event date at or after today's date **in the organization's timezone**, and
always excludes cancelled events. Past means local date before today. These are directory
filters, not a scheduling-candidate API; future scheduling must additionally define open
eligibility and other rules. Cancelled history remains available with period=all/past.

The authenticated directory, forms, and detail view use only database records. Forms show
the organization timezone, field/role errors, submission status, and editable role rows.
Stable IDs survive renames/count changes. A stale edit blocks save and offers a latest
reload while retaining the previous draft for comparison. Failed/uncertain creations keep
the idempotency key; a changed-payload conflict requires explicit review before starting
a new request. No automatic mutation retry or last-writer-wins behavior is used.

### Migration and verification

Apply `0005_events.py` explicitly with the usual `flask ... db upgrade`. It adds positive
revision defaults of 1 plus nullable internal creation identity/fingerprint fields and
an organization-scoped unique index. Existing events, roles, IDs, and local times are
preserved using ADD COLUMN with foreign keys enabled. Downgrade refuses populated events.
Migration 0005 adds no domain tables; assignment schemas arrive in 0007. Existing legacy events
with no roles must add staffing requirements before an API edit can satisfy the new
1–100 role policy; no speculative roles are automatically seeded.

Run `python -m pytest backend/tests`, `npm test`, `npm run test:e2e`, `npm run build`, and
`git diff --check`. Tests cover populated upgrades, atomic rollback on role failure,
concurrent parent/role changes, actor-scoped creation retries, DST/calendar validation,
filter composition, and real browser create/edit/remove/cancel/reload flows. Browser
coverage includes a different browser timezone and the unchanged demo scheduling suite.

Deferred: scheduling generation/publication, volunteer event browsing/signup, overnight
events, notifications, event deletion, and completed lifecycle semantics. Live PostgreSQL
and Redis remain unverified. Availability, qualifications, and scheduling persistence now
build on these event contracts as described below.

## Persistent availability, qualifications, and eligibility preview

Coordinators can now manage **Availability** and **Qualifications** from a volunteer
profile, maintain the organization **Qualification catalog**, select requirements in
event-role editors, and run an authoritative **Eligibility preview** for an existing
volunteer and event role. These are preparation/validation tools, not scheduling,
assignment, signup, conflict detection, publication, or a complete volunteer portal.
No prototype localStorage data is imported.

### Relational entities and integrity

Migration `0006_readiness_add_availability_and_qualifications.py` adds five tables:

- `availability_days`: one volunteer's weekday definition or date exception, never
  both. Weekdays use **Sunday=0 through Saturday=6**, matching the prototype. Unique
  constraints prevent duplicate weekdays or exception dates per volunteer. A day
  row with no intervals explicitly means unavailable.
- `availability_intervals`: same-day start/end times belonging to a scoped day.
  Checks require end > start; unique constraints reject duplicate intervals.
- `qualifications`: organization-scoped stable definitions with name, description,
  revision, and the existing idempotent creation metadata. Names normalize by
  trimming/collapsing whitespace and Unicode casefolding into `normalized_name`;
  a database unique constraint applies per organization.
- `volunteer_qualifications`: unique volunteer/qualification associations.
- `role_qualifications`: unique role/qualification requirement associations.

Composite foreign keys enforce organization consistency for days, intervals, profiles,
roles, and qualifications even when frontend validation is bypassed. All references use
RESTRICT rather than broad cascades. Definitions cannot be deleted through the API.
Removing current availability intervals, exceptions, or qualification associations is
an explicit transactional configuration change; it does not delete volunteers, event
roles, users, or qualification definitions. Unchanged day and association IDs are retained.
No historical certification/revocation audit trail is implemented yet.

Qualifications are **coordinator-attested**. No independent verification, certificates,
expiration, or renewal workflow is claimed. The association records have their own stable
IDs and UTC timestamps so later migrations can add verification/expiry attributes without
replacing the relationship model. Ordinary volunteers cannot grant themselves anything.
Matching names/emails and ProfileAccess grants confer no coordinator authority.

The event-role table gains nullable `eligibility_description` and boolean
`eligibility_reviewed` defaulting to false. Existing role descriptions remain informational;
no existing text is silently converted into a mandatory requirement or marked verified.

### Availability semantics and timezone policy

The API stores local wall-clock intervals in the organization's IANA timezone:

1. An exception for the exact local event date **replaces**, rather than augments,
   the recurring rule. Empty exception intervals mean unavailable for the entire date.
2. Otherwise use that weekday's recurring intervals. If no recurring day definitions
   exist and there is no exception, availability is **unknown**, not available.
3. Once any recurring day is defined, omitted weekdays are unavailable. Empty defined
   weekdays explicitly preserve unavailability, including an entirely unavailable week.
4. One interval must cover the complete event, including endpoints. Adjacent intervals
   are allowed but never merged; two adjacent intervals cannot jointly cover an event.
5. Inactive volunteers are unavailable and unqualified regardless of other settings.

The service validates strict calendar dates and offset-free clock times using the event
utilities, rejects overnight/invalid ranges and overlaps, and sorts intervals. Date
exceptions reject nonexistent/ambiguous DST endpoints. Recurring intervals have no fixed
date, so their clock values are generic; evaluation uses the event's already validated
local date/time, not the browser/server timezone. No assignment commitments are considered.

Compared with the prototype, explicit unavailable recurring days are preserved as rows
rather than being indistinguishable from an empty weekly list. Overlaps are now rejected,
and impossible calendar dates are strictly rejected. Exception precedence and single-
interval coverage remain unchanged. Overlap checks, calendar validity, and timezone/DST
validation are application-level safeguards (SQLite lacks portable interval exclusions
and strict date types); parent revision checks serialize API edits. Database checks still
enforce day-kind/weekday validity, interval ordering, uniqueness, and scoped references.
Raw SQL writers must use the same normalization, validation, and revision policies.

Organization timezone changes are now blocked while **events or availability definitions**
exist. Availability writes coordinate on the same organization row and revalidate its
latest timezone under the write lock, preventing a concurrent timezone edit from silently
reinterpreting saved data. Clearing all availability definitions can restore the ability
to change timezone if there are no events. Empty explicit day definitions still count.

### API contracts and collection concurrency

All endpoints below require an active coordinator membership in the organization. Existing
401/403/concealed-404 behavior and CSRF protection apply; even ProfileAccess does not allow
volunteer self-service in this milestone. The services remain separate from route guards
so explicit self-service authorization can be introduced later without duplicating rules.

| Method | Organization-scoped path | Purpose |
| --- | --- | --- |
| GET/PATCH | `/volunteers/<id>/availability` | Read/replace weekly days and/or exception collection |
| GET/POST | `/qualifications` | Paginated catalog / idempotent definition creation |
| GET/PATCH | `/qualifications/<id>` | Definition details/edit with its revision |
| GET/PATCH | `/volunteers/<id>/qualifications` | Read/replace coordinator-attested qualification set |
| GET | `/events/<event_id>/roles/<role_id>/requirements` | Current requirements and parent event revision |
| GET | `/volunteers/<id>/eligibility?event_id=...&role_id=...` | Availability and qualification preview |

Prefix each path with `/api/organizations/<organization_id>`. Qualification catalog paging
and `q` search follow the existing 50/default, 100/maximum and bounded offset convention.
POST definitions require a UUID Idempotency-Key and use the shared actor-scoped helper.
The only writable definition fields are name (200) and description (5000); PATCH needs
its current revision. Duplicate normalized names return 409 `duplicate_qualification`.
Canonicalization is performed by the API; raw database writers must supply canonical keys.

Availability PATCH example:

```json
{
  "revision": 1,
  "weekly": [{"weekday": 1, "intervals": [{"start_time":"09:00", "end_time":"12:00"}]}],
  "exceptions": [{"date":"2027-07-15", "intervals": []}]
}
```

GET returns revision, timezone, weekly definitions, and exceptions. Response day IDs are
informational; write bodies contain only weekday/date and intervals. Each supplied section
is a **complete replacement** of that section; an omitted section is preserved. To remove
an exception and restore recurrence, submit the exceptions array without that date (or
`exceptions: []` to clear all exceptions). To mark a weekday unavailable, retain its row
with `intervals: []`. To reset recurring availability to unknown, submit `weekly: []`.
Limits are seven weekdays, 366 exceptions, and 24 intervals per day.

Volunteer qualification PATCH example:

```json
{"revision":2,"qualification_ids":["QUALIFICATION_ID"]}
```

GET returns the volunteer revision, IDs, and definition names/descriptions. An empty list
removes the associations. Up to 100 distinct, organization-owned IDs are allowed; null,
unknown, duplicate, and foreign IDs are rejected. Names supplied by React are never proof.

Availability and qualification-set updates use the **same volunteer revision as roster
editing**, via atomic conditional UPDATE before collection writes. Qualification definitions
have their own revision. Stale updates return 409 and all collection changes roll back.
Changing availability cannot silently overwrite a simultaneously edited contact/status or
qualification set. Validation failures leave revision, definitions, and associations intact.

Role requirements remain part of the existing event aggregate PATCH contract:

```json
{
  "revision":3,
  "roles":[{
    "id":"ROLE_ID", "name":"Serving", "required_count":2,
    "required_qualification_ids":["QUALIFICATION_ID"],
    "eligibility_description":"Food safety certification required",
    "eligibility_reviewed":true
  }]
}
```

Omitting a role's qualification set preserves existing associations on update; `[]` explicitly
clears it. Foreign IDs are rejected. All role/requirement changes share the parent event
revision and transaction, including creation and explicit removal. There is no standalone
role requirement mutation endpoint. Removing a role explicitly removes its requirement links
in the same transaction, preserving the definitions and unrelated roles/volunteers.

### Eligibility evaluation and UI

`services/evaluation.py` contains pure functions with no Flask or database queries. The
preview service loads scoped authoritative records and returns availability/qualification
booleans, reason codes and messages, missing qualification IDs/names, and a combined
`eligible` flag that means **only available and qualified**. No requirements means no
qualification restriction; otherwise every required ID must be held. Inactive volunteers
fail both checks. Cross-organization/profile data is rejected before evaluation.

General role descriptions are informational. Dedicated eligibility notes are conservative:
nonblank notes remain **needs_review** until there is a nonempty structured requirement set
AND the coordinator explicitly confirms all notes have been translated into that set.
Editing eligibility notes or changing the selected requirements resets the UI review
confirmation; API edits that omit an explicit renewed confirmation reset it too.
This is deliberately stricter than the prototype, where any explicit tags could suppress
unresolved text. Clear/move informational text into the general description instead of
marking unsupported requirements satisfied. Confirmation is not independent certification
verification. No keyword matching or frontend labels determine eligibility.

The preview UI selects a persisted event/role and displays the server's explanations,
including unknown availability, incomplete coverage, missing qualifications, inactive
volunteers, and unresolved eligibility notes. It does not check event lifecycle, assignment
conflicts, signup requests, or guarantee selection. Cancelled/draft events may be inspected
by coordinators for planning; a positive preview does not make them scheduling candidates.

The availability editor supports multiple weekday intervals, explicit unavailable days,
exception creation/editing/removal, timezone labels, validation, saving feedback, and stale-
edit reload with a previous-draft comparison. Qualification pickers use paginated catalog
requests and preserve selections from other pages. After a qualification conflict reload, coordinators can explicitly restore the previous
unsaved selection for review before saving; restoring never submits it automatically.
Volunteer qualification and event role editors use the existing API client and revision safeguards; no credentials or new data are
stored in localStorage. Browser coverage uses a different browser timezone from the org.

### Migration and verification

```sh
source .venv/bin/activate
python -m flask --app backend/volunteer_scheduler db upgrade
python -m pytest backend/tests
npm test
npm run test:e2e
npm run build
git diff --check
```

Migration 0006 creates the new tables and adds safe defaults to existing roles without
rewriting/deleting volunteers, events, or roles. Fresh and populated upgrades are tested
with SQLite foreign keys enabled. Downgrade is deliberately restricted to empty readiness
and event-role data to avoid destructive SQLite parent-table rebuilds. Live PostgreSQL and
Redis remain unverified; portable foreign keys/checks and PostgreSQL DDL compilation are
covered. No automatic database reset, prototype import, generation, signup, waitlists,
publication, or volunteer portal is implemented. Scheduling persistence and group integrity
now extend this foundation below.

## Scheduling foundation

This section describes milestone 0007. The complete workflow and updated API capabilities
are documented under [0008](#complete-scheduling-workflow-0008).

Apply migration `0007_scheduling` with `python -m flask --app backend/volunteer_scheduler db upgrade`
before starting Flask/Vite. It adds seven tables, plus a unique role `(organization_id,
event_id, id)` index before installing dependent foreign keys. Existing availability,
qualifications, events, roles, IDs, revisions, and organization-local times are preserved.
No data import or reset occurs. Empty schemas can downgrade/upgrade; downgrades refuse
populated scheduling tables or event roles before removing any scheduling table.

### Group and readiness API contracts

All routes require an active organization coordinator. Anonymous requests return 401;
active volunteer members return 403; unrelated/inactive memberships and foreign record IDs
are concealed with 404. Unsafe requests retain session CSRF and Origin/Referer validation.
These permissions do not come from contact accounts or profile access grants.

```text
GET, POST            /api/organizations/<org>/groups
GET, PATCH, DELETE   /api/organizations/<org>/groups/<group>
GET                  /api/organizations/<org>/scheduling
```

Group creation requires a UUID `Idempotency-Key` (scoped to organization and actor):

```json
{"name":"Shared transport","description":"Arrive together","member_ids":["profile-a","profile-b"]}
```

Responses wrap `group` with stable `id`, `name`, `description`, `revision`, `archived`,
`member_ids`, and `members` (`id`, `name`, `status`). Creation is 201; an identical retry is
200, even after later membership changes/removal. A changed payload under the same key is
409 `idempotency_conflict`. Member order does not change request identity. No fields other
than name/description/member_ids are accepted. PATCH includes the current integer `revision`
and at least one editable field; omitted members are preserved. Successful edits increment
revision; stale revisions return 409 `stale_revision` without partial membership changes.
Membership lists require 2–100 distinct same-organization profiles; inactive members may
remain grouped, but cannot be assigned. A unique database constraint allows one current
group per volunteer. Names are required (200 characters); descriptions allow 5000.

DELETE sends `{"revision":2}` and returns 204. It archives the group and a membership
snapshot, removes current membership links, and revokes current separation decisions in the
same transaction. Profiles and historical group IDs remain stored. Removed groups cannot
be edited or reactivated; members may join a new group. GET detail can show an archived
group; directory/profile membership queries list current groups only. Directory parameters:
`q` (literal name substring, max 200), `limit` (1–100, default 50), `offset` (0–1000000),
and optional `volunteer_id` (must exist in scope). Responses include `groups` and the usual
`page` object. No automatic retry of unsafe requests occurs.

GET `/scheduling` is read-only: timezone, active volunteer/open event/qualification/group
counts, draft count, the latest 50 drafts (`id`, `revision`, `stale`), current published
assignment count, `published_needs_review`, structured `published_issues`, and false
`generation_available`/`publication_available` flags. React **Groups** supports member
selection/search/pagination, detail/profile links, editing, conflict reload with preserved
drafts and explicit restoration, and confirmed removal. **Scheduling** connects the real
preparation screens and reports saved state. Neither screen fabricates scheduling results.

### Persistence and transactional rules

| Model/table | Responsibility |
| --- | --- |
| SchedulingGroup / scheduling_groups | Required-together policy, revision, creation identity, removal snapshot |
| SchedulingGroupMember / scheduling_group_members | Current scoped membership; one group per profile |
| ScheduleDraft / schedule_drafts | Actor, draft/superseded/published status, revision, captured input snapshot/fingerprint, review/publication metadata |
| ScheduleDraftEvent / schedule_draft_events | Explicit selected events, scoped to draft and organization |
| ProposedAssignment / proposed_assignments | Proposed placements, scoped to selected event, event role and profile |
| PublishedAssignment / published_assignments | Current placements, source draft/event, publishing coordinator and timestamp |
| GroupSeparationOverride / group_separation_overrides | Draft/published acknowledgment, group revision, exact member/present sets, coordinator, reason, acknowledgment/revocation times |

Composite foreign keys enforce organization boundaries and ensure a role actually belongs
to the assigned event. Unique constraints reject duplicate person/event placements within
a draft and within current published assignments. Scoped membership foreign keys protect
actor identity; runtime services also require an active coordinator. Checks enforce draft
status, override stage, positive revisions, and nonblank reasons/names. Partial unique indexes
allow only one unrevoked draft decision per draft/group/event, and one published decision
per group/event. All references use RESTRICT; deleting a referenced role fails atomically.

Cross-row rules require **transactional application validation**, not simple SQL checks:
minimum group size, inactive/closed lifecycle policy, role capacity, single-interval full-event
availability, all required qualifications, unresolved eligibility notes, overlapping commitments,
and acknowledgment applicability. `validate_assignments` reuses the existing evaluation
functions and returns structured codes/messages (`invalid_reference`, `capacity`,
`duplicate_position`, `event_not_open`, `inactive_volunteer`, `availability`, `qualification`,
`overlap`, `group_separation`). Only incomplete groups may be acknowledged; other violations
cannot be bypassed. No assignment is required just to fill every capacity: partial staffing
is allowed. Events must be Open, volunteers active, and intervals on the same organization-local
date overlap only when `start < other_end` and `end > other_start`; touching endpoints are valid.

Internal `create_draft(org, event_ids, actor)` stores an empty draft for 1–500 distinct Open
same-organization events. `save_proposal(org, draft_id, expected_revision, assignments, actor)`
validates explicit placements and atomically replaces proposals under a draft revision.
These are integration services, **not generation or public manual-adjustment endpoints**.
They never write published assignments. Validation failure rolls back both placements and
revision. Changes in actual source rows/revisions produce a SHA-256 fingerprint mismatch;
a stale/non-draft proposal cannot be saved. The snapshot conservatively covers the entire
organization, including unselected inputs and published decisions; unrelated organization
changes do not affect it. Draft/proposal edits do not themselves change source fingerprints.

All current scheduling-input writers and proposal services serialize on the same organization
row, with a harmless parent UPDATE for SQLite and row locks on PostgreSQL. This protects
validation and snapshot capture against cooperative writers; future engine/manual/publication
services must acquire that lock before reading or mutating inputs. Direct SQL/import writers
must follow the same transaction protocol and validation rules. Database constraints alone
do not enforce capacity, active coordinator roles, or acknowledgment JSON semantics.

Membership changes/removal permanently revoke both draft and published separation decisions.
Restoring an earlier membership list does not revive them. Renaming a group alone preserves
applicability to identical member/present sets, while the revision still makes drafts stale.
The reason and deciding coordinator remain stored for future review. Manual acknowledgment
creation/approval is deliberately deferred with generation/publication.

`publication_context(org, selected_event_ids)` returns current assignments and active published
decisions outside the selection. Proposal validation considers those retained assignments for
capacity/overlap conflicts. A future subset publisher must replace **only selected events**,
preserve outside records/decisions, revalidate inside decisions, and publish atomically under
the same lock and revisions. No publication writer is implemented in this milestone.

Existing published assignments block volunteer inactivation, moving an event out of Open,
and shrinking capacity below current occupancy (409 `published_assignment_conflict`, whole
edit rolled back). Other input edits preserve published rows and readiness revalidates them
against current availability, qualifications, time conflicts, lifecycle, and group decisions.
There is no implicit unassignment or automatic republishing. A flagged schedule requires the
next milestone's review/publication workflow.

### Verification and next milestone

Run the five regression commands above. Focused coverage includes groups, authorization,
CSRF, member/assignment foreign keys, duplicate/capacity rejection, atomic rollback, draft/
published separation, snapshot invalidation, permanent acknowledgment revocation, retained
outside commitments, and real concurrent group/proposal/input writers on temporary file SQLite.
Fresh and populated readiness-to-scheduling migrations, metadata equivalence, PostgreSQL DDL
compilation, and guarded downgrade are covered. Browser tests cover real persisted group
creation/edit/removal, stale-edit recovery, profile membership, and read-only readiness;
existing availability/qualification/browser-timezone tests remain in the full suite.
Live PostgreSQL concurrency and Redis are not verified.

The next milestone should implement engine generation, manual adjustments/acknowledgments,
and publication **together**, with transaction/concurrency tests for stale input rejection,
subset retention, publication failure rollback, and simultaneous input/decision writers.
Volunteer self-service, signup/waitlists, notifications, reporting, advanced group types,
qualification expiration/verification, and elaborate schedule history remain deferred.

## Complete scheduling workflow (0008)

The authenticated **Scheduling** screen now implements generation, review, manual changes,
group exception approval and transactional publication. This supersedes the workflow
boundaries in the foundation milestone above. Existing data and the development prototype
remain independent. Apply migration `0008_workflow` with:

```sh
source .venv/bin/activate
python -m flask --app backend/volunteer_scheduler db upgrade
```

0008 adds `event_exclusions` (22 domain/session tables total): two scoped event foreign keys,
canonical pair ordering, and uniqueness. Fresh and populated upgrades preserve drafts and
published rows; downgrade refuses populated scheduling data before dropping tables.

### Scheduling strategy and constraints

`services/engine.py` is deterministic greedy business logic; `services/workflow.py` supplies
real database inputs and the shared validator. Events sort by High/Medium/Low, local date,
start time, then ID. Required-together groups form atomic units. Existing placements get
preference, followed by average existing workload and stable volunteer IDs. Within a unit,
people with fewer eligible roles go first; roles prefer a valid previous placement, then ID.
Failed units are discarded as a whole. Capacity can remain unfilled. This does not search
all permutations or prove optimality: a flexible singleton can consume a role that a later
person needs, even when another allocation could fill both. Shared JavaScript/Python fixtures
exercise this limitation and priority/group behavior. Workload uses current assignments only;
there are no invented preference or historical fairness credits. Role preferences remain
unrepresented and unused. Prototype explicit event exclusions now have persistent support.

Every assignment must satisfy availability in one complete interval, all stable qualification
IDs, conservative descriptive eligibility review, lifecycle, role capacity, one position per
person/event, time overlaps, and explicit event exclusions. An exclusion prevents a person
from serving both events even at different times; different volunteers may serve them.
Required-together separation is the only overridable rule. No other hard constraint can be
approved away. Only Open events with roles whose organization-local end time is still in
the future appear in generation; ongoing events may be included until they finish.

### API contracts

All routes below use `/api/organizations/<org>/scheduling`, active coordinator authorization,
private session access, CSRF/Origin checks for writes, and existing scoped 403/404 behavior.

| Method/path | Contract |
| --- | --- |
| GET `/events` | Eligible persisted events with role capacities |
| POST `/drafts` | `{event_ids:[...]}`, UUID `Idempotency-Key`; returns `{draft}` |
| GET `/drafts/<id>` | Saved proposal, selected events/roles, people, issues, approved exceptions, revision/status/audit metadata |
| PATCH `/drafts/<id>` | `{revision,assignments:[{event_id,role_id,volunteer_id}],acknowledge_groups?:true,reason?:string}` |
| GET `/drafts/<id>/candidates?event_id=...&role_id=...&replace_id=...` | Scoped people and structured blocking/overridable explanations; optional replaced proposal ID |
| POST `/drafts/<id>/publish` | `{revision,approve:true}`; explicit approval required, returns published run |
| GET `/published` | Current placements, source draft/publication timestamps, role coverage inputs, people and applicable published decisions |
| GET `/exclusions` | Current `{revision,pairs:[[event_id,other_id]]}` |
| PATCH `/exclusions` | Same shape; atomically replaces up to 500 scoped distinct pairs using organization revision |

The original GET root returns readiness counts, published validation warnings and latest
50 active draft links; capability flags are now true. Draft selections accept 1–500 distinct
eligible events. Generation stores one run per organization/actor/UUID request identity and
normalized request payload. A retry returns that run; a changed request under the same key
is rejected. Existing drafts are preserved by default. Explicit regeneration additionally
sends `replace_draft_id`, its `revision`, and `confirm_discard:true`; it archives the prior
run as superseded and creates a new proposal in one transaction. Old decisions stay recorded.

PATCH replaces the explicit proposal atomically and increments its revision. Remove by
omitting a placement, replace by changing its volunteer, or add a new placement. Invalid
changes leave proposals, decisions and revision untouched. New group separations return
`group_acknowledgment_required` with exact event/group issues. The UI then requires an
exception reason and a separate confirmation checkbox before retrying. Decisions bind the
actual member/present sets and coordinator. Changed placements revoke obsolete approvals;
returning to an old placement cannot revive a revoked row. Draft refresh restores saved
manual changes. Stale edit/input failures require reload or explicit regeneration.

### Publication, concurrency and lifecycle

Generation, edits, exclusions and publication acquire the shared organization writer lock
before reading inputs. PostgreSQL uses a parent UPDATE and FOR UPDATE row lock; cooperative
input writers take the same lock. SQLite uses the parent write lock. Live PostgreSQL concurrency
is not verified; DDL compilation is covered. Snapshot reads refresh cached ORM objects.
The conservative whole-organization fingerprint detects input changes, including other
publications and exclusions, even outside the selection. There is no hidden rebase.

Publication checks active coordinator identity, current draft revision, fresh inputs, current
event eligibility, every assignment, retained outside commitments and exact group decisions.
It revokes obsolete published approvals only for selected events, replaces only those current
placements, copies approved decisions to published records, and records reviewer/time/status.
All writes commit together; failure rolls back deletion, insertion, decisions and draft state.
Unrelated assignments and approvals are retained. Competing publications serialize; the
second stale draft fails. Repeating a successful publication with its original revision and
explicit approval returns the already-published run without repeating effects. Draft proposals
and both old/new decisions retain approval history; no broad reporting system is added.

Changing availability/qualifications/event times/groups leaves published rows present and
shows meaningful validation warnings. Group changes permanently revoke affected decisions.
Existing guards block volunteer deactivation, event closure/cancellation, or capacity shrink
incompatible with published occupancy; referenced roles cannot be deleted. There is no
implicit reassignment or unpublication. Review a new run and republish the selected events.

### Coordinator walkthrough and verification

Provision a coordinator, organization, active volunteers and Open future events. Confirm
availability and qualifications in existing profile screens; configure role requirements and
groups. Open Scheduling, choose events and Generate proposed schedule. Inspect filled/unfilled
roles, open candidate explanations, then add, remove or replace people. Explicitly confirm
any permitted separation with a reason. Approve the proposal including vacancies and publish.
Refresh to verify current published assignments. Select events for a new run, review and
republish to revise that subset. Event/volunteer links and the volunteer summary support review.

Run `python -m pytest backend/tests`, `npm test`, `npm run test:e2e`, `npm run build`, and
`git diff --check`. Coverage includes shared policy fixtures, persisted manual changes,
rollback injection, simultaneous publications, retries, stale inputs, scoped APIs/CSRF,
populated migration and a real browser generate/adjust/approve/publish/subset-revision flow.
The baseline uses repeated authoritative validation and is intended for modest coordinator
rosters; large-scale optimization and live PostgreSQL/Redis verification remain future work.
Recommended next: a limited volunteer-facing view of published commitments and operational
PostgreSQL validation before expanding signup, notifications or reporting.

## Volunteer portal MVP (0009)

The authenticated organization workspace now links to a separate volunteer dashboard.
An active organization membership plus **explicit ProfileAccess** is required for every
selected profile, including when a coordinator opens the volunteer view. Existing coordinator
management routes retain their broader coordinator authorization. Contacts, emails and names
never authorize profiles. A user's multiple granted profiles appear in a selector; unrelated
profiles, private roster/contact information, draft schedules and coordinator-only eligibility
notes are not returned by portal DTOs. Event descriptions are treated as public instructions;
role descriptions and raw eligibility notes remain coordinator-only.

### Setup and practical walkthrough

Apply the migration and provision existing accounts as a trusted local operator:

```sh
source .venv/bin/activate
python -m flask --app backend/volunteer_scheduler db upgrade
python -m flask --app backend/volunteer_scheduler auth create-user --email volunteer@example.invalid --display-name 'Volunteer Test'
python -m flask --app backend/volunteer_scheduler auth grant-volunteer --email volunteer@example.invalid --organization-id YOUR_ORGANIZATION_ID
```

The password is prompted securely. Membership provisioning does not grant any profile access;
existing memberships require explicit administrative review rather than automatic conversion.
Use a coordinator provisioned through the existing `grant-coordinator` command. For isolated
browser verification, the test server automatically creates portal-coordinator and portal-volunteer
accounts in portal-org with a random per-run password; it never opens the developer database.

1. As coordinator, open a volunteer profile, choose an existing active organization member,
   and click **Grant profile access**. Revocation requires confirmation. Records capture the
   acting coordinator and target member/profile. Availability and access edits share the profile
   revision; stale edits return 409 and require reload before retry.
2. As volunteer, sign in, open the organization and choose **Open volunteer dashboard**. Choose
   a profile when several are delegated. No grants shows instructions to contact a coordinator.
3. Open **My Availability** to confirm weekly intervals or date exceptions. Empty exceptions
   block a date; removing an exception restores weekly rules. Organization-local times, interval
   validation and conflict recovery use the established editor and backend service.
4. Browse **Opportunities**. Each role shows staffing demand and availability/qualification
   explanations. Submit a request for an eligible role. It is Requested, not Confirmed. Use
   **My Requests** to review history or confirm withdrawal; an explicit new request may be made
   after withdrawal. Requests are not a reservation of capacity or automatic assignment. Roles already filled
   by published assignments do not accept new requests; requests pending before publication
   remain in history for coordinator review.
5. As coordinator, open event details to review requests, then use Scheduling to generate,
   review and publish. Hard rules remain authoritative and requests may remain unselected.
6. As volunteer, refresh **My Assignments** to see only your published commitments. Changes to
   availability, eligibility or conflicting event times show attention warnings and coordinator
   contact information. Contact the coordinator to change a confirmed assignment; neither
   request withdrawal nor availability editing unassigns anyone.
7. Revoke profile access as coordinator. The volunteer's next request to that profile is
   denied, including availability edits and request submission/withdrawal. Other grants remain.

### Models, integrity and transactions

Migration `0009_portal` adds `volunteer_requests` and `profile_access_decisions` (24 total
registered tables). Existing ProfileAccess grants are preserved without fabricating historical
actors. Access decisions are append-only application records of actual grant/revoke changes;
current access continues to come from ProfileAccess, not the audit log. No self-grant API exists
for volunteers. Recipients must be existing active members and active accounts when granted;
coordinators may revoke grants for members/accounts that later become inactive.

Requests reference an organization, event/role tuple, profile and submitting/withdrawing
membership using composite RESTRICT foreign keys. A partial unique index enforces one active
request per profile/event/role. Withdrawals retain the original request, requester, creation
identity, withdrawal time/actor and revision. A separate new request after withdrawal creates
a new history record. It never changes PublishedAssignment. Referenced staffing roles cannot
be deleted while request history references them; the event edit fails atomically.

Request submission uses an actor/organization-scoped UUID Idempotency-Key and normalized
payload fingerprint. Identical successful retries return the same record, including its
withdrawn status if it was subsequently withdrawn. A changed payload under that key is 409.
A different key for an already-active request is rejected with 409 `request_exists`; it does
not create an unrecorded successful retry identity. Confirmed placement at the same event
also rejects a new request. Withdrawal uses revision checks plus `confirm:true`; repeating
an already-completed withdrawal with its original/current revision has no additional effects.

Grant changes, requests, withdrawals and self-service availability edits acquire the same
organization writer lock used by generation/publication. Profile grants are rechecked after
acquiring the lock for unsafe self-service operations, so concurrent revocation cannot leave
an unchecked write behind it. Membership/session checks remain authoritative on every route.
Availability edits retain the shared volunteer revision/CAS and all existing validation. There
are no automatic retries of unsafe client requests and no credentials/data in localStorage.

### Portal API contracts

Prefix: `/api/organizations/<org>`. All portal operations require an active membership and
explicit grant to the referenced profile. Inaccessible resources are concealed with 404;
coordinator-only routes return 403 to volunteer members. Unsafe routes retain CSRF/Origin,
session revocation and field allowlists. Portal read responses omit private roster fields.

| Method/path | Contract |
| --- | --- |
| GET `/portal/profiles` | Only granted profiles: id/name/status |
| GET `/portal/profiles/<profile>` | Profile/organization, upcoming Confirmed assignments, recent request history and attention warnings; contact email/phone and timezone |
| GET `/portal/profiles/<profile>/opportunities` | Upcoming Open events/roles; public descriptions, demand/unfilled counts, eligibility feedback, Requested/Confirmed indicators; `q` max 200, `limit` 1–50 default 20, `offset` 0–1000000 |
| GET `/portal/profiles/<profile>/requests` | Request/withdrawal history; 50 per page, `offset` and `has_more` |
| POST `/portal/profiles/<profile>/requests` | UUID Idempotency-Key, `{event_id,role_id}` only; 201 created, 200 identical retry |
| PATCH `/portal/profiles/<profile>/requests/<request>` | `{revision,confirm:true}` withdraws consideration, preserves confirmed assignments |
| GET/PATCH `/portal/profiles/<profile>/availability` | Existing availability contract and revision/interval validation; no qualification fields |
| GET/PATCH `/volunteers/<profile>/access` | Coordinator only; GET revision/grants, PATCH `{revision,user_id,action:"grant"|"revoke"}` |
| GET `/access-members` | Coordinator-only active member picker, 50 per page, offset/has_more |
| GET `/events/<event>/requests` | Coordinator-only request history with profile name, role and status |

The dashboard includes the 200 most recent history entries for immediate status; the dedicated
request-history endpoint pages through the full history. Upcoming opportunities calculate active
request/confirmed indicators independently of that history window. Event descriptions/public
instructions are plain text; portal users cannot read raw role eligibility notes, grant audit
records, unrelated profiles, assignment participants or scheduling drafts. No volunteer API
modifies qualifications, org settings, published assignments or coordinator scheduling decisions.

### Request-aware scheduling and regression coverage

Pending requests are **soft preferences**. Event priority, valid existing placements and current
workload remain first. Otherwise a unit with pending event requests sorts before an equally
ranked unit; requested roles follow valid previous roles and precede stable role IDs. Groups
remain atomic, and every tentative placement still passes the existing hard validator.
No missing fairness/preference data is invented. Requests are part of the whole-organization
input fingerprint, so submission/withdrawal makes existing drafts stale. Availability and
qualification changes may make a pending request ineligible without deleting its history.

Existing tests for duplicate placements, role capacity, groups, proposal rollback, concurrent
publication, stale inputs and unrelated publication/approval retention remain in the regression
suite. Added coverage checks profile delegation/revocation, multiple profiles, private assignment
visibility, authorization/CSRF, request retries and concurrent duplicates, withdrawal preserving
published assignments, eligibility/scope rejection, self-service staleness, soft preferences,
manual capacity/overlap validation, legacy grant migration and CLI membership without access.
Playwright exercises grant, volunteer request/withdraw/re-request, availability editing,
coordinator review/publication, confirmed visibility and revocation with isolated browser users.

Run all five standard commands: `python -m pytest backend/tests`, `npm test`,
`npm run test:e2e`, `npm run build`, and `git diff --check`. Fresh migration/metadata checks,
a populated 0008-to-0009 upgrade, SQLite foreign keys, and PostgreSQL DDL compilation are tested.
Live PostgreSQL concurrency and Redis remain unverified. Large roster optimization,
invitations, password recovery, independent qualification verification,
and broad reporting remain outside this MVP. Notification delivery is implemented below. Recommended next: operational PostgreSQL
validation and deployment/account-recovery planning before onboarding real volunteer groups.

## Notifications (0010)

Notifications is a coordinator-only communication workspace in the authenticated UI. It includes
history, search/sort/status/channel/type/event/date filters, notification and recipient details,
personalized previews, draft editing/deletion, organization templates, and organization settings.
Summary counts come from database records; simulated communications never count as sent.
The separate development-only localStorage prototype is unchanged. The authenticated Reports section
is implemented below and reads these existing communication records without invoking providers.

### Using notifications

1. Create an account and organization, then add volunteer profiles. Enter an email address directly
   on each profile for email. SMS requires both an international `+countrycode` phone number and
   the explicit **This volunteer has agreed to receive SMS notifications** preference. Record email
   opt-outs by disabling **Email notifications enabled**. Household/contact-account association
   does not imply communication permission, and contact-account addresses are not inherited.
2. Open **Notifications → New Notification**. Choose Assignment Confirmation, Event Reminder,
   Schedule Change, Event Cancellation, Replacement Request, or Custom Announcement. Choose a
   starting template, customize its plain-text subject/message, and select email, SMS, or both.
3. Combine individuals, active groups, event assignments, position assignments, all active volunteers,
   and eligible unassigned replacement candidates. An event/position selection for message context
   is separate from the recipient criteria. Recipient union is deduplicated by volunteer identity,
   then per channel; distinct volunteers sharing a contact address still receive their own message.
   Preview shows missing/invalid contacts, inactive profiles, email opt-outs, and missing SMS consent.
   No recipient is silently dropped. Deselect individuals in the preview, then preview again.
4. Review personalized messages and each channel's **REAL DELIVERY** or **SIMULATED** label. Check
   the review checkbox and confirm authorization in the dialog. Up to three pending channel deliveries
   are processed per request. Remaining work stays durable and can be processed using **Continue
   pending deliveries**. Closing a browser never loses authorized outbox records.
5. Open history to inspect immutable sent content, destinations, statuses, timestamps, attempts,
   sanitized provider results, and references. Only unsent drafts are editable/deletable. Cancel
   pending work before it starts; in-flight or accepted messages cannot be recalled. Retry known
   failures only. Preferences and contacts are checked again; changed contact addresses require a
   new reviewed notification. Successful, simulated, blocked, and uncertain deliveries are not retried.

Templates support `{volunteer_name}`, `{organization_name}`, `{event_name}`, `{event_date}`,
`{event_time}`, `{event_location}`, `{assigned_position}`, `{position_name}`, `{coordinator_name}`,
`{previous_assignment}`, and `{updated_assignment}`. The last two require a saved workflow change;
event/position fields require matching context. Unknown, malformed, and missing placeholders block
preview/sending. There is no expression evaluation or HTML rendering. Name/email/phone strings
and personalized subjects are validated before any provider receives them. Subjects cannot contain
line breaks/control characters. Subjects allow 200 template characters / 500 personalized characters;
messages allow 8,000 template / 16,000 personalized characters, with a 1,600-character SMS maximum.

Built-in templates are editable starting points: **Customize** saves a private organization version.
Organization templates support create/edit/duplicate/delete, with revision checks. Deleting a
template removes it from default settings but preserves already-saved notification content.
Settings persist default channels/templates and whether contextual notification offers appear for
publication, assignment changes, and cancellation. These are suggestions, never automatic sends.

### Scheduling integration

Publication writes notification workflow snapshots in the same transaction as published assignments.
It always permits publication without sending. The resulting published run offers **Review assignment
confirmations**. Republishing compares previous/current positions and captures only added, removed,
or changed volunteers for **Review schedule change notification**. Unaffected volunteers are excluded;
old contexts are rejected when assignments have changed again. Multiple event assignments for one
volunteer are combined into one message per channel. Manual adjustments keep the existing scheduling
validator and group-exception requirements; the scheduling algorithm is unchanged.

Event details and published schedules offer **Send event reminders** for current assignments to
upcoming Open events. **Contact eligible replacements** uses the existing availability, qualification,
capacity, overlap, and explicit-exclusion validator. Required-together groups remain coordinator
decisions. Replacement requests explicitly state that they are not assignments.

Confirmed event cancellation now releases that event's current published commitments and revokes its
active published group exceptions. Original published draft/proposal history is preserved, and a
transactional cancellation snapshot retains affected volunteers and event details for notification
review. Other events' commitments remain intact. No messages are sent automatically. A cancellation
with no current assignments has no affected-recipient offer. Event deletion remains outside this feature.

Reminders are **manual**. No browser timer, development-server timer, scheduled delivery status,
or purported reliable reminder automation is provided. The existing architecture has no reminder
worker/scheduler. A trusted operator may drain already-authorized outbox work without creating any
new notifications:

```sh
.venv/bin/python -m flask --app backend/volunteer_scheduler notifications deliver-pending --limit 100
```

This command processes a bounded total number of pending deliveries and never retries uncertain
results. An external supervised operator job can invoke it if desired; this repository installs
no such job and does not authorize recurring reminder creation. The browser can process all pending
work manually without that infrastructure. Revoked authorizers, opt-outs, changed contacts, stale
workflow data, and changed personalized message details block queued work before transport.

### Simulation and live adapters

`NOTIFICATION_MODE=simulation` is the safe default. It runs the same preview, authorization,
outbox, and attempt-tracking workflow with no external network delivery. Both email and SMS
produce **Simulated · no message sent** outcomes. Provider credentials are optional, so local
development and demonstrations work without purchasing a service.

Set the following **backend environment variables** to enable live email. Do not put them in
Vite variables, frontend bundles, request payloads, or version control:

```sh
export NOTIFICATION_MODE=live
export SMTP_HOST=smtp.example.org
export SMTP_PORT=587
export SMTP_TLS=starttls
export SMTP_FROM_EMAIL=volunteers@example.org
export SMTP_FROM_NAME='Volunteer Desk'
# Set SMTP_USERNAME and SMTP_PASSWORD securely in the deployment environment.
```

`SMTP_TLS` accepts `starttls` or `ssl` (typically port 465). Certificate/hostname verification is
mandatory; plaintext SMTP is not supported. Authentication is used when `SMTP_USERNAME` is set.
Messages use standard-library [SMTP support](https://docs.python.org/3/library/smtplib.html), plain
text MIME, and a stable Message-ID for reconciliation. SMTP acceptance is recorded as **Provider
accepted**, never Delivered; email delivery receipts are not implemented.

For SMS, configure `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` securely on
the backend, plus `NOTIFICATION_MODE=live`. Sender and recipient numbers use international `+`
format. The adapter uses the [Twilio Messages REST API](https://www.twilio.com/docs/messaging/api/message-resource)
over verified HTTPS with redirects disabled. No Twilio SDK or new dependency is required. Your
provider account must have a usable SMS sender and permission to contact the selected recipients.
An explicit provider opt-out response disables the profile's SMS preference. Coordinator-maintained
preferences and provider opt-outs are enforced; this feature does not add an inbound SMS conversation UI.

With live mode selected, a channel missing its required configuration still previews and records
**simulation**, clearly labeled before confirmation. Already-authorized simulated deliveries can
never become live after configuration changes. Already-authorized live work fails safely if live
delivery is subsequently disabled; it never silently substitutes a simulated success. Provider
availability describes configuration, not a live connectivity guarantee. No credentials, raw provider
response bodies, exception strings, destination lists, or message content are logged by these adapters.

SMS starts at **Provider accepted**. **Refresh SMS delivery receipts** polls a bounded, rotating batch
of provider message records and marks Delivered only for a provider-confirmed delivery. SMTP has no
corresponding delivery confirmation. Other statuses include Draft, Pending, Sending, Blocked, Failed,
Partially failed, Simulated, Cancelled, and Uncertain. Network failure after handoff or an interrupted
claim may be ambiguous; after five minutes an interrupted Sending attempt can be exposed as Uncertain
using **Check interrupted deliveries** or the outbox command. It is never automatically reclaimed or
retried. Reconcile against SMTP Message-ID / Twilio SID before independently composing another message.
Exactly-once external delivery cannot be guaranteed by SMTP or an unacknowledged HTTP request; this
implementation favors preventing accidental duplicate retries over silently resending ambiguous work.

### Persistence, authorization, and API

Migration `0010_notifications` adds `notifications`, `notification_deliveries`,
`notification_attempts`, `notification_actions`, `notification_contexts`, `notification_templates`,
and `notification_settings` (31 registered tables total). It adds non-null volunteer preferences
using native ADD COLUMN: email enabled, SMS disabled. Existing users, profiles, grants, events,
drafts, groups, and published commitments are preserved. Downgrade refuses populated organization
or notification data. No reset/reseed/browser-data import is performed.

All routes below are prefixed `/api/organizations/<org>/notifications` and require an active
coordinator in that organization. Foreign organization identities are concealed with 404; volunteer
members cannot manage private communications. Unsafe requests use the existing CSRF/Origin/session
protections. Every referenced volunteer, event, role, group, context, and template is scoped again
on the backend. Provider credentials and global delivery mode are never organization-editable.

| Method/path | Contract |
| --- | --- |
| GET `/` | History, summary, pagination; q/type/status/channel/event_id/date_from/date_to/sort/limit/offset |
| GET `/options` | Supported types/placeholders, built-ins/custom templates, scoped groups/events/workflow changes, settings and sanitized channel availability |
| POST `/preview` | Validate recipient union, render messages, list blocked channels, return a review fingerprint |
| POST `/` | Save draft with UUID Idempotency-Key; required type/subject/message/channels/recipients; optional event_id/role_id/context_id |
| GET/PATCH/DELETE `/<id>` | Read details; revisioned unsent draft editing; DELETE requires revision and confirm:true |
| POST `/<id>/send` | UUID Idempotency-Key, revision, confirm:true, preview_token; freeze recipient messages and authorize outbox work |
| POST `/<id>/retry` | UUID Idempotency-Key, current revision, confirm:true; only known failed deliveries |
| POST `/<id>/process` | Process at most three previously authorized pending deliveries; no new authorization or recipient expansion |
| POST `/<id>/cancel` | revision and confirm:true; cancel only pending deliveries |
| POST `/<id>/refresh-status` | Fetch SMS receipts without sending or retrying |
| POST `/templates` | name/type/subject/message; create organization template (duplicate by creating another copy) |
| PATCH/DELETE `/templates/<id>` | Revisioned template edit; deletion also requires confirm:true |
| PATCH `/settings` | revision (0 before first save), default_channel, offer_publication/offer_changes/offer_cancellation, default_templates |

Recipient criteria accept `volunteer_ids`, `group_ids`, `event_ids`, `role_ids`, `all_active`,
`eligible_unassigned`, `exclude_ids`, and `context` (include the affected workflow recipients).
At most 500 unique volunteers are accepted per notification, and at most 500 IDs per criterion.
Requests are capped at 64 KiB before CSRF processing. Preview is limited to 60/minute per client IP;
delivery operations share `NOTIFICATION_RATE_LIMIT` (default `20 per minute;200 per hour`) per
coordinator/organization, using the existing production Redis store. Live credentials are never
required by the default development configuration.

Organization writer locks serialize authorizations and draft/settings/template changes; revisions
reject stale edits. The database enforces one delivery per notification/volunteer/channel, and
persisted action identities make confirmation/retry replays safe. A worker commits each Sending
claim before external I/O and never reclaims it automatically. No database lock spans network I/O.
Provider attempts and outcomes are persisted individually; failures never roll back successful
recipients or cause them to be resent.

### Installation, deployment, and verification

No new packages are needed. For an existing installation, run the standard commands against the
intended database and restart the backend / deploy the rebuilt frontend:

```sh
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
npm ci
npm run build
```

Render's existing start script applies the migration once before Gunicorn starts; workers do not
migrate. Keep simulation mode for the free evaluation deployment. [Render's free services](https://render.com/docs/free)
block outbound standard SMTP ports 25/465/587. Real SMTP on 465/587 needs hosting that permits those
ports, such as an appropriate paid Render service. This feature does not change hosting plans or
contact any real recipient during installation/tests. See the Render deployment guide for secrets,
shared Redis, TLS, trusted proxy, and database backup/access procedures.

Run `.venv/bin/python -m pytest backend/tests`, `npm test`, `npm run test:e2e -- --workers=2`,
`npm run build`, and `git diff --check`. Backend/browser databases are isolated. SMTP and HTTPS
transports are mocked for real-adapter tests; all browser delivery uses simulation. Coverage includes
CRUD, criteria/deduplication, templates/rendering/context errors, preview freshness, contact/consent
blocks, simulation, partial failures, retries, concurrent duplicate sends, interrupted claims,
workflow changes/cancellation, reminders/replacements, settings, auth/isolation, preserved migrations,
and mobile/keyboard/accessibility behavior. Live SMTP/Twilio and live PostgreSQL/Redis operational
verification require external infrastructure and are not claimed by the local automated suite.

## Reports and Statistics

The coordinator sidebar now opens a read-only reporting workspace with **Overview**, **Events**,
**Volunteers**, **Fairness**, and **Notifications** sections. It reuses persisted events, staffing
roles, current published assignments, request snapshots, volunteer/group/readiness records, existing
group exceptions, and notification records/deliveries/attempts. No reporting tables, sample records,
materialized copies, new migrations, or new dependencies are introduced. The schema head remains
`0010_notifications`. The localStorage development prototype and the scheduling/delivery algorithms
are unchanged.

### Controls and report types

Default scope is **All time**. Last 7/30/90 days include today and the preceding 6/29/89 calendar
days in the organization's timezone. Custom dates are inclusive at both ends. Click **Apply report
filters** to update results; CSV and print use the applied filters displayed in the report header.
Reset clears all report filters. Search event/volunteer names, select an event, event status,
position, group, volunteer, or volunteer status. Positions belong to an individual event. Group
search refines picker choices; selecting a group applies the actual reporting filter. Event and
volunteer searches also apply to report data. Notification controls select subject, type, channel,
and current delivery status where communication metrics are shown.

- **Overview:** current volunteer totals/status and upcoming-event snapshots; selected-period event,
  past/cancellation, demand, filled/unfilled, coverage, assignment, unique-volunteer, and scheduled-hour
  figures; understaffed events; staffing/event/assignment trends.
- **Events:** searchable/sortable staffing and publication table, including multi-volunteer positions,
  newer saved drafts, request-match denominators, and selected-cohort contributions. Event details
  show position staffing, published volunteers/current groups, source run links, preserved change
  snapshots, group approvals, and related notification activity. Editing remains in the event/scheduling UI.
- **Volunteers:** assignment counts, distinct events, most recent event through today, future
  assignments, scheduled hours, current group/status, availability definitions, qualification names,
  and recorded requests. Individual reports show assignments, current availability/qualifications,
  communication preference flags, and request details, without exporting contact addresses.
- **Fairness:** mean/median assignment counts including volunteers with zero assignments, distribution
  histograms, group participation, current availability/qualification match cohorts, request state
  summaries, source-snapshot role-request match rates, and recorded published group-separation approvals.
- **Notifications:** records created, deduplicated recipients, unique volunteers, authorized channel
  deliveries, attempts, and exact current outcomes; type/channel/status/event breakdowns and activity
  trends. Links open existing notification details. Empty scopes show real zero counts and N/A ratios.

Listings use server pagination (25 rows by default, maximum 100) and deterministic sort tie-breakers.
Statistics/charts cover the complete selected cohort, not just the visible table page. CSV and print
fetch the complete filtered result. Short date ranges use daily activity buckets, longer/all-time
ranges use monthly buckets. Zero-activity days inside a nonempty short-range series are shown as
zero; an entirely empty scope has an empty state. Charts have zero-based scales, explicit legends,
keyboard-focusable value descriptions, and equivalent expandable data tables. Unrelated count series
use grouped bars; filled/unfilled slots stack to total required staffing.

### Metric definitions and scope

**Coverage:** sum of filled slots / sum of required slots × 100. Each position's filled slots are
the number of distinct scoped published volunteers, capped at its required count. Unfilled is
`max(0, required - filled)`. Overall coverage is weighted by slot counts, not an average of event
percentages. Cancelled events remain visible in cancellation counts/details but contribute no normal
demand, filled slots, or assignments. Zero demand yields N/A, not 0% or 100%. Draft events can contribute
demand; draft proposals, superseded proposals, and old published versions never contribute assignments.
Publication status can still show a published run with zero placements. Coverage measures recorded
staffing and does not rerun eligibility validation or prove attendance.

**Filter applicability:** date/event/status/position/name filters select staffing scope. Volunteer,
group, volunteer-name and volunteer-status filters select participation/request/communication cohorts.
They do not hide other volunteers' filled staffing slots or shrink organization demand. Event-level
request-match rates likewise use all current published assignments in the selected positions; the
event table separately reports selected volunteers' assignment contributions. Current group membership
is used; an archived group's saved member list is explicitly an archived snapshot, not a historical
membership timeline. Groups with identical names remain distinct by ID.

**Current snapshots versus date activity:** total/active/inactive volunteers and upcoming-event cards
are current snapshots, subject to applicable entity filters but independent of the date range. An
upcoming event starts at or after generation time; a past event ended before generation time. A past
event is not proof of completion or attendance. Event/assignment activity uses organization-local event
dates. Changing a volunteer to inactive does not erase their recorded assignments from default reports.
Explicitly filtering active volunteers intentionally narrows participation counts. Current names,
status, groups, event capacity/times, availability, and qualifications are not reconstructed historically.

**Assignments and hours:** only current `PublishedAssignment` rows count officially. Individuals are
identified by volunteer ID, not login/contact account. One person cannot be double-counted merely
because several schedule versions exist. Scheduled hours use the existing event UTC-interval/DST
rules and current event durations. Actual attendance, completed service, and actual hours are N/A:
there is no attendance/service ledger. Staffing and assignment trends are current recorded placements
grouped by event date, not historical snapshots of what coverage used to be.

**Request preference satisfaction:** matching assignments / evaluable assignments. An assignment is
evaluable only when its source publication input snapshot preserves active role requests for that
volunteer/event; the assigned role must be among those requested roles to match. Multiple requests
do not multiply the assignment denominator. Missing snapshots and assignments with no recorded
requests are excluded, not assumed satisfied or dissatisfied. Later withdrawals/current requests
do not rewrite the publication snapshot. Example: one matching assignment with recorded preferences
and two assignments without recorded preferences gives 100% of one evaluable assignment, not 33%.

**Fairness:** the existing generator considers event priority, retaining valid previous placements,
current workload, group feasibility, and soft request preferences. Reports do not change that order
or create a fairness score. Mean/median/distribution include zero-assignment volunteers in the chosen
cohort. Current rule matches reuse the existing pure availability and qualification evaluators; they
are not historical eligibility, full group/conflict feasibility, or proof that equal counts are fair.
Unknown availability remains a non-match. At more than 250,000 volunteer/position combinations,
this extra rule-match analysis shows N/A; narrowing the event or date scope enables it while the
other assignment metrics remain usable.

**Priority credits and unavailable history:** the backend has no priority-credit ledger, balances,
settings, or credit history. This is unavailable functionality, not an invented disabled setting or
a zero balance. Event priority is not a volunteer credit balance. Request rows record requested or
withdrawn, without a durable accepted/rejected outcome ledger. Reports therefore label current
matches, pending unmatched, past unmatched, and withdrawals; unmatched does not mean rejected.
Published group-separation approvals are available, including revocation timestamps. Saved change
and cancellation contexts from Notifications provide prospective recorded event changes, but not a
complete manual-placement audit or reliable attribution of a replacement assignment to a message.
Position filters cannot safely map free-text change snapshots to historical role IDs; those change
details remain event-level. No unsupported history is fabricated or retroactively seeded.

### Notification reporting semantics

Communication dates use the organization's timezone, converted to half-open UTC bounds from local
start-of-day through the following day after the inclusive end. Notification-created metrics use
`Notification.created_at`; recipient/channel counts use `NotificationDelivery.created_at` (authorization);
attempt counts use `NotificationAttempt.created_at`. A previously created notification may therefore
appear with in-range delivery/attempt activity while **Created in range** says no. Event-date filters
do not hide a notification sent today about a future event. Explicit event/status/name filters follow
the notification's recorded event links independently of event date. Position-level attribution is
not available on individual message recipients, so position selection does not further narrow messages
within that event. Type/channel/current-delivery-status filters apply to communication records only.

One **notification recipient** is a `(notification_id, volunteer_id)` pair across email/SMS. Separate
notifications to the same person are separate notification-recipient pairs; **unique volunteers** counts
that person once across the report. **Channel deliveries** count email and SMS separately. **Attempts**
count processing attempts, including explicit simulation; blocked recipients have no provider attempt.
Retries increase attempts without creating another recipient or improving a unique-recipient rate
merely through repeated tries. Draft targets are unresolved and have no frozen recipients; recipient
filters therefore exclude drafts without delivery records.

Outcomes are current for the channel deliveries authorized in the selected range:

- Provider accepted counts only live deliveries currently `accepted`.
- Confirmed deliveries count only live `delivered` records already confirmed through the existing provider mechanism.
- Live recipient acceptance rate is unique notification/volunteer pairs with at least one live
  accepted-or-delivered channel divided by all notification/volunteer pairs with a live authorized channel.
- Live confirmation rate uses pairs with a confirmed live delivery and the same denominator.
- Missing live recipients gives N/A. Simulation is excluded from both live denominators and successes.
- Failed, blocked, pending, sending, uncertain, simulated, and cancelled deliveries remain separate.
  Cancelled notification records are distinct from individually cancelled channel deliveries.

Type breakdowns count notifications created in range; channel/status breakdowns count deliveries
authorized in range. Event breakdowns may overlap when one communication explicitly concerns several
events. Reports read existing records only: they do not invoke adapters, refresh provider statuses,
send reminders, retry messages, create attempts, or change notification state. Contact addresses,
message bodies, passwords, provider credentials, and other unnecessary sensitive fields are omitted.

### CSV and printing

**Download CSV** uses all applied filters and current sorting, with descriptive report/range filenames,
ISO dates, clear column headings, scope/definition metadata, and UTF-8 BOM for spreadsheet applications.
Overview, event staffing, individual event, volunteer participation/individual volunteer, fairness,
and notification exports are supported. CSV text cells beginning with spreadsheet formula operators,
including whitespace/control-character variants, receive a leading apostrophe; csv.writer quotes
commas/newlines/quotes. Pagination parameters are rejected on export endpoints instead of silently
exporting only one page. Exports contain names/IDs where needed but no contact addresses or credentials.

**Print / Save PDF** fetches the entire filtered report before opening the browser print dialog.
The print layout includes organization, title, range, entity filters, generation timestamp, relevant
statistics, tables, and charts/data tables. It hides navigation and controls, repeats table headings,
and avoids breaks inside rows/cards. Print-only styles are scoped to the generated report, preserving
unrelated screens. Browser PDF output requires no server PDF service or extra dependency. Event times
remain organization-local; timestamp displays include UTC, and the selected day boundaries remain
organization-local.

### API, security, safety limits, and deployment

All endpoints below use prefix `/api/organizations/<org>/reports`. They require an active coordinator,
the existing revocable session, and current organization authorization. Unauthenticated users receive
401, volunteer members 403, and inaccessible organizations/resources 404. Every referenced event,
position, group, and volunteer is independently scoped. New registration never grants access to any
other organization. Responses and CSV attachments retain existing no-store/nosniff security headers.

| GET path | Result |
| --- | --- |
| `/options` | Bounded scoped event/volunteer/group lookups, selected-event positions, notification types |
| `/overview`, `/events`, `/volunteers`, `/fairness`, `/notifications` | Full-cohort summaries/charts and paginated table rows |
| `/events/<event>`, `/volunteers/<volunteer>` | Scoped individual reports with existing management links |
| `/<report>/export.csv`, `/events/<event>/export.csv`, `/volunteers/<volunteer>/export.csv` | Complete filtered CSV download |
| `/<report>/print`, `/events/<event>/print`, `/volunteers/<volunteer>/print` | Complete filtered JSON for browser printing |

Filters: `period=7|30|90|all|custom`, `date_from`, `date_to`, `event_id`, `event_status`, `role_id`,
`event_q`, `group_id`, `volunteer_id`, `volunteer_status`, `volunteer_q`, `notification_q`,
`notification_type`, `channel`, `delivery_status`. `sort` is report-specific; listing `offset` is
0–1,000,000 and `limit` 1–100. Unknown/duplicate parameters, invalid/reversed dates, conflicting
detail/filter identities, mismatched event/position IDs, and invalid sort/status values are rejected.
Lookups return up to 100 matches plus a selected scoped record, with flags prompting refined search.
They accept event/volunteer search and selected IDs, plus `group_q`/`group_id` for the group picker.

All database work is read-only and bulk-loaded by dataset rather than queried per volunteer/event.
Reports use no organization writer lock, because that existing helper issues an UPDATE. A test
asserts there are no operational INSERT/UPDATE/DELETE statements, another bounds query count as
roster size increases, and provider mocks fail if reporting accidentally calls delivery. Reports
are generated from live saved records; later refreshes/downloads can reflect subsequent changes.
Safety caps are 20,000 rows per loaded dataset and 100,000 total loaded rows, with 422 rather than
silent truncation. Large organizations/selections should use narrower filters; this implementation
does not add a warehouse or an unlimited reporting engine.

`REPORT_RATE_LIMIT` defaults to `30 per minute;300 per hour` per coordinator/organization, using
the existing production Redis store. CSV/print share a separate `10 per minute;60 per hour` quota.
No report-specific migration or package installation is required. For deployment:

```sh
npm ci
npm run build
# Only if the installation is behind the existing schema:
.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
```

Restart/deploy the backend and serve the rebuilt frontend through the existing same-origin setup.
The migration head remains 0010; no reset, reseed, or new provider configuration is needed. The
existing Render startup procedure and simulation-only installations remain supported.

Verification commands: `.venv/bin/python -m pytest backend/tests`, `npm test`,
`npm run test:e2e -- --workers=2`, `npm run build`, and `git diff --check`. Controlled fixtures verify
exact multi-slot coverage, empty/fully/partially staffed/cancelled events, snapshots versus date scope,
draft/version exclusion, inactive history, request denominators, groups/individual filters, local
midnight/DST boundaries, retry recipient deduplication, status semantics, exports, formula protection,
read-only behavior, authorization, missing history/priority credits, empty organizations, query bounds,
and responsive accessible browser workflows including full-data printing. Tests use isolated databases
and simulated notifications; no real messages are sent. Live hosted PostgreSQL/Redis verification
is not claimed by the local suite.

## Deploying the full application to Render

See [the Render deployment guide](../docs/render-deployment.md) for the environment checklist,
Blueprint setup, free-tier limits, migration protocol, secure local CLI provisioning and smoke
checks. `APP_ENV=production` now requires PostgreSQL and trusted hosts outside isolated tests.
Standard PostgreSQL URLs select psycopg 3 automatically; local development still defaults to
SQLite and memory rate limiting. `PUBLIC_ORIGIN` plus `TRUST_PROXY=true` configure the explicit
Render proxy boundary while keeping strict CSRF, host-only cookies and HTTPS enforcement.
Gunicorn starts only after one serialized migration step; its workers never run migrations.
`/api/health` remains liveness, and `/api/ready` checks schema/database/rate-limit readiness.
No frontend CORS or API-origin setting is required with the documented same-origin rewrite.

The Blueprint is a free evaluation deployment. PostgreSQL expires after 30 days; durable
production storage needs an explicit paid upgrade. Render shell and pre-deploy hooks are paid
features and are not used by the free configuration. No production credentials belong in Git.

## First hosted coordinator provisioning

Follow the [guarded Render coordinator runbook](../docs/first-render-coordinator.md) for
actual local commands. Production `auth create-user`, `set-password`, `grant-coordinator`
and `grant-volunteer` now require an interactive terminal and typed host/port/database
confirmation before connecting. They verify exact Alembic heads read-only before writes;
the URL must explicitly require PostgreSQL TLS. They do not migrate/reset production data.
Passwords remain hidden prompts, and expected database errors are redacted. Local development
CLI behavior remains unchanged. No real Render credential or hosted database is needed for
the isolated provisioning tests. No user/account is provisioned automatically.
