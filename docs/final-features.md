# Volunteer Desk final feature guide

**Submission scope, December 11, 2026:** remain on the current Render evaluation deployment (database expiry December 13 is acceptable). Long-term hosting and Docker verification are out of scope. Apply migration `0012_ownership`; see [final corrections report](final-corrections-report.md).

This guide describes the current authenticated application and supersedes earlier milestone descriptions of greedy scheduling, unavailable priority credits, or external notification delivery. The Stage 2 design and localStorage development prototype remain available. Production uses the existing React/Flask/SQLAlchemy session and organization boundaries.

## Installation and demonstration

From the repository root, with Python 3.12+ and Node 22.12+:

```sh
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt
npm ci
.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
.venv/bin/python -m flask --app backend/volunteer_scheduler run --port 5000
# In a second terminal:
npm run dev
```

Open `http://localhost:5173/#/register`. Register, create an organization, and open **Account security** to generate and save recovery codes. Existing accounts and organizations are preserved; no reset or seed is required. Neither email nor phone is verified by this application.

1. Open **Import volunteers**. Download the sample CSV, upload CSV/XLSX, map columns, and review rows. Correct invalid rows in the source and upload again, or intentionally exclude them. A possible duplicate starts unchecked; choose to keep it separately when appropriate. Confirm qualifications before importing them.
2. Open **Invitations**. Select existing profiles, including multiple profiles for an authorized contact, or leave the selection empty to create one profile on acceptance. Copy the new link and distribute it yourself. The full token is displayed only at creation.
3. Open the link in another browser session. Register or sign in, then explicitly accept. Existing profile IDs are linked without copying records. New registrations receive no access to existing organizations automatically.
4. In the volunteer portal, select a profile, save availability, review opportunities, and request eligible events. **My Profile** edits permitted name/contact/preferred-role fields. It cannot change status, qualifications, account grants, or credit balances.
5. Create upcoming Open events with roles. Optionally enable **Enable Volunteer Fairness and Priority Credits** in Organization Settings.
6. Select events in Scheduling, generate a proposal, review vacancies and candidate explanations, and make adjustments. Only group separation can be overridden, with explicit recorded approval. Approve and publish. The portal then shows confirmed assignments.
7. Open Reports and Statistics. Official assignment totals come from current published rows. Review coverage, priority and role demand, engagement, eligible requests, credit distributions/history, date filters, and CSV exports. Revise or cancel an event and inspect the corrected credits and reporting.
8. Sign out, choose password recovery, and use one saved code to set a new password. The code cannot be reused and all existing sessions are invalidated.

## Scheduling algorithm and resource limits

`services/optimizer.py` implements deterministic, bounded branch-and-bound in Python with no solver service, external API, model download, or solver dependency. The old pure greedy engine remains for development prototype parity tests; authenticated generation uses the optimizer.

Each variable represents a volunteer unit at an event. A unit is an individual or a Required Together group. Its domain contains all explored feasible role permutations, plus no assignment. Group members consume individual positions and are committed atomically. An incumbent is constructed before exploring alternatives; search can reassign a flexible person to recover a position that greedy ordering leaves empty.

The objective is lexicographic, not a weighted sum:

1. Hard feasibility.
2. Filled positions at High priority events, then Medium, then Low. This also maximizes total coverage once higher levels are fixed.
3. Fulfilled requested events, then requested roles, then preferred role names.
4. Event-aware priority credits for assigned requesters, only when enabled (see corrected policy below).
5. Minimize squared workload, including commitments outside the selection.
6. Retain exact existing volunteer/role/event placements when earlier objectives tie.

Stable event/date/time, volunteer and role ID ordering breaks remaining ties. Requests are preferences, never guaranteed assignments. Credit magnitudes cannot overcome coverage or request objectives.

The authoritative validator checks active status, Open events, full-interval availability, confirmed qualification requirements, role capacities, duplicate positions, overlaps, explicit event exclusions, organization scope, atomic groups, and preserved outside commitments. Unknown availability blocks placement. The existing model has no configurable hard workload cap; workload balancing is a soft objective. Single-day local events and the existing time/qualification rules remain unchanged.

