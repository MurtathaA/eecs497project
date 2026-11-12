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
- `models/`, `services/`: reserved for future domain models and business logic.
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

## Database initialization and migrations

Flask-Migrate/Alembic is configured and its migration environment is committed.
There are no domain models or schema revisions yet. The versions directory is
intentionally empty. To explicitly initialize a fresh database's migration metadata:

```sh
python -m flask --app backend/volunteer_scheduler db upgrade
python -m flask --app backend/volunteer_scheduler db current
```

This connects to the configured database and creates Alembic metadata as needed;
it does not invent an application schema. Normal startup never calls `create_all`,
`drop_all`, or `upgrade`, and never resets an existing database.

When adding the first real model, import it through `models/__init__.py` and import
that package in the factory so Alembic can discover its metadata. Then run:

```sh
python -m flask --app backend/volunteer_scheduler db migrate -m "Add first domain model"
# Review the generated revision before applying it.
python -m flask --app backend/volunteer_scheduler db upgrade
```

Commit reviewed migration scripts. Back up existing data before schema changes.
Do not rerun `db init` for this repository; the environment already exists. Existing
unversioned schemas require a separate review and baseline strategy before migration.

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
migration initialization, and preservation of existing records during startup.
Playwright starts Vite automatically; install its Chromium browser if missing
(`npx playwright install chromium`).

## Authentication plan and next milestones

Flask-Login is initialized with a loader that currently returns no user. No login,
registration, password storage, authorization, or CRUD routes are implemented.
Frontend contact accounts represent contact groupings and are **not authenticated
users**.

Before exposing authenticated state-changing APIs:

1. Design a separate authenticated-user identity and organization memberships,
   with explicit coordinator/volunteer roles and organization-scoped permissions.
2. Implement session-based login for the same-origin React frontend, secure
   HttpOnly cookies over HTTPS, session lifecycle controls, and CSRF validation
   for every state-changing request. SameSite cookies alone are insufficient.
3. Define the first reviewed domain models and migrations, then add authorization
   tests and organization-scoped services before CRUD endpoints.
4. Plan an explicit, non-destructive transition from localStorage persistence;
   scheduling logic and existing browser data remain unchanged in this foundation.

There is no production schema, database readiness endpoint, scheduling service,
CSRF middleware, authentication workflow, or deployment configuration yet.
