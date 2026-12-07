# Provision the first Render coordinator from your local terminal

New users can choose **Create Account** on the login page and create their own organization
without this procedure. This optional operator workflow uses the trusted Flask CLI against
Render PostgreSQL over TLS for account maintenance and existing-organization grants.
It adds no administrative HTTP endpoint and requires no paid Render shell or job.
**Nothing in this guide has been run against the hosted database by the coding agent.**
You explicitly authorize each connection/write by running the commands yourself.

The production CLI now requires an interactive terminal, a typed host/port/database
confirmation **before connecting**, and a read-only check that the database's Alembic
heads exactly match this checkout. It never automatically migrates, stamps, resets or
creates tables. A mismatch or connection error stops before the password prompt/write.
Existing development CLI behavior is unchanged. The guard also covers `set-password`,
`grant-coordinator` and `grant-volunteer`; it does not add an HTTP bootstrap mechanism.

## 1. Verify the target in Render

1. Use the exact migration history deployed to the running backend. Check the API service's
   deployed commit/release in Render. This provisioning change has **no domain migration**;
   the current local head is `0009_portal`. Do not provision from a checkout with different
   migrations merely because the app's `/api/health` responds—health is liveness, not proof
   of current database migrations. `/api/ready` is the existing dependency/schema check.
2. In Render, open the **PostgreSQL resource referenced by volunteer-desk-api**, not another
   project/staging database. Verify that resource is the source of the API's
   `SQLALCHEMY_DATABASE_URI` environment reference.
3. On the PostgreSQL page, open **Connect → External** (connection URLs are also available
   from **Info**). Copy the **External Database URL**. Keep it in your password manager or
   paste it only into the hidden terminal prompt below. Never paste it into chat, a command
   argument, a repository file, an issue or a log. Do not use the internal URL from a laptop.
4. Independently note the database's external **hostname**, **port** (normally 5432), and
   **database name** from the same resource. These are the non-credential target identifiers
   you must compare with the CLI confirmation. The CLI never echoes username/password/URL.
5. Under **Info → Networking / external access controls**, temporarily allow only your current
   public IP (`YOUR_IP/32` for IPv4). Do not allow `0.0.0.0/0`. Keep existing internal backend
   connections unchanged. Remove this temporary rule when finished.