Database inputs are loaded once for repeated optimizer validation. Defaults are `OPTIMIZER_SECONDS=2` and `OPTIMIZER_NODES=20000`; valid settings are 0.01–10 seconds and 1–100000 checks/nodes. Domains and traversal also have bounded option/stack limits. Very large groups (over 100), domains or searches are conservatively truncated. Input loading and final validation occur outside the search clock. On a limit, return the best validated feasible incumbent, possibly empty, and label it **feasible, optimality not proven**. Only fully explored search is labeled optimal. Coordinator adjustments clear the optimality claim.

Drafts retain optimizer metadata, objective values, elapsed search time, and the input credit balances. Candidate review explains eligibility failures; the scheduler explains the objective order and whether credits were considered. The algorithm does not calculate a per-person causal proof of why another feasible person won.

Existing organization writer locks, input fingerprints, revisions and idempotency keys remain authoritative. Fairness settings, balances and preferred roles participate in staleness detection. Generation never modifies published assignments or credits. Regeneration of an edited draft requires explicit discard confirmation. Publication validates again, changes only selected events, preserves outside decisions, and commits assignments, group approvals, credit decisions and in-app change records together.

## Fairness credits

Fairness is initially disabled, including on migrated organizations. Every volunteer starts at zero within their organization. When enabled at publication:

- An active requested event earns +1 if an eligible applicable placement exists and the volunteer receives no assignment there.
- An assignment at that eligible requested event spends one credit, up to the available balance. Assignment in another role at the same event fulfills the event-level request for this rule.
- No request, a withdrawn request, a cancelled event, unconfirmed availability/qualifications, a conflict with retained outside commitments, or an infeasible required group earns nothing.
- Eligibility is evaluated against scheduling inputs and outside commitments independently of who wins the final positions. Group eligibility searches require a full atomic role placement, honoring any explicitly approved exact group separation; conservative eligibility limits never invent an award.

`CreditOutcome` has a unique organization/event/volunteer key and preserves eligibility evidence and the source draft. Repeated publication and request churn cannot multiply an event award. `CreditTransaction` is append-only and records balance changes/corrections and reasons. Outcomes are replayed in first-publication order with event/ID tie breaks; an assignment can never spend a credit earned later in that order. If an earlier award is reversed after it was spent, later spending is recomputed to keep the final balance nonnegative. A reconciliation can produce a net zero transaction while correcting multiple decisions.

Revisions replace the effective decision, rather than adding another event award. Withdrawals and cancellations reverse affected decisions in their own transaction. An unchanged publication produces no duplicate credit transaction. Turning fairness off preserves history, removes all credit influence, and stops new awards/spending; historical corrections can still reverse prior decisions. Previously published events without fairness history are not retroactively seeded. Re-enabling permits evaluation during a subsequent publication.

Coordinators can inspect balances and paginated transaction history in Organization Settings and filtered analytics. Volunteers can see only their explicitly linked profiles' balances/history. There is no API to edit a balance directly.

## Invitations and account security

Invitations are random 256-bit, single-use bearer capabilities. Only SHA-256 token digests are stored. Coordinators choose an expiry from 1–30 days (default 7), inspect recent invitations, and revoke outstanding links. An invitation grants volunteer membership only; it cannot grant coordinator status. Expired/revoked/consumed links have a generic error. The organization writer lock serializes consumption and profile creation. A successful retry by the same account is idempotent.

Possession of a link authorizes the selected profile grants. Share it privately with the intended person; matching an email/name/phone never claims a profile. No profile contents are returned before authenticated acceptance. Revoking a used invitation is not a substitute for revoking profile access or membership. Existing delegated contact/profile access remains supported.

Users generate eight 128-bit recovery codes after confirming their current password in Account security. Only digests are stored. Codes appear only in that response and can be downloaded locally; do not put them in shared screenshots or source control. Regeneration invalidates the previous set, including unused codes. A conditional update consumes a code atomically in the same transaction as the password reset. Account locks serialize regeneration and reset. The existing scrypt password policy (12–128 characters), CSRF/origin protection and all-session credential revocation remain in place.

Recovery uses generic errors for wrong/missing/inactive accounts, invalid/used codes and invalid reset details. Login/recovery/invitation/import routes are rate limited; Redis is mandatory for fail-closed shared production quotas. Public registration now uses generic account-creation guidance rather than stating that an email exists. Automatic sign-in and differing success/failure responses still allow account-availability inference despite throttling. This is a known privacy limitation, not email verification. Losing both password and codes has no self-service bypass. Coordinators cannot reset a global account through their organization role.

