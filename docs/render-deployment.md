# Volunteer Desk on Render

This guide deploys the existing Vite/React frontend, Flask/Gunicorn API, PostgreSQL,
and Redis-compatible rate-limit store with the root `render.yaml`. No live deployment
is performed by adding these files. Review and deploy manually from your own Render account.

## Plans and costs — checked November 13, 2026

The Blueprint selects **Free** for the Python service, PostgreSQL and Key Value.
Render Static Sites are free and have no compute-plan field. No paid pre-deploy hook,
worker, cron job, shell or persistent disk is configured.

Free PostgreSQL **expires after 30 days** and has no managed backups. Durable hosting
beyond that evaluation period requires an explicit paid database upgrade. Free web
services sleep after inactivity and can take about a minute to wake. Free Key Value
loses counters on restart; that differs from an unavailable store, which blocks login
with no memory fallback. Bandwidth/build quotas can cause suspension or additional
charges depending on your account settings. Review usage/spend limits in the dashboard.
Only one free PostgreSQL and one free Key Value instance are allowed per workspace;
reuse/reconfigure existing resources explicitly if those slots are already occupied.
See [Render Free](https://render.com/docs/free). Do not treat the free database as a
long-term store for real volunteer records.

## Architecture and browser security

```text
Browser → HTTPS Render Static Site → /api/* HTTPS rewrite → Render Flask service
                                                         ├→ private PostgreSQL
                                                         └→ private Key Value
```

The frontend still calls relative `/api/...` URLs with same-origin credentials.
No API-origin variable, third-party cookie, CORS wildcard or cross-origin fetch is
introduced. Vite's local proxy remains unchanged. `/api/*` precedes the SPA fallback;
a rewrite is required, **not a redirect**. API responses are `Cache-Control: no-store`.
The existing hash router works on refresh and production `/#/demo` cannot activate the
prototype because Vite compiles `import.meta.env.DEV` to false.

Render [documents full public URLs as rewrite destinations](https://render.com/docs/redirects-rewrites),
but [does not interpolate variables in Blueprint fields](https://render.com/docs/blueprint-spec).
The API destination in `render.yaml` is therefore a literal URL that **you must match
to the actual API hostname**. Resource names are proposed names, not reserved DNS names.
Do not share the site for sign-in until the smoke checks below pass.

Static Sites are outside Render's private network, and a free web service cannot receive
private traffic. The frontend rewrite must use the API's public HTTPS URL. The backend,
database and Key Value share Ohio and use internal connection strings. Both datastores
start with empty external IP allowlists. See [Render private networking](https://render.com/docs/private-network).

The API trusts exactly one Render forwarding hop for client IP and HTTPS scheme. It
ignores forwarded host/port/prefix headers. `PublicOrigin` first validates the incoming
Host, then sets Flask's browser-facing host to the fixed `PUBLIC_ORIGIN`. This allows
Flask-WTF's **strict HTTPS referrer check** and the existing Origin/Referer guard to
remain enabled even when Render sends the API's Host with the frontend's Origin.
The browser-facing origin is never copied from a client header. Secure host-only
`__Host-` cookies retain HttpOnly, SameSite=Lax and Path=/; no Domain attribute is set.
Production rejects insecure requests and adds HSTS. Render terminates TLS and redirects
public HTTP; `TRUST_PROXY=true` is only appropriate behind that edge.

The middleware's host/scheme/CSRF behavior is tested locally. Render's actual edge
forwarding/cookie behavior has **not** been exercised here: test it after deployment.
In particular, verify the observed client IP chain matches the single trusted edge hop.
If the static proxy aggregates client IPs, login counters may be shared across users;
inspect the documented platform headers before changing the trusted-hop count. Never
trust arbitrary forwarded headers merely to bypass a login limit.

## Exact dashboard setup

1. Review the changes locally. You decide when to commit/push to your Git provider;
   nothing in this task commits, pushes, creates resources or deploys automatically.
2. Choose globally unique resource names, especially the public API name. In `render.yaml`,
   update `volunteer-desk-api` in its `name` and the matching literal rewrite URL. If you
   rename other resources, update every corresponding `fromService`/`fromDatabase` name.
   Keep API, PostgreSQL and Key Value in the same region. Keep `autoDeployTrigger: "off"`
   until you explicitly choose an automatic release policy.
3. In Render, connect the Git provider/repository. Choose **New → Blueprint**, select this
   repository and intended branch, and use Blueprint path **render.yaml** at repository root.
4. Review the preview: one Static Site, one **Free Python Web Service**, one **Free Postgres**,
   and one **Free Key Value**. The frontend root is repository root, publish directory `dist`.
   The API root is `backend`. Check there are no paid plans or extra resources. Resolve
   existing free-database/store quotas before proceeding. Click the deployment action only
   when you are ready to create these resources.
5. The Static Site builds with `npm ci --include=dev && npm run build`. The API installs
   `requirements.txt`, then runs `bash scripts/render-start.sh`. Render generates SECRET_KEY
   and supplies internal datastore connections; no secret input belongs in YAML or source.
6. On the API's **Info** page, copy its actual `https://...onrender.com` public URL. On the
   Static Site's **Redirects/Rewrites** page, ensure the **first** rule is `/api/*` →
   `https://ACTUAL-API-HOST/api/*`, action **Rewrite**, followed by `/*` → `/index.html`.
   If Render assigned a suffix/different hostname, edit the existing rule and persist the
   identical literal URL in `render.yaml` before the next Blueprint sync. A guessed hostname
   is not sufficient. Do not add a rule pointing to an internal hostname.
7. On API **Environment**, check the values against the table below. `PUBLIC_ORIGIN` should
   equal the Static Site's exact HTTPS origin. `RENDER_EXTERNAL_HOSTNAME` is Render-provided;
   the app derives its trusted hosts from that and PUBLIC_ORIGIN unless overridden. Keep
   Flask debug disabled. The API health-check path is **/api/ready**.
8. Check API logs for successful Alembic upgrade completion and Gunicorn worker boot. Open
   both the API and Static Site `/api/ready` URLs. Complete initial account provisioning and
   the smoke checklist before inviting testers. Netlify may remain as the old prototype;
   use the Render URL for the full application.
9. For future releases, run all regressions, review backward-compatible migrations, then use
   **Manual Deploy → Deploy latest commit** (or a specific reviewed commit) on the API and
   Static Site. Keep their application versions compatible during rollout. Blueprint changes
   require an explicit sync. Disabling automatic Git deploys does not cancel your explicit
   Blueprint creation/sync or manual deployment actions.

A future custom frontend domain requires changing PUBLIC_ORIGIN to that single HTTPS origin
and including its hostname plus the API hostname in TRUSTED_HOSTS. Use only that canonical
frontend origin for sessions; other origins must not be added casually. Keep the API rewrite
target on its actual public HTTPS endpoint and repeat the cookie/CSRF smoke checks.

## Environment variable checklist

| Service / variable | Source or value | Secret / notes |
| --- | --- | --- |
| Frontend `NODE_VERSION` | `22.23.4` | Explicit Node 22 patch; satisfies package engine requirement |
| Frontend `SKIP_INSTALL_DEPS` | `true` | Build command owns the single npm install |
| API `PYTHON_VERSION` | `3.12.16` | Explicit Python 3.12 security patch; verify availability in Render build logs |
| API `APP_ENV` | `production` | Enforces production validation |
| API `FLASK_DEBUG` | `0` | Never enable debugger |
| API `SECRET_KEY` | Blueprint `generateValue: true` | Secret, at least 32 characters; do not rotate unintentionally |
| API `SQLALCHEMY_DATABASE_URI` | `fromDatabase.connectionString` | Secret, internal PostgreSQL URL; `DATABASE_URL` is a supported fallback |
| API `RATELIMIT_STORAGE_URI` | Key Value `connectionString` | Private Redis URL; do not replace with memory storage |
| API `PUBLIC_ORIGIN` | Frontend `RENDER_EXTERNAL_URL` reference | HTTPS origin only, no credentials/path/query/fragment |
| API `TRUST_PROXY` | `true` | Trust one Render hop; off locally by default |
| API `RENDER_EXTERNAL_HOSTNAME` | Render default | Automatically included in trusted-host list |
| API `TRUSTED_HOSTS` | Optional comma-separated exact hostnames | If overridden, include API hostname and PUBLIC_ORIGIN hostname |
| API `PORT` | Render default | Gunicorn binds `0.0.0.0:$PORT` (fallback 10000) |
| API `LOGIN_RATE_LIMIT` | Optional; default `10 per minute;100 per hour` | Shared Redis counters, no outage fallback |

No `VITE_*` secret or frontend API URL is needed. Browser bundles expose build-time variables,
so never put a database/Redis URL or SECRET_KEY into the frontend environment. The application
does not automatically load `.env` files. Existing `.env` files remain ignored by Git.
Render-managed secrets stay in Render; local admin credentials stay in a temporary shell.

## Database and migration procedure

Production rejects SQLite and explicitly selects **psycopg 3** for `postgres://` and
`postgresql://` URLs, preserving escaped credentials and connection parameters. SQLAlchemy
uses pool pre-ping, two base connections plus at most two overflow connections per worker,
a ten-second pool/connect timeout and recycled connections. SQL exception bind parameters
are hidden. No pooler, persistent disk or SQLite file is used for hosted data.

Free services lack a paid [pre-deploy command](https://render.com/docs/deploys). The startup
script therefore runs `python -m flask --app volunteer_scheduler db upgrade` once in the
parent process, **then execs Gunicorn** with two threaded workers. Application import and
worker hooks never migrate. Every online PostgreSQL Alembic invocation takes the same
transaction-scoped advisory lock `(497, 2026)` **before reading migration versions**.
The lock and migration changes share the transaction. Waiting for migration/DDL locks is
bounded by a 60-second lock timeout; failure stops startup, so workers cannot serve a
partially initialized release. Repeated cold starts check the already-current schema.
SQLite local migration behavior remains unchanged. Offline SQL output is for review, not
an alternative concurrent deployment path.

No migration runs during the build, and no reset/downgrade/drop/create-all command runs in
startup. There is no new domain migration in this deployment change. Existing 0001–0009
upgrade history remains authoritative. Current liveness is `/api/health`; readiness
`/api/ready` checks DB connectivity, exact Alembic heads and rate-limit store availability,
returning only ready/503 without connection details. Render routes to a release only after
its health check succeeds. An unavailable dependency can make the service unhealthy.

The advisory lock serializes **migrators**, not traffic in older app workers. Use additive,
backward-compatible schema changes while old/new versions overlap. For incompatible future
changes, plan a maintenance window and database backup before deploying. A code rollback
never automatically downgrades the schema. Existing populated-schema downgrade guards
remain in force. Do not stamp an existing conflicting database or reset data to force a deploy.

For durable production use, explicitly upgrade PostgreSQL and arrange backups/export/restore
checks before its free expiration. See [Render Postgres](https://render.com/docs/postgresql-creating-connecting).
Internal connections stay on Render's private network. External administration requires TLS;
append `sslmode=require` to the external URL if absent, preserving any existing query parameters.

## Initial coordinator without a paid Render shell

Free web services have no shell/one-off jobs. Use the **existing trusted Flask CLI locally**
from the exact reviewed checkout deployed to Render. Only the operator's machine connects
to the database temporarily; never add an HTTP bootstrap/admin-password endpoint.

1. On the PostgreSQL service, open **Networking / Access Control** and temporarily allow
   **only your current public IP as /32** for external connections. Keep Key Value private.
   Copy the **External Database URL** from its Connect/Info page, not the internal URL.
   Ensure `sslmode=require` is present. Do not allow `0.0.0.0/0`.
2. Use a clean, temporary **Bash** shell (the commands below use Bash's hidden `read`). Do
   not put secrets in shell history, command arguments, a repository file, chat or logs:

```bash
bash
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
read -r -s -p 'External PostgreSQL URL with sslmode=require: ' SQLALCHEMY_DATABASE_URI
printf '\n'
export SQLALCHEMY_DATABASE_URI
read -r -s -p 'Render SECRET_KEY: ' SECRET_KEY
printf '\n'
export SECRET_KEY
read -r -s -p 'Render internal Key Value connection URL: ' RATELIMIT_STORAGE_URI
printf '\n'
export RATELIMIT_STORAGE_URI
export APP_ENV=production
export FLASK_DEBUG=0
export TRUSTED_HOSTS=localhost
unset PUBLIC_ORIGIN
python -m flask --app backend/volunteer_scheduler db current
python -m flask --app backend/volunteer_scheduler auth create-user --email coordinator@example.org --display-name 'Initial coordinator'
```

Use the actual intended account email/name. The CLI prompts for the password with hidden
input and confirmation; no password is passed on the command line. CLI provisioning does
not make HTTP login requests and does not contact Redis, so its private URL may remain
unreachable from your laptop. Do not run Flask's development server with these credentials.
If an existing intended identity already exists, use `auth set-password --email ...` explicitly
instead of creating a duplicate user.

3. If the hosted database has **no organization yet**, sign in at the Render frontend. The
   existing **Create organization** flow atomically creates the organization and makes this
   signed-in user its initial coordinator. This is the existing authenticated application
   workflow, not public account registration.
4. If an organization already exists, grant the existing active account its coordinator role
   with the trusted CLI (use the real organization's ID):

```bash
python -m flask --app backend/volunteer_scheduler auth grant-coordinator --email coordinator@example.org --organization-id EXISTING_ORGANIZATION_ID
```

The CLI refuses an already-existing membership instead of silently converting its role;
review such a case through your established administrative procedure. Volunteer accounts
can similarly be created and given `auth grant-volunteer` memberships; a coordinator must
then grant explicit profile access in the UI.

5. Exit the temporary shell and remove your external database IP allowlist entry immediately.
   No settings on the hosted app need changing for this operator workflow. Preserve the empty
   allowlist in the Blueprint. For later **manual migrations**, use the same secure operator
   environment and checkout, run `db current`, `db upgrade`, `db current`, then close access.
   `db upgrade` uses the same advisory lock as startup; do not run multiple release versions.

A paid web-service upgrade optionally enables a Render shell and pre-deploy hook, making
operations easier. It is not selected or required by this Blueprint. If you adopt a paid
pre-deploy hook later, remove the duplicate startup migration step intentionally.

## Post-deployment smoke checklist

- [ ] API's actual public hostname matches the frontend's first rewrite destination, and
      PUBLIC_ORIGIN matches the exact frontend origin. No API calls are redirects to a
      second browser origin. `/api/unknown` returns JSON 404, not SPA HTML.
- [ ] Both direct API and frontend `/api/health` return JSON 200. Both `/api/ready` URLs
      return `{"status":"ready"}`. A schema/dependency failure reports 503 without secrets.
- [ ] On the frontend URL, fetch `/api/auth/csrf` in browser DevTools with credentials.
      Check a host-only Secure/HttpOnly/SameSite=Lax `__Host-` cookie on the **frontend**
      domain. API responses have no-store. No CORS relaxation is needed.
- [ ] Sign in through the UI; refresh restores the session; sign out revokes it. A request
      without a CSRF token fails 403. Incorrect passwords are generic. Stop onboarding if
      Render's rewrite strips cookies, fails to forward unsafe methods, or serves HTML.
      Fix the proxy configuration; never disable CSRF or loosen cookie security to proceed.
- [ ] Observe the forwarded client-IP chain on the platform and confirm different clients
      receive the intended shared Redis login policy. Do not log cookies/tokens/passwords.
- [ ] Coordinator can create/edit organization, roster and availability, generate and publish,
      then reload persisted PostgreSQL data. Grant a volunteer profile; verify the volunteer
      sees only their data and only published assignments, and requests remain separate.
- [ ] Production `/#/demo` cannot open fictional demo records or expose a reset-demo action.
- [ ] API health/readiness traffic and normal accesses appear in Render logs. Gunicorn logs
      method/path/status/duration without query strings, cookies, headers or request bodies.
      Application exceptions stay server-side; frontend errors remain generic.
- [ ] Check fail-closed behavior in an isolated staging environment by interrupting Key Value:
      readiness fails and login errors; it never silently switches to memory counters.
- [ ] Redeploy the same reviewed version: migration is a no-op and records survive. Restart
      the service and repeat login/refresh. Free Redis counters may reset on store restart.
- [ ] Remove temporary database external access, set expiry/backup reminders, check monthly
      quotas, and plan a paid database upgrade before the 30-day evaluation expires.

## Local verification and remaining limits

Standard verification remains:

```sh
.venv/bin/python -m pytest backend/tests
npm test
npm run test:e2e
npm run build
git diff --check
```

Gunicorn factory/config check without binding a server (from `backend/`):

```sh
../.venv/bin/gunicorn --config gunicorn.conf.py --check-config 'volunteer_scheduler:create_app()'
```

Validate Blueprint syntax against Render's current public schema locally (optional tooling,
not production dependencies; no account/deployment needed):

```sh
.venv/bin/python -m pip install pyyaml jsonschema
curl --fail --silent --show-error https://render.com/schema/render.yaml.json -o /tmp/volunteer-render-schema.json
.venv/bin/python - <<'PY'
import json
from pathlib import Path
import yaml, jsonschema
schema=json.loads(Path('/tmp/volunteer-render-schema.json').read_text())
jsonschema.Draft202012Validator(schema).validate(yaml.safe_load(Path('render.yaml').read_text()))
print('Blueprint schema valid')
PY
```

This checks the public JSON schema, not your account quotas, globally available hostnames,
provider runtime availability or live routing. Render's creation preview remains authoritative
for those checks. The local tests cover canonical proxy host/scheme/IP, strict CSRF/referrers,
secure cookies, PostgreSQL URL/driver configuration, readiness failures and startup ordering.
The existing SQLite migration and application/browser regressions remain in the full suite.
No live Render deployment, real Render PostgreSQL migration/advisory-lock concurrency, Redis
integration or edge rewrite has been performed by this preparation task. Complete the above
live smoke checks after you explicitly deploy. Version pins are deployment choices; keep
security patches current and rerun regressions before updating them.
