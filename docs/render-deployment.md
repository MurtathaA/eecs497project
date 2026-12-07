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
| API `REGISTRATION_RATE_LIMIT` | Optional; default `5 per minute;20 per hour` | Separate registration counters in the same shared Redis store |
| API `NOTIFICATION_MODE` | `simulation` by default | Set `live` only after configuring the desired provider channels |
| API `NOTIFICATION_RATE_LIMIT` | Optional; default `20 per minute;200 per hour` | Delivery-action counters per coordinator and organization |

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

## Notifications and provider configuration

Deploy the updated API and frontend together. The existing API startup script upgrades to
`0010_notifications` before starting Gunicorn. Existing users, organizations, volunteers,
events, grants, drafts, and assignments are preserved. Keep `NOTIFICATION_MODE=simulation`
for the free demonstration setup; no external messaging credentials are required.

For optional real email, add backend secrets `SMTP_USERNAME`/`SMTP_PASSWORD` plus
`SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS` (`starttls` or `ssl`), `SMTP_FROM_EMAIL`, and
`SMTP_FROM_NAME`, then set `NOTIFICATION_MODE=live` and restart. [Render free services](https://render.com/docs/free)
block outbound ports 25, 465, and 587. Standard SMTP therefore needs hosting that allows
the chosen submission port; this change does not upgrade or charge your Render plan.

For optional real SMS, set backend `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and
`TWILIO_FROM_NUMBER` along with live mode. No credential belongs in frontend variables.
Recipients need explicit SMS consent on their volunteer profiles. Missing channel
configuration remains clearly labeled simulation; no provider is contacted by migration,
account creation, schedule publication, event cancellation, or application startup.

The UI sends bounded batches and retains remaining authorized work in PostgreSQL. Use
**Continue pending deliveries** to finish it. An operator can optionally run
`python -m flask --app volunteer_scheduler notifications deliver-pending --limit 100`
in an authorized backend environment to drain pending work. This is not a timed-reminder
scheduler. Free service sleep/restarts cannot generate reminders; reminders are manual.
Provider acceptance is distinct from delivery; SMS receipts are explicitly refreshed.
See the [backend notification guide](../backend/README.md#notifications-0010) for all
configuration, retry/uncertainty behavior, API details, and local verification commands.

## Initial coordinator without a paid Render shell

For a new organization, users can now choose **Create Account** on the login page and
then **Create your first organization**. That flow requires no operator provisioning.
The CLI procedure below remains available for trusted account maintenance and explicit
access grants to existing organizations. Registration requires no new database migration;
deploy the updated backend and rebuilt frontend using the existing startup procedure.

Use the [first Render coordinator runbook](first-render-coordinator.md). It provides the
exact temporary local environment, hidden external PostgreSQL URL entry with TLS, mandatory
host/port/database confirmation before connection, read-only migration verification, and
existing `auth create-user` / `auth grant-coordinator` commands with hidden password prompts.
No live database is accessed until you explicitly run and confirm a provisioning command.

The local CLI needs neither Render's signing key nor its private Redis credentials. A free
Render service has no shell or one-off jobs; trusted local provisioning needs only temporary
external database access limited to the operator's IP. Remove that access afterward. The
CLI adds no administrative HTTP endpoint and does not reset data.

For later manual migrations, use a separately reviewed operator procedure and matching
checkout. Account provisioning never upgrades/stamps a mismatched database automatically.
A paid shell/pre-deploy hook remains optional and is not required by the free Blueprint.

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
