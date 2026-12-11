# Volunteer Desk previous-phase development report

**December 11 corrections:** [current issue-resolution, testing and submission report](final-corrections-report.md) supersedes the prior-phase limitations and policies below. Render expiry December 13 is accepted for this submission; long-term hosting is out of scope.

Date: December 10, 2026. This report covers repository implementation and local verification. It does not claim a live cloud deployment or a Docker/PostgreSQL infrastructure test.

## 1. Initial repository state

The working tree was initially clean. The existing application used React 19, Vite, React Router, Flask, SQLAlchemy, Alembic, Flask-Login, Flask-WTF and Flask-Limiter. The authenticated coordinator workspace already preserved the Stage 2 layout. Its separate development prototype used localStorage and independent fixtures.

Working features included account registration with automatic sign-in, organization creation/membership checks, contact/volunteer directories, event and role editing, structured availability, qualifications, required-together groups, exclusions, volunteer profile grants, requests, draft review/manual adjustments, group-separation approval, publication and a substantial accessible reporting workspace.

The authenticated scheduler was deterministic greedy placement. Reports explicitly marked priority credits unsupported. There was no persistent credit policy/ledger, invitation onboarding, recovery-code mechanism or spreadsheet import workflow. Live SMTP/Twilio delivery and simulation tools existed. Alembic head was `0010_notifications` with 31 application tables. The Render Blueprint included an expiring free PostgreSQL database.

Baseline verification was rerun against an unchanged HEAD archive in an isolated temporary checkout so implementation edits could not alter migration files during the baseline run: **591 backend tests passed**. The original **4 Node test-file entries passed**, and the original production build succeeded.

## 2. Features implemented

| Area | Result | Important files |
| --- | --- | --- |
| Scheduling | Bounded deterministic branch-and-bound; atomic group/role alternatives; strict objective hierarchy; validated incumbent/fallback; recorded optimality/limit metadata; existing review/edit/publish controls retained | [optimizer.py](../backend/volunteer_scheduler/services/optimizer.py), [scheduling.py](../backend/volunteer_scheduler/services/scheduling.py), [workflow.py](../backend/volunteer_scheduler/services/workflow.py), [SchedulingWorkflow.jsx](../src/pages/SchedulingWorkflow.jsx) |
| Fairness | Organization toggle; event/volunteer outcomes; eligibility evidence; publication-only earn/spend; append-only corrections; cancellation/withdrawal/revision reconciliation; coordinator and own-profile history; analytics | [fairness.py](../backend/volunteer_scheduler/services/fairness.py), [features.py models](../backend/volunteer_scheduler/models/features.py), [FeatureManagement.jsx](../src/pages/FeatureManagement.jsx), [VolunteerPortal.jsx](../src/pages/VolunteerPortal.jsx) |
| Registration/invitations | Existing registration preserved; scoped single-use invitation links; expiry/revocation; safe existing-profile grants and multiple-profile contacts; new-profile acceptance; no automatic access from email matches | [onboarding.py](../backend/volunteer_scheduler/services/onboarding.py), [features.py API](../backend/volunteer_scheduler/api/features.py), [AccountSecurity.jsx](../src/auth/AccountSecurity.jsx), [FeatureManagement.jsx](../src/pages/FeatureManagement.jsx) |
| Recovery | Password-confirmed code generation/regeneration; eight high-entropy hashed codes; one-time display/download; atomic single-use reset; all-session invalidation; rate limiting and generic reset errors | [onboarding.py](../backend/volunteer_scheduler/services/onboarding.py), [AccountSecurity.jsx](../src/auth/AccountSecurity.jsx), [features.py API](../backend/volunteer_scheduler/api/features.py) |
| Importing | CSV/XLSX upload; mapping; sample and validated preview; explicit row exclusion/duplicate confirmation; qualification attestation; transactional confirmation; idempotent summary; template download | [importing.py](../backend/volunteer_scheduler/services/importing.py), [FeatureManagement.jsx](../src/pages/FeatureManagement.jsx), [features.py API](../backend/volunteer_scheduler/api/features.py) |
| Analytics | Published-data coverage and participation preserved; priority coverage, staffing completion, active-volunteer averages, request demand, role/qualification demand, current credit balances/distributions, eligible request outcomes and correction history added | [reporting.py](../backend/volunteer_scheduler/services/reporting.py), [report_exports.py](../backend/volunteer_scheduler/services/report_exports.py), [Reports.jsx](../src/pages/Reports.jsx) |

