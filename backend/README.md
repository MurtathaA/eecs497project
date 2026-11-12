# Volunteer Desk backend

The Flask foundation is independent of the React frontend. Existing coordinator
workflows still use React state and localStorage; starting Flask is optional for
those workflows. Python **3.10 or later** is required (verified with Python 3.12).

## Architecture

- `volunteer_scheduler/__init__.py`: `create_app(test_config=None)` loads fresh
  environment configuration, binds extensions, registers the API, and installs
  JSON error handlers. No database connections, schema creation, or migrations
  run at import or normal startup. Only the default database directory is created.
- `config.py`: absolute local SQLite path and environment settings.
- `extensions.py`: unbound SQLAlchemy, Flask-Login, and Flask-Migrate objects;
  future models can import `db` here without importing the application.
- `api/`: one blueprint under `/api`. Feature modules remain empty and unregistered.
- `models/`: eight core relational entities and shared validation conventions.
- `services/`: reserved for future authorization and business logic.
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
| `SECRET_KEY` | `dev` | Session signing key; set a strong private value for deployment |
| `SESSION_COOKIE_SECURE` | `false` | Set `true` when serving over HTTPS |

Cookies are HttpOnly and use SameSite=Lax. SQLAlchemy modification tracking is
disabled. Database files, SQLite sidecars, environment secrets, and virtual
environments are ignored by Git. For a custom SQLite location, create its parent
directory yourself. Relative SQLite URIs resolve under Flask's instance directory;
absolute paths avoid ambiguity.

Example PostgreSQL preparation (no application code changes):

```sh
python -m pip install 'psycopg[binary]'
export SQLALCHEMY_DATABASE_URI='postgresql+psycopg://user:password@localhost/volunteer_desk'
export SECRET_KEY='replace-with-a-private-random-value'
export SESSION_COOKIE_SECURE=true
```

The PostgreSQL driver is optional and PostgreSQL connectivity has not been tested.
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
exception details. Deployment needs a production WSGI server and HTTPS.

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

A contact account is not a login identity. Neither matching emails nor contact
account association grants profile access. Profiles need not have their own
user identity. A user can have memberships in multiple organizations and explicit
access to multiple profiles, including delegated/household profiles.

### Persistence conventions and organization isolation

All records have string primary keys (up to 36 characters), with new UUID4 values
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
Future assignments must also enforce that a selected role belongs to their event;
no assignment tables are added here.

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
Availability, qualifications, role preferences, groups, event exclusions, interest,
assignments, publication history, and overrides require later schema design and
remain in the existing frontend.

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
organization timezone would reinterpret its events; a future service must review
or disallow this when historical events exist. No timezone-edit API exists yet.

Audit timestamps use aware UTC in Python, TIMESTAMP WITH TIME ZONE on PostgreSQL,
and UTC storage restored to aware UTC on SQLite. Naive audit timestamps are
rejected by the SQLAlchemy type. Creation defaults are available at the database
level; update timestamps advance on SQLAlchemy writes, **not arbitrary raw SQL**.
Raw SQL clients must explicitly maintain `updated_at`.

Profile access records ensure structural scope only. Active user/membership status,
coordinator/volunteer capabilities, grant creation/revocation policy, and request
permission enforcement are future service responsibilities. An inactive membership
can retain an access record without being authorized to use it. Organization-scoped
foreign keys do not automatically filter queries or provide row-level security.

## Database initialization and migrations

The reviewed initial revision is
`migrations/versions/0001_core_add_core_relational_models.py`. It creates the eight
core tables, their constraints, and indexes independently of frontend localStorage.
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
table if any core records exist. For a disposable empty database:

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
Tests cover app/extension setup, environment overrides, isolation, connectivity,
API contracts, anonymous Flask-Login behavior, generic server errors, explicit
migration upgrades/empty rollback and schema drift checks, and preservation of
existing records during startup. Model tests use migrated isolated databases,
including direct SQLAlchemy Core writes that bypass ORM validators.
Playwright starts Vite automatically; install its Chromium browser if missing
(`npx playwright install chromium`).

## Authentication plan and next milestones

Flask-Login is initialized with a loader that currently returns no user. No login,
registration, password storage, authorization, or CRUD routes are implemented.
Frontend contact accounts represent contact groupings and are **not authenticated
users**.

The next milestone should implement and test session authentication, CSRF
protection, and organization-scoped authorization services using these identities
and memberships. Keep profile grant management explicit and verify active status
on every protected action before adding CRUD APIs. Then add domain services and
review the scheduling-related schema separately.

There is no login/logout workflow, request authorization, CRUD API, database
readiness endpoint, scheduling service, browser import, or production deployment
configuration. The Flask-Login loader intentionally continues returning no user.