Render documents external URLs, TLS and IP restrictions in
[Create and Connect to Render Postgres](https://render.com/docs/postgresql-creating-connecting).
External connections require TLS. This CLI refuses provisioning unless the URL explicitly
contains `sslmode=require`, `verify-ca` or `verify-full`; the commands below add `require`
if no mode is supplied. A conflicting/disabled mode is rejected, not silently accepted.

## 2. Open a temporary Bash environment

Start a temporary Bash shell first, on your own machine:

```sh
bash --noprofile --norc
```

After its prompt appears, run the following inside that shell. These setup commands do not
connect to Render:

```bash
cd /home/anthony/eecs497
set +x
source .venv/bin/activate
python -m pip install -r backend/requirements.txt

# Clear inherited targets and libpq routing/schema overrides.
unset DATABASE_URL SQLALCHEMY_DATABASE_URI PUBLIC_ORIGIN FLASK_APP
unset PGHOST PGHOSTADDR PGPORT PGDATABASE PGUSER PGPASSWORD
unset PGSERVICE PGSERVICEFILE PGOPTIONS

export APP_ENV=production
export FLASK_DEBUG=0
export TRUST_PROXY=false
export TRUSTED_HOSTS=localhost
export RATELIMIT_STORAGE_URI=redis://127.0.0.1:6379/0
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"

read -r -s -p 'Render External Database URL (hidden): ' SQLALCHEMY_DATABASE_URI
printf '\n'
if [[ "$SQLALCHEMY_DATABASE_URI" != *"sslmode="* ]]; then
  if [[ "$SQLALCHEMY_DATABASE_URI" == *"?"* ]]; then
    SQLALCHEMY_DATABASE_URI="${SQLALCHEMY_DATABASE_URI}&sslmode=require"
  else
    SQLALCHEMY_DATABASE_URI="${SQLALCHEMY_DATABASE_URI}?sslmode=require"
  fi
fi
export SQLALCHEMY_DATABASE_URI
```

Use your repository path if it differs. Install/create the existing `.venv` first if absent.
Use an ordinary interactive terminal, not a pipeline, here-document of credentials, CI job,
`tee`, terminal recording or debug shell. Do not run `env`, `printenv`, `echo` on the URL,
`set -x`, or a Flask development server in this environment.

Configuration used by this repository:

| Variable | Purpose in this local CLI session |
| --- | --- |
| `SQLALCHEMY_DATABASE_URI` | Hidden external PostgreSQL URL; takes precedence over `DATABASE_URL` |
| `APP_ENV=production` | Enables explicit provisioning target/schema guards and production validation |
| `SECRET_KEY` | Fresh local-only random key; captured into the environment without terminal output |
| `RATELIMIT_STORAGE_URI` | Syntactically valid localhost Redis URL; no Redis connection is made by these commands |
| `TRUSTED_HOSTS=localhost` | Satisfies application configuration; no local HTTP server is started |
| `FLASK_DEBUG=0`, `TRUST_PROXY=false` | No debugger or proxy trust needed for local CLI |
| `PUBLIC_ORIGIN` | Unset locally; avoids inheriting hosted HTTP proxy settings |

You do **not** need Render's real SECRET_KEY or Redis credentials. The temporary signing
key never signs hosted sessions, and the CLI does not execute login/rate-limit checks.
The unused Redis setting does not enable a memory fallback or change the deployed service.
Only the external database credential is required locally. The app normalizes standard
`postgres://`/`postgresql://` URLs to `postgresql+psycopg://`, preserving escaped passwords
and query parameters. PostgreSQL routing overrides in the URL/environment are refused so
that the displayed hostname/database actually identify the configured connection target.

## 3. Create the account explicitly

This is the first command below that can connect/write to the production database.
Run it only when you intend to provision the account:

```bash
python -m flask --app backend/volunteer_scheduler auth create-user
```

Prompts occur in this order:

1. **Email** and **Display name**. Enter the intended coordinator identity. They are prompted
   so you do not need to put the account email/name in shell history.
2. **Production database target: HOST:PORT/DATABASE**. Compare every component with the Render
   resource you independently identified above. Do not confirm an unexpected target.
3. Type the entire prompted string, for example the pattern
   `PROVISION HOST:5432/DATABASE`, using the real identifiers shown. There is no `--yes`
   bypass; a mismatch, cancellation or noninteractive input stops before connecting.
4. The CLI reads the actual Alembic head(s) and compares them with the local migrations.
   Expect **Database migrations match this checkout.** If not, stop and verify the deployed
   release/migration process. This provisioning task does not run `db upgrade` or reset data.
5. **Password** and **Repeat for confirmation**. Both use hidden input. Choose 12–128 characters
   as required by the existing password policy, preferably a password-manager-generated value.
   Do not pass a password as an option, environment variable or command-line argument.
6. **User created.** The database stores a scrypt hash, not the password. No password/hash or
   full database URL is printed by this workflow. Expected connection errors are redacted.

If the email already exists, the CLI refuses to overwrite it. Stop and verify that identity;
do not automatically run `set-password` or change an existing membership. Password resets
and role conversions require a separate deliberate administrative decision. A failed
confirmation/schema check creates no account and modifies no existing data.

## 4. Establish organization coordinator access

Creating a user creates a login identity, not an organization membership. Choose the correct
case deliberately; neither branch runs automatically:

**New database / no organization:** sign in at
[the deployed frontend](https://volunteer-desk-frontend.onrender.com/#/login). An empty
organization list is expected. Use the existing authenticated **Create organization** UI.
That operation atomically makes the signed-in creator the new organization's coordinator.
The same organization creation flow is available to accounts created through public registration.

**An organization already exists:** obtain its exact existing UUID from your trusted
organization records/operator; do not guess. In the same temporary terminal, run:

```bash
read -r -p 'Coordinator account email: ' COORDINATOR_EMAIL
read -r -p 'Existing organization UUID: ' COORDINATOR_ORGANIZATION_ID
python -m flask --app backend/volunteer_scheduler auth grant-coordinator \
  --email "$COORDINATOR_EMAIL" \
  --organization-id "$COORDINATOR_ORGANIZATION_ID"
```

This existing command requires an active user and an existing organization. It again requires
production-target confirmation and matching schema before connecting/provisioning. It adds
only the requested membership and refuses duplicate/existing memberships instead of silently
changing their roles. This command takes no account password. Sign out/in or refresh the
organization list afterward to see coordinator access.

## 5. Clean up and test

```bash
unset SQLALCHEMY_DATABASE_URI DATABASE_URL SECRET_KEY RATELIMIT_STORAGE_URI
unset COORDINATOR_EMAIL COORDINATOR_ORGANIZATION_ID
exit
```

This exits the temporary Bash shell. Remove your temporary external database IP rule in
Render immediately. The running backend continues using its unchanged internal connection.

Post-provisioning checklist:

- Sign in at `https://volunteer-desk-frontend.onrender.com/#/login` using the created account.
- Refresh: your session remains signed in. Confirm the intended organization and coordinator
  role (or create the initial organization explicitly if none exists).
- Open coordinator pages such as Volunteers, Events and Scheduling. Merely viewing them
  should not create demo data or modify existing records.
- Sign out, then refresh a protected page: it should require sign-in again.
- Sign in again and confirm coordinator access still works. Incorrect-password errors must
  remain generic; do not record passwords, cookies or CSRF tokens while inspecting the browser.
- Confirm the external database IP exception has been removed. No HTTP provisioning endpoint
  was added and no Render redeploy is needed just to run these local guarded CLI commands.

The guard confirms configured target identifiers and schema, not a cryptographic production
identity. You must compare them with the correct Render resource and use the intended secure
URL. There has been no live database connection, account creation, data reset, commit or push
by the coding agent. Tests use isolated SQLite databases and simulated PostgreSQL target labels;
real TLS/Render connectivity is verified only when you explicitly execute this workflow.