Volunteers can also edit permitted profile name/contact/preferred-role fields without gaining access to qualification, status, membership or credit controls.

## 3. Existing work preserved

The existing architecture, route structure, Stage 2 grayscale panels/sidebar, responsive layout, calendar, dashboard, organization switching, contact accounts, delegated profile access, qualifications, availability, group/exclusion rules and manual scheduling workflows remain. New management routes extend the existing navigation.

Drafts and published assignments remain separate. Generation does not change official counts or credits. Regeneration requires explicit confirmation before discarding the displayed draft's edits. Publication preserves events outside its selection. Existing revision checks, input fingerprints, organization locks, idempotency keys, CSRF/origin checks, hashed passwords, revocable sessions and server-side organization authorization remain in use.

Reporting continues to distinguish scheduled assignments/hours from actual attendance/service and uses current published rows rather than accumulating old versions. Date/entity filters, CSV injection protection, complete filtered exports, browser printing and accessible charts with equivalent tables remain. The independent localStorage prototype and its parity fixtures were not rewritten.

## 4. Architectural decisions

The optimizer is local Python branch-and-bound over atomic unit/event role domains. This avoids paid APIs and the installation/memory burden of a heavyweight solver while improving the concrete greedy failure cases. Default search limits are two seconds and 20,000 checks/nodes, with additional domain/stack bounds. A feasible incumbent is validated before persistence and again at publication. Fully exhausted search can be described as optimal; truncated search cannot. Objective precedence is lexicographic: High/Medium/Low coverage, event/role requests and preferred roles, enabled credits, workload balance, then retention. Minor preferences or large credit balances cannot outweigh earlier objectives.

Validation inputs are bulk loaded into a reusable context for repeated search checks. Existing problems entirely outside a selected scope remain visible without blocking an independent selected publication. This preserves outside commitments while preventing cross-scope conflict violations.

Fairness uses one effective outcome per organization/event/volunteer and an append-only transaction ledger. First-publication-order replay handles earlier reversals after later credit spending without creating negative balances. Eligibility is independent of the final winners, respects outside commitments and required groups, and honors exact approved group-separation exceptions. Disabling fairness freezes new awards/spending while still permitting corrections to old decisions.

Invitations and recovery codes use cryptographic randomness with SHA-256 digests of high-entropy secrets; passwords retain the existing scrypt policy. Invitation profile targets come from a coordinator-approved server record, never from acceptance input or matching contact data. Consumption is serialized and transactional. Password reset uses the existing credential-change session-revocation hook.

Imports use persisted, expiring normalized previews, roster fingerprints and explicit confirmation. They never infer that a shared name/contact represents one person. Confirmation creates separate profiles and qualification links atomically, without creating credentials or granting access.

Production messaging is in-app only. External delivery code and provider configuration were removed/disabled. Explicitly labeled legacy simulations remain development-only for compatibility with prototype and existing regression workflows; live adapters cannot be re-enabled by old environment variables.

## 5. Database migration

[0011_final_features](../backend/migrations/versions/0011_final_features_final_features_credits_invitations_.py) adds five tables: recovery codes, invitations, import batches, credit outcomes and credit transactions. It adds organization fairness (default false), volunteer notes/preferred roles (empty), and optional draft optimizer metadata. The application now registers 36 tables.

Upgrade preserves existing IDs, users/passwords, memberships, contacts, profiles, availability, qualifications, groups, events, drafts, published assignments and notification history. It does not fabricate historical credits. SQLite column additions use direct additive ALTERs to avoid copying referenced parent tables. Existing-data migration tests and foreign-key checks cover preservation. Populated downgrade is guarded, and older notification/organization downgrade protections remain.

Apply migrations after taking a backup; never reset a working database to obtain the new schema.

## 6. Dependencies and configuration

New runtime libraries are `openpyxl>=3.1.5,<4` for XLSX and `defusedxml>=0.7.1,<1` for XML defenses. `et-xmlfile` is an openpyxl transitive dependency. CSV uses the standard library. No optimizer, notification, identity, analytics or external AI service is required. Existing pytest and Playwright tooling is reused.

New settings are `OPTIMIZER_SECONDS`, `OPTIMIZER_NODES`, `RECOVERY_RATE_LIMIT` and optional `FRONTEND_DIST`. Existing production PostgreSQL, shared Redis, secret, trusted-host, HTTPS/proxy and cookie requirements remain. SMTP/Twilio settings have been removed and cannot enable delivery. See [the full feature guide](final-features.md) for policies, limits and API workflows.