Passwords, recovery codes and invitation tokens must not appear in logs. Gunicorn logs omit query strings, headers and request bodies. Links use a URL fragment, and consumption uses a CSRF-protected POST. Existing database parameter hiding and no-store API headers are preserved.

## Spreadsheet imports

Runtime dependencies added: **openpyxl** (MIT, XLSX reading) and **defusedxml** (safe XML parsing). `et-xmlfile` is openpyxl's transitive dependency. CSV uses Python's standard library. No spreadsheet service is involved. openpyxl itself recommends defusedxml for untrusted XML: [upstream security documentation](https://openpyxl.readthedocs.io/en/stable/).

Uploads use JSON with a filename and base64 file content, compatible with the existing CSRF API client. Limits are 512 KiB compressed, 500 data rows, 40 unique nonempty headers, 5000 characters per cell, a 2,097,152-character total decoded cell-text budget (including repeated shared strings), 200 XLSX archive parts, 8 MiB total expanded data, 2 MiB per part, and restricted compression ratios. Sparse cell coordinates are checked before worksheet allocation. Encrypted entries, macros, external workbook links, invalid archives, XML entities, formulas, malformed CSV and unsupported formats are rejected. Only the first worksheet is imported. Unicode UTF-8 text is supported; login/contact email addresses follow the existing ASCII policy.

Google Forms response spreadsheets can be imported directly: open the responses in Google Sheets and choose **File → Download → Comma-separated values (.csv)** or **Microsoft Excel (.xlsx)**. Common headers (First Name, Last Name, Full Name, Email Address, Phone Number, Qualifications, Preferred Roles and Notes) receive editable mapping suggestions; Timestamp and unknown columns are ignored unless explicitly mapped. Full name is suggested in preference to split name columns when both exist.

Map Full name or both First name/Last name, Email, Phone, Qualifications, Preferred roles and Notes. Commas or semicolons separate qualification and preferred-role lists; repeated choices are removed. CSV quoting keeps commas inside response cells separate from column delimiters, and multiline notes and empty optional cells are preserved. Qualification tags are coordinator-attested only after explicit confirmation. Preferred roles are soft name matches, not qualifications. Formula-like text values are rejected conservatively; no formulas/macros execute. Phone values may start with `+`. Exported CSV retains the existing formula-injection protection.

Name/email/phone matches against volunteers, contacts and other uploaded rows produce warnings, never automatic merges or household links. Invalid rows cannot be confirmed; exclude them deliberately or correct and reupload. Confirmed duplicates are distinct profiles with separate IDs. Imported profiles have no password, login or profile-access grants. Invite them separately.

The confirmation checkbox **Set imported volunteers as available at all times** starts checked. It creates recurring availability for all seven days, from midnight through the latest supported same-day time (`23:59:59.999999`), within the import transaction. Other scheduling constraints still apply. Uncheck it to leave availability unknown. Coordinators and explicitly authorized volunteers can edit the saved availability afterward. Older API clients that omit `initialize_availability` retain unknown availability; explicit boolean choices participate in import retry/idempotency checks.

A persisted 24-hour preview records the mapping's normalized results and a roster fingerprint. Changed mappings or a changed roster require re-review. Confirmation uses a writer lock and a single transaction for all selected profiles/qualification links. A retry of the identical confirmation returns its saved summary; a different selection after completion is rejected. Raw rows and preview contents are cleared after success. Expired batches are removed on the next upload; up to 20 recent batches per organization bound retained source data. Back up the database according to your own privacy/retention policy.

## Reports and metric definitions

The existing accessible reports workspace is extended; no paid analytics or tracking is used. Existing date/event/role/volunteer/group/status filters, zero-based charts with text/table equivalents, CSV downloads and printing remain.

- Official assignments are current `PublishedAssignment` rows only, excluding cancelled events. Drafts and superseded runs never add assignments. Existing draft-event demand can appear in staffing planning, explicitly separate from assignment counts.
- Filled positions cap distinct published volunteers at each role's required count. Unfilled = max(0, required − filled). Fill rate = total filled / total required; zero demand is N/A. Priority/role coverage uses the same denominators.
- Staffing completion rate = fully staffed noncancelled events with positive demand / noncancelled events with positive demand. Events with zero positions are excluded from this denominator.
- Average assignments per active volunteer = assignments held by the selected active volunteer cohort / active volunteers in that cohort. Assignment distributions include people with zero assignments.
- Most requested events count distinct volunteers with active requests per event; several role requests do not multiply one person.
- Qualification demand sums required slots on roles requiring each qualification; one role can contribute to several qualifications. Active qualification counts are current profile records, not full availability/conflict eligibility.
- Current priority balances use all organization history for the selected volunteer cohort. Effective earned/spent credits and eligible fulfilled/unfulfilled event requests use selected event dates and saved credit decisions. No pre-feature or fairness-disabled outcomes are fabricated.
- Eligible request fulfillment rate = eligible assigned outcomes / (eligible assigned + eligible unfulfilled outcomes). Repeatedly missed opportunities means at least two effective unfulfilled eligible requested events in the selection.
- Credit transaction activity uses transaction dates and selected event scope, whereas balances are current snapshots. Positive/negative net changes include corrections, so they are labeled ledger changes rather than pretending every correction is a fresh earned/spent opportunity.
- Existing role-request satisfaction retains its source-publication snapshot denominator: matching assignments / assignments with recorded role requests. It is different from event-level eligible-request fulfillment and is labeled accordingly.
- Scheduled assignments/hours never mean attendance, actual service or completed hours. Unequal counts do not establish unfairness; availability, qualifications, requests and groups differ.

Reports remain read-only, organization scoped, bulk loaded, capped at 20,000 rows per dataset/100,000 total, and rate limited. Very large selections require narrower filters. Historical live notification records remain readable, while external delivery cannot be invoked. Production Notifications shows real in-app publication/change records. The old simulated composer and preferences remain development-only for prototype/regression compatibility and are explicitly labeled simulations.

## Migrations and deployment

Apply `0011_final_features` after backing up the existing database:

```sh
.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
.venv/bin/python -m flask --app backend/volunteer_scheduler db check
npm run build
```

New tables: `recovery_codes`, `invitations`, `import_batches`, `credit_outcomes`, `credit_transactions`. Additive columns: organization fairness setting (false), volunteer notes/preferred-role list (empty), draft optimizer metadata (nullable). Existing rows, IDs, passwords, memberships, drafts, assignments and notification history are retained. No synthetic historical credits are seeded. Populated feature-history downgrade is blocked unless the operator deliberately supplies `-x allow_feature_data_loss=true` after backup. Existing notification downgrade protections still apply.

New environment settings: `OPTIMIZER_SECONDS`, `OPTIMIZER_NODES`, `RECOVERY_RATE_LIMIT` (default `5 per minute;30 per hour`), and optional `FRONTEND_DIST` for same-origin self-hosted static assets. Existing database, secret, trusted-host, public-origin, Redis and cookie settings remain required in production. SMTP/Twilio variables have been removed and are ignored; `NOTIFICATION_MODE` cannot enable external delivery. No API/provider keys are needed.

Render compatibility is preserved, but the checked-in free database expires after 30 days and is unsuitable for indefinite use. Render also has ephemeral local storage, usage limits, and free Redis state that is lost on restarts: [current Render free-plan documentation](https://render.com/docs/free). This infrastructure does **not** satisfy an indefinite $0 hosted database requirement. No paid upgrade or expiring trial is assumed in the project.

A durable self-hosted option is supplied in `Dockerfile`, `compose.yaml` and `deployment/Caddyfile`. It uses PostgreSQL, Redis and Caddy with local HTTPS and persistent named volumes, without a cloud account or billing details. On equipment you already have, generate local secrets:

```sh
python3 - <<'PY'
from pathlib import Path
import secrets
p=Path('.env')
if p.exists():
    raise SystemExit('Keep your existing .env; do not overwrite running database credentials.')
p.write_text('VD_DATABASE_PASSWORD='+secrets.token_hex(32)+'\nVD_SECRET_KEY='+secrets.token_hex(48)+'\n')
p.chmod(0o600)
PY
docker compose up --build -d
```

Caddy's local CA is not publicly trusted. For local browser HTTPS, export its public root certificate and trust it in your operating system/browser using your normal certificate-management procedure:

```sh
docker compose cp web:/data/caddy/pki/authorities/local/root.crt /tmp/volunteer-desk-local-root.crt
```

Open `https://localhost/#/register` after trusting the local CA. Ports bind to loopback only. Do not expose database/Redis ports or commit `.env`. Back up PostgreSQL and named volumes; `docker compose down` preserves them, while `down -v` destroys them. Public self-hosting needs an existing host/network and an appropriate HTTPS origin/proxy configuration. The application has no subscription or usage-based service fee; hardware, electricity and network availability are not provided free by this repository.

Docker/PostgreSQL/Caddy startup must be verified on a Docker-enabled host; see the development report for exactly what was executed here. No live cloud deployment, public certificate, paid service or external messaging is required or performed.

## Tests and review

```sh
.venv/bin/python -m pytest backend/tests
npm test
npm run build
npx playwright install chromium
npm run test:e2e -- --workers=1
npm run test:e2e:production
# Migration checks use an isolated database for experiments, not your working data:
SQLALCHEMY_DATABASE_URI=sqlite:////tmp/volunteer-migration-check.sqlite3 \
  .venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
SQLALCHEMY_DATABASE_URI=sqlite:////tmp/volunteer-migration-check.sqlite3 \
  .venv/bin/python -m flask --app backend/volunteer_scheduler db check
git diff --check
```

New tests cover optimizer alternatives versus exhaustive small instances, deterministic ordering, limits, priority/credits, ledger publication/revisions/cancellation/disabled policy, rollback, invitation profile scoping/expiry/revocation/single use/concurrency, password recovery/regeneration/session revocation/concurrency, CSV/XLSX parsing and archive attacks, explicit duplicate handling, import rollback/stale previews, exact reporting, profile editing authorization, and complete browser workflows at desktop/tablet/mobile sizes. Provider transport tests were updated to verify the intentionally retired functionality cannot send; migration-head assertions now expect 0012. Existing operational workflows and validation tests remain in the suite.

## December 11 corrections: ownership, fairness, onboarding and history

New organizations record their creator as owner. Migration 0012 assigns an existing organization only when it has exactly one active coordinator membership; ambiguous organizations retain a null owner and cannot be deleted through the UI. An operator must review the active coordinator identities and explicitly set `organizations.owner_user_id` for ambiguous cases, using authenticated database administration and an audited backup procedure. There is no public ownership-claim endpoint.

Organization Settings provides an owner-only permanent deletion form requiring the exact organization name, current password and confirmation. The backend rechecks ownership and revision under the organization writer lock, deletes scoped tables in reverse foreign-key order in one transaction, and preserves global users, credentials, sessions, recovery codes and all other organizations. Foreign keys protect against concurrent child insertion; conflicts roll back. Backup copies are not guaranteed to be erased.

Optimization now replays historical credit decisions separately for each selected event. For an already published event it uses only OTHER events' outcomes whose events were first published before that event's first publication timestamp, applying +1 for earned decisions and spending at most the replayed balance for assigned decisions. Events first published at or after the cutoff, including events in the same publication batch, are excluded. Legacy outcomes without a saved publication timestamp use outcome creation time. New events use all existing other-event outcomes. Drafts never contribute hypothetical credits. This restores credits spent on the event itself and excludes credits earned from missing that same event. Simultaneous selection never changes this rule: an existing and a new event can deliberately use different balance maps. `optimizer_metadata.event_credit_balances` records the exact map; `credit_balances` is the current balance snapshot for display. Historical corrections change the replayed inputs legitimately; changed availability, requests, role requirements and manual controls can still alter assignments. The objective hierarchy remains unchanged.

While disabled, an existing volunteer/event outcome is voided only if its eligible request is no longer established or its own assigned/unassigned outcome changed. Replacing a different volunteer no longer erases an unaffected missed-request credit. No new outcomes are created while disabled. Cancellation, withdrawal and dependent-spending replay continue to produce append-only corrections with nonnegative balances.

The volunteer dashboard alone shows a short Earn / Use / Get priority explanation and a prominent balance. Disabled organizations show preserved balances and a short disabled notice. Expand My credit history to page through 100 transactions at a time using Previous/More controls, with event names, dates, signed changes, balance after and reasons. Other profiles and organizations remain inaccessible. Status/error/empty states use the existing resource component.

After registration, a visible account recovery reminder offers setup or deferral, including on invitation journeys. Setup confirms the password, displays newly generated codes once and permits copy/download. The reminder is refreshed after issuance and disappears when unused codes exist; deferral is in memory only and can remind again in a later workspace visit. No codes or passwords are persisted to browser storage. The return link preserves the pending invitation/workspace path.

Standard browser artifacts use `test-results/browser`; built-frontend artifacts use `test-results/production`. These ignored directories no longer erase each other's output. Required responsive checks include 375, 768 and 1440 pixels. This testing is not a complete WCAG or screen-reader certification.