## 7. Bugs found and fixed

- Greedy placement could use a flexible volunteer on a general position and leave a specialized position empty. The optimizer finds the feasible alternative; a regression compares the old and new results.
- Greedy role ordering inside a required-together group could discard a whole feasible group. Domain permutation search recovers the atomic placement.
- Repeated validator database reads multiplied search work. A reusable, bulk-loaded validation context removes that repeated input loading.
- Invalid pre-existing placements wholly outside the selected events could block unrelated publication. Scope-aware checks preserve those records and validate interactions with the actual proposal.
- Adding optimizer metadata after the initial ORM flush could increment a new draft's revision unexpectedly. Metadata is persisted without an extra draft revision; explicit edits clear the optimality claim.
- Fairness eligibility initially omitted approved group separations. It now uses the applicable exact approval, with saved override evidence and a dedicated regression.
- An automatically generated SQLite migration attempted table-copy operations on a referenced organization table. Direct additive column changes preserve foreign keys and existing records.
- The overview CSV exporter assumed every summary entry was a dictionary after new list-valued demand tables were added. It now exports each defined section with explicit headers.
- XLSX shared strings can amplify decoded cell text beyond archive byte limits. A total decoded-character budget now rejects that amplification before persistence, with an adversarial workbook regression.
- Recovery-code status reads originally shared the generation quota. Limiting POST generation separately prevents page refreshes from blocking recovery-code issuance; the quota behavior has a regression.
- The fairness toggle waited for a fetch before visually reflecting a click. It now gives immediate feedback, confirms persistence and restores the old setting on error.
- Old model-count/head expectations and unsupported-credit assertions were updated to the actual new contracts. Retired live-provider transport tests were replaced by stronger tests that obsolete configuration and every legacy adapter entrypoint cannot send or poll.

## 8. Automated verification

The final backend collection contains **674 unique pytest cases**, including **81 cases in the new final-feature test module**. All cases were executed; three failures in the parallel regression batches were corrected and the affected Foundation/Reports modules were rerun successfully. Counts below overlap and must not be added as independent cases.

| Executed check | Actual result |
| --- | --- |
| Unchanged HEAD backend baseline | 591 passed |
| Models/readiness/foundation/rate-limit/portal batch | 165 passed; old model-export/count assertion failed, then corrected |
| Final features/events/notifications batch | 171 passed |
| Auth/registration/scheduling/disabled providers/deployment/provisioning batch | 169 passed |
| Reports/roster/organizations/workflow batch | 163 passed; two overview CSV cases failed, then corrected |
| Complete affected Foundation + Reports modules after fixes | 85 passed |
| Latest final-feature module, including approved override eligibility, XLSX amplification and recovery quota separation | 81 passed |
| Node test runner | 4 passed test-file entries; 0 failed |
| Clean complete standard browser run (one worker) | 64 passed in 1.8 minutes |
| Built production frontend browser smoke | 1 passed |
| SQLite `db upgrade` and `db check` | Successful; no new operations detected |
| PostgreSQL full migration SQL generation | Successful through 0011; no live connection attempted |
| Python compile and `git diff --check` | Successful |

Tests cover small exhaustive optimizer comparisons, deterministic ties, greedy counterexamples, group alternatives, priorities/credits/limits, publication and corrections, disabled policy, cancellation/withdrawal/request churn, failed transaction rollback, secure invitations/recovery and concurrent single consumption, profile permissions, real CSV/XLSX import and archive attacks, duplicate handling and stale previews, exact report scope/values, complete CSV/print output, and organization isolation. Browser tests cover the connected coordinator/contact/volunteer workflow and desktop, tablet and mobile layouts. The production smoke loads built assets through Flask and verifies the messaging composer and retired event reminder/replacement controls are absent.

Early runs during implementation found and exposed the bugs above. Browser processes were restarted after backend/frontend contract changes. Reports were also rerun with one worker to remove concurrent SQLite writer/host-load interference from the print scenario; all six report browser tests passed without reducing assertions or increasing their timeouts. A shared-label navigation race in the new recovery browser test was fixed by waiting for the recovery heading before entering its email. Repeating all four new feature browser scenarios twice produced 8 passes. No assertions or timeouts were weakened, and no tests were skipped or deleted to hide failures.

## 9. Production build

`npm run build` succeeds. The built application preserves the Stage 2 styling and includes the new pages. Production excludes the local demo and external-message simulation interface. The separate production browser configuration verifies same-origin static delivery, authentication, imports, invitations, recovery controls and real in-app updates.

## 10. Deployment readiness and exact verification limits

Local development, migrated SQLite workflows, the built frontend/static integration and PostgreSQL SQL compilation are verified. The existing Render layout remains compatible, but the existing Blueprint is an evaluation configuration rather than an indefinite free deployment.

[Dockerfile](../Dockerfile), [compose.yaml](../compose.yaml) and [Caddyfile](../deployment/Caddyfile) provide a durable self-hosted option with PostgreSQL, Redis, persistent volumes, local HTTPS and same-origin assets. These containers were **not started here**: this environment has no Docker, PostgreSQL server or Redis server executable. Consequently, Docker build/startup, live PostgreSQL transactions, Caddy CA trust, resource usage under hosted load and a real Render deployment remain unverified. PostgreSQL DDL/SQL compilation is not represented as a live PostgreSQL test.

No existing hosted data was migrated, no cloud deployment was created, no messages were sent and no paid account was configured. Use the guide's backup/migration/start commands on the intended host and complete that host's smoke checks before treating it as operational.

## 11. Zero-dollar budget finding

The application itself requires **no paid service, subscription, trial credit, billing information or AI API**. It can run locally on existing equipment with SQLite, or use the supplied open-source self-hosted stack. Existing hardware, electricity and network connectivity are outside what this repository can supply at no cost.

The current Render database expires after 30 days; free Redis is nonpersistent across restarts, and web/static services have resource limits. This configuration cannot be claimed to operate indefinitely at $0. No paid upgrade is silently assumed. These limitations were checked against [Render's official free-service documentation](https://render.com/docs/free).

## 12. Remaining limitations and incomplete verification

- Public registration intentionally retains the established explicit duplicate-email response and automatic sign-in. Login/recovery errors are generic and authentication is throttled, but registration still reveals account availability. Full registration enumeration resistance is a remaining privacy limitation.
- Email addresses and phone numbers are contact information, not verified identities. Invitations are sensitive bearer links; manual distribution must reach the intended person.
- Losing both password and recovery codes has no recovery bypass. A new account and explicit coordinator profile grant/invitation is a separate onboarding action, not a global-account reset.
- Large scheduling domains/searches can stop at documented limits and return a feasible incumbent without proven optimality. Input loading/final validation are outside the search timer. Eligibility search is conservative when its own bounds are reached.
- Existing hard workload caps, overnight events, travel time, qualification expiry/independent verification, actual attendance and actual service hours are not modeled. Workload balance is a soft objective; no unsupported hard cap or attendance result is invented.
- Credit eligibility/history begins with relevant fairness-enabled publication; older outcomes are not reconstructed. Balances are current snapshots while event outcomes and ledger activity use explicitly different date bases.
- Importing is bounded and uses the first worksheet. Formula-like values are rejected conservatively. Expired preview cleanup occurs on the next upload. Large datasets must respect the documented free-resource limits.
- Existing draft-event demand remains visible in planning reports, while only published placements contribute assignment totals.
- Live Docker/PostgreSQL/Redis/cloud operations and an indefinite public $0 host are unverified/unprovided. The supplied self-hosted option requires existing equipment and local operational verification.

## 13. Run and demonstrate

Follow [the installation and demonstration guide](final-features.md#installation-and-demonstration). In two terminals:

```sh
.venv/bin/pip install -r backend/requirements-dev.txt
npm ci
.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
.venv/bin/python -m flask --app backend/volunteer_scheduler run --port 5000
# Second terminal:
npm run dev
```

Register a coordinator, create an organization, save recovery codes, import profiles, privately share a profile-specific invitation, register/join as a volunteer/contact in another browser, record availability and requests, enable fairness, generate/review/publish, then inspect confirmed assignments and reports. Revise the schedule, withdraw a request or cancel an event to demonstrate corrections. Recover the account with a saved single-use code.

Verification commands:

```sh
.venv/bin/python -m pytest backend/tests
npm test
npm run build
npm run test:e2e -- --workers=1
npm run test:e2e:production
git diff --check
```

The normal backend command is sequential; the complete local regression was also divided into independent file batches to manage the long-running file-backed migration tests. No application data or shared test fixtures are required from a developer's working database.
