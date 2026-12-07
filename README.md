# EECS 497 · Volunteer Desk

Volunteer Desk uses React, Vite, Flask, and SQLAlchemy for authenticated organization, roster, event, availability, qualification, scheduling, notification, and reporting workflows. Reports derive statistics from saved organization data, support filtered CSV exports and browser printing, and distinguish assignments from attendance. Notification drafts, personalized previews, templates, delivery history, SMTP email, Twilio SMS, and a safe default simulation mode are implemented. The preserved development demo uses fictional browser data and independent localStorage persistence. See [backend setup and development](backend/README.md).

The authenticated workspace now restores the Stage 2 sidebar, organization switcher,
dashboard, event list/calendar, volunteer directory, and grayscale styling around
the current API-backed workflows. See [UI restoration and verification](docs/stage2-ui-restoration.md)
for the integration details and changed files. The development-only `/#/demo`
continues to use its separate fictional browser data.

## Run locally

Install **Node.js 22.12 or later** with npm, then run:

```sh
npm install
npm run dev
```

Start Flask as described in [backend/README.md](backend/README.md), then open **http://localhost:5173/#/login**. Choose **Create Account** to register with your name, email, password, and password confirmation. Registration signs you in automatically. Create your first organization from the welcome screen to enter its coordinator dashboard. Existing users can continue signing in normally.

The preserved prototype is available only on the Vite development server at **http://localhost:5173/#/demo**. Its localStorage key, fictional records, and coordinator workflows are unchanged. It is disabled in production builds. For a production build and local preview:

```sh
npm run build
npm run preview
```

Hash-based routes support refreshes without server route configuration. Changes persist in the same browser and origin. A different port, browser profile, or device has separate storage.

## Preserved development demo functionality

Priority 1 remains intact: organization creation/selection/switching, dashboard statistics, event list/calendar, event and role editing, volunteer search/filtering, multi-person accounts, profile editing/reassociation, and confirmed demo reset.

Priority 2 adds:

- Structured weekly availability with multiple intervals per day, and date-specific unavailable/available exceptions. Exceptions replace weekly availability for that date. An event must fit entirely within one interval; adjacent intervals are not merged. Missing availability remains unknown and is not automatically accepted.
- Confirmed volunteer qualification tags and explicit required tags on event roles. Matching is case-insensitive. Descriptive eligibility text is preserved; a nonempty description without explicit tags is **Eligibility not confirmed**, and blocks assignment to that role.
- Required Together scheduling groups with creation, membership editing, and confirmed removal. Groups have at least two valid profiles, and a person can belong to at most one group. Accounts and groups are independent. Removing a group never removes its people.
- Conflict checks for time overlaps, manual event exclusions, availability, inactive status, role eligibility, capacity, duplicate placements, and incomplete groups. Touching time endpoints do not overlap. Mutually exclusive events can both run with different people.
- A Scheduling workflow with configuration, a **Simulated Scheduling Preview**, event and volunteer views, derived coverage summaries, unfilled positions, candidate explanations, and current schedule status.
- Manual removal, replacement, and assignment to empty positions. Candidate review shows availability, eligibility, groups, and specific reasons a person cannot be assigned. Only group separation can be overridden, with explicit confirmation recorded in the draft and displayed in the preview.
- Confirmed approval/publication after validation. Unfilled positions are disclosed and may remain. Publication updates shared event coverage, volunteer assignment counts, and coordinator activity. No messages are sent.
- Separate draft and published schedule records. Regeneration never silently replaces current assignments. Relevant source-data changes mark schedules **Needs review / regeneration** and prevent stale drafts from being edited or published.
- Scheduling status/attention on the existing dashboard, warnings and scheduling links on event details, and availability/group/assignment integration on volunteer profiles.

All existing labels, native controls, focus styles, keyboard navigation, confirmation dialogs, grayscale panels, and responsive scroll areas are reused.

## Short scheduling walkthrough

For an existing workspace, the update preserves its current data. To try the expanded fictional sample without disturbing existing work, use a separate browser profile. Alternatively, **Reset Demo Data** explicitly removes active local changes after confirmation.

1. Open **Ann Arbor Community Collective**. A fresh sample has **16 people across 14 accounts and eight upcoming events**, including one Draft event.
2. Open **Volunteers**, select **Sam Rivera**, then **Edit availability**. Add a weekly interval or date exception and save. Sam starts with unknown availability; it must be confirmed before automatic placement.
3. Open **Scheduling groups** from the directory. Inspect John and Emma's required-together group, or create a group for two ungrouped people. Omar and Lena share another account but are deliberately not grouped.
4. Open **Scheduling**. Seven Open sample events are eligible; the Winter Coat Drive is Draft and excluded. The configuration identifies the overlapping Food Distribution/Garden events and the manually exclusive Food Distribution/Evening Clinic pair.
5. Click **Generate Schedule**. The fresh sample normally fills **32 of 34 eligible positions**, leaving the clinic's two clinical-credential positions unfilled. Expand the clinic and select **Review candidates & assign** to see why no one qualifies. The exact result changes when you edit requirements or availability.
6. Expand an event to **Replace** or **Remove** a person, or assign someone to an unfilled position. **By volunteer** shows workload. Removing Emma from Food Distribution demonstrates the required-together override dialog; cancelling it leaves the draft unchanged. Confirming it records a visible override.
7. Choose **Approve and Publish Schedule**. Review unfilled counts and overrides, then confirm publication. Open an event or volunteer profile to see the current assignments. Refresh to verify persistence.
8. Generate another draft: published assignments stay in place. Edit a qualification, event, availability interval, or group; Scheduling will require a fresh preview before further approval.

## How the simulation works

The generator is a small deterministic greedy demonstration, not an optimization engine. It processes High, Medium, then Low priority events, with date/time/ID tie-breaking. It prefers retaining valid existing placements, then units with fewer current commitments. Groups are units distinct from accounts. Members are considered by the number of compatible roles, and a group's staged placement is committed only when everyone fits. Every individual consumes one position.

This process can leave a position empty even when a different ordering could fill it. It does not search all alternatives, prove optimality, or promise the fairest possible result. Candidate review exposes actual reasons and supports manual correction. Role preferences influence selection but are not proof of eligibility; event interest does not create an assignment.

The preview stores assignments only for the selected eligible events. Current assignments outside that selection are preserved and checked as existing commitments. Publication validates the selected assignments against these commitments, then replaces only the selected events' assignments. Pre-existing issues outside the selected scope are preserved, appear on their event/profile warnings, and can be resolved in a separate review; they are not silently deleted by migration or generation.

Current coverage on other screens reflects `organization.assignments`. Draft coverage is explicitly labeled in Scheduling and does not change approved counts until publication.

## Persistence and migration

The active localStorage key remains **`eecs497-volunteer-desk-v1`**. Its payload now has `version: 2`. Shape-based normalization preserves organizations, events, descriptions, role descriptions, accounts, volunteers, stable IDs, manual exclusions, assignments, activity, and unknown extra fields. A different numeric version alone does not cause a reset.

Missing fields are initialized as follows:

- Volunteers: `availability: { weekly: [], exceptions: [] }`, `qualifications: []`. The old `availabilitySummary` text is retained for compatibility but is not interpreted as confirmed times.
- Event roles: `requiredQualifications: []`; the existing `eligibility` description is retained.
- Organizations: `schedulingGroups: []`, `schedule: null`, `publishedSchedule: null`.

When a version-1 entry is read, the app attempts a one-time raw backup at **`eecs497-volunteer-desk-v1-backup-v1`** before saving the normalized data. Insufficient backup storage does not discard the original records; normal save failures display a warning. Unreadable stored data is left intact and saving is paused while an in-memory sample is shown; only an explicitly confirmed Reset Demo Data replaces that entry. The one-time backup is retained across resets.

**Migration does not expand or reseed existing workspaces**, infer family groups from accounts, guess qualifications, or remove old assignments. Legacy assignments with unknown availability stay visible and are flagged for review. Save structured availability and qualification tags before generating replacements. The expanded sample is used only for fresh initialization or explicit reset.

Schedules have selected event IDs, draft/published status, proposed assignments, acknowledged group overrides, timestamps, and an input signature. Availability, status, qualifications, role preferences, group membership, event details, roles, exclusions, or current assignment changes invalidate that signature. Account contact edits and event-interest changes do not create assignments or invalidate a draft. Only one current draft/publication pair is retained per organization.

## Verification

```sh
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

Playwright starts and stops Vite plus an isolated Flask server automatically. Install backend development dependencies into `.venv` first. Its temporary SQLite database and randomly provisioned test password never use developer credentials. Linux hosts may need browser system libraries; Playwright reports missing dependencies at launch. Browser binaries are development tools and are not included in the built app.

Model tests cover Priority 1 derived counts and isolation plus weekly availability, exceptions, strict overlap endpoints, exclusions, groups, atomic placements, qualification/capacity checks, deterministic ordering, fairness, manual replacement/removal, group overrides, stale drafts, publication, and non-destructive migration.

Browser tests preserve the Priority 1 workflows and exercise availability/exceptions, group creation/removal, generation, candidate warnings, manual changes, confirmed separation, publication, consistent event/profile data, refresh persistence, migration/backup, stale-data blocking, unreadable-storage preservation, and a 390px mobile viewport.

## Source structure

```text
src/
  App.jsx                         Routes and existing coordinator shell
  components/UI.jsx               Shared accessible controls and dialogs
  components/SchedulingWarnings.jsx
  pages/Organizations.jsx
  pages/Dashboard.jsx
  pages/Events.jsx                 Existing list/calendar/forms and warnings
  pages/Volunteers.jsx             Accounts, directory, profiles, qualifications
  pages/Availability.jsx           Weekly intervals and date exceptions
  pages/Groups.jsx                 Required Together group management
  pages/Scheduling.jsx             Configure, review, adjust, publish
  state/model.js                  Existing selectors and base data helpers
  state/availability.js           Availability/qualification validation
  state/scheduling.js             Groups, conflicts, simulation, publication
  state/migration.js              Backward-compatible record normalization
  state/demoScheduling.js         Expanded fresh/reset sample scenarios
  state/Store.jsx                 Shared state, persistence, invalidation
  styles.css                      Existing LoFi styling plus scheduling layouts
 tests/
  model.test.js
  scheduling.test.js
  browser/core.spec.js
  browser/scheduling.spec.js
```

## Remaining limitations and next review

- The React prototype does not yet connect its pages to backend authentication or database persistence. No production scheduling optimization, calendar integration, email, or SMS. Its illustrative credential text `password` is not a backend credential.
- Single-day events in the organization's local time; no overnight intervals, travel times, or timezone conversion.
- Qualification tags are coordinator assertions, not externally verified credentials. No interpretation of natural-language eligibility.
- One current schedule pair per organization; no full schedule history, cross-device sharing, or multi-tab synchronization.
- Entire event/account/profile deletion remains outside the prototype. Event cancellation and profile deactivation retain current records and require scheduling review.
- Spreadsheet import, notifications, reports, additional organization settings, and the volunteer portal remain **Coming Soon**. No Priority 3 workflow has been implemented.

Review the scheduling and exception-handling experience before authorizing further work. Priority 3 should begin only after explicit approval.

## Authenticated workspace

Sign in at `/#/login`; active database memberships appear at `/#/organizations`.
Entering `/#/organizations/<id>` fetches real organization and membership details.
Coordinator organization, contact, volunteer, and event management is available. Backend assignments and scheduling remain deferred.
Session restore uses Flask cookies and `/api/auth/me`, never a local login flag.
Expired/revoked sessions return to login; service outages show a retry state.
Successful logout revokes the server session. Failed logout keeps the authenticated
view and reports an error. Login and logout both use the API client's CSRF token.
Passwords and tokens are never persisted in browser storage.

`src/auth/Auth.jsx` holds session status and exposes the shared API client.
`src/App.jsx` implements login and route guards; `src/pages/OrganizationManagement.jsx`
implements discovery, workspace details, and organization creation/editing forms.
`src/PrototypeApp.jsx` preserves the existing coordinator app under the development
router basename `/demo`. Its StoreProvider mounts only in that branch.

Login throttling defaults to 10 attempts/minute and 100/hour per client IP.
Local development uses memory storage; production startup requires a configured
shared Redis store. See backend documentation for deployment requirements.

## Organization management

Signed-in users can create a database organization at `/#/organizations/new` and
become its coordinator atomically. Coordinators can edit name, description, contact
information, location, and timezone from the workspace's **Edit organization** link.
Volunteers receive a read-only view; the backend enforces all mutations independently
of the UI. Each edit requires the current integer revision. Conflicting edits keep
the draft and offer a safe latest-version reload with the previous draft retained
for comparison. Timezone changes are blocked once any events exist.

Organization forms and discovery use Flask records only. The development-only
`/#/demo` retains all existing localStorage and scheduling functionality, with no
browser-data migration. See [backend API and concurrency details](backend/README.md).

## Database-backed roster

Active coordinators can now open **Volunteers** and **Contact accounts** from an
authenticated organization workspace. Directories use server-side name search and
bounded pagination; volunteers also support active/inactive filtering. Create/edit
forms save real database records, including optional volunteer-to-contact associations.
A contact can represent a household with multiple individuals; it is never a login
identity and sharing it does not grant profile access.

Contact details link to their individual volunteers, and profiles link back to the
contact. Coordinators can reassociate/remove contacts and deactivate/reactivate people
without deleting them. Revisions protect edits from overwrites; conflict reloads retain
the previous draft. Create requests retain an idempotency key so uncertain retries do
not create duplicates. Ordinary volunteer users cannot enter these private roster
screens or retrieve roster JSON, even with a ProfileAccess grant.

Apply the new migration with `python -m flask --app backend/volunteer_scheduler db upgrade`
before starting Flask/Vite. Existing setup, CLI provisioning, and tests remain documented
in [backend/README.md](backend/README.md). No browser-data migration occurs. The development
`/#/demo` retains its independent availability, qualification, and scheduling features.
The authenticated roster now persists availability and qualifications separately;
backend scheduling remains deferred.

## Database-backed events and staffing requirements

Coordinators can now open **Events** in authenticated organization navigation, search
and filter the paginated event history, create events with staffing roles, and edit or
explicitly cancel/reopen them. Details show requirements per role, never fabricated
assignments or coverage. Role IDs remain stable through edits; removal is explicit and
all event/role changes share one revision and transaction. Stale edits preserve drafts.

Dates and times stay in the organization's labelled IANA timezone regardless of the
browser's timezone. Impossible dates, overnight intervals, and ambiguous/nonexistent
DST times are rejected. Cancelled events stay stored and are excluded from upcoming
results. Volunteer-facing browsing/signup and backend scheduling remain deferred.

Apply migration `0005_events.py` with `python -m flask --app backend/volunteer_scheduler db upgrade`
before starting Flask/Vite. API contracts and role-delta examples are in
[backend/README.md](backend/README.md). The development demo remains separate and unchanged.

## Availability and qualifications

Coordinators can now manage a volunteer's weekly availability, explicit unavailable days,
and date-specific exceptions from the profile. Exceptions replace recurring rules; an
empty exception blocks the date, and removing it restores the weekly rule. The full event
must fit within one interval, so adjacent intervals are not combined. Missing availability
is unknown. Organization-local dates/times never shift with the browser timezone.

The organization **Qualifications** catalog defines stable qualifications. Coordinators
assign them to volunteers and select required sets in event-role editors. Qualifications
are coordinator-attested, with no independent verification/expiration workflow yet. General
role descriptions are informational; dedicated eligibility notes require explicit review
and structured requirements. A backend-driven **Eligibility preview** explains availability,
missing qualifications, inactivity, and unresolved notes, without assigning or recommending
volunteers or checking assignment conflicts.

Availability and qualification edits share the volunteer revision; role requirements share
the event revision. Conflict reloads retain drafts for comparison. These private screens
and APIs are coordinator-only; ProfileAccess or matching contact email does not authorize
self-service. The local demo and its scheduling engine remain unchanged.

Apply migration 0006 with `python -m flask --app backend/volunteer_scheduler db upgrade`.
See [backend contracts and semantics](backend/README.md) for request examples, constraints,
timezone-change restrictions, and differences from the prototype. Schedule generation, signup, publication, and a complete volunteer portal remain deferred.
Assignment persistence and group management are described below.

## Persistent scheduling foundation

Authenticated coordinators can open **Groups** to create required-together groups, select
2–100 members, edit membership and descriptions, and confirm removal without deleting people.
Volunteer profiles show their current group. One profile belongs to at most one active group;
contact accounts remain independent. Group conflict reloads preserve unsaved changes for review.

**Scheduling** links the existing availability, qualifications, events, and groups workflows
and shows real saved draft/published state. It shows stale drafts and published schedules needing
review after input changes. It does not generate, manually adjust, acknowledge exceptions,
or publish schedules yet. Those workflows will be delivered together in the next milestone.

Migration **0007_scheduling** adds seven tables for groups/members, drafts/selected events,
proposals, current published assignments, and explicit group-separation decisions. Apply it
without resetting data:

```sh
source .venv/bin/activate
python -m flask --app backend/volunteer_scheduler db upgrade
```

Proposal persistence validates single-interval availability, all qualifications, conservative
eligibility notes, role capacity, one position per person per event, overlaps, and groups.
It preserves current published records, including assignments and applicable decisions outside
an event selection. Group membership edits permanently revoke older separation acknowledgments;
changing membership back does not reactivate them. Incompatible published lifecycle/capacity
changes are blocked, while changed eligibility inputs leave published rows in place and flag
review. See [backend contracts and invariants](backend/README.md#scheduling-foundation) for
transactional rules and integration boundaries.

## Automated scheduling and publication

The authenticated **Scheduling** page now supports a complete database workflow: select
future Open events, generate a deterministic proposal, inspect vacancies and volunteer
summaries, review candidate explanations, add/remove/replace people, explicitly approve
permitted group separations, and publish. Refresh preserves saved drafts and current
published assignments. Generate a new run to revise selected events; publication preserves
unrelated assignments and group approvals. Generation never changes the published schedule.

Apply migration **0008_workflow** with `python -m flask --app backend/volunteer_scheduler db upgrade`.
It adds scoped explicit event exclusions without resetting existing data. Configure pairs
in Scheduling when the same person must not serve both events. Only group separations can
be overridden; availability, qualifications, capacity, overlaps and exclusions remain hard
constraints. Greedy ordering prioritizes events, valid previous placements and current workload,
with stable IDs for ties. It may leave feasible positions unfilled and does not prove optimality.

Approval and publication run in one server transaction with organization locking, revision
checks and stale-input rejection. Published warnings expose changed inputs without silently
removing assignments. Group membership edits revoke old separation approvals permanently.
The complete [API, strategy, lifecycle and walkthrough](backend/README.md#complete-scheduling-workflow-0008)
supersede the earlier foundation's deferred generation/publication boundary. The local demo
and all existing browser records remain separate. Notifications are now available as described below;
this does not add assignment guarantees or an alternative scheduling solver.

## Volunteer portal MVP

Open an organization workspace and choose **Open volunteer dashboard**. Access requires an
active organization membership and an explicit coordinator grant to a volunteer profile.
Users managing several profiles can choose one without seeing the private roster. Dashboard,
Opportunities, My Requests, My Assignments, and My Availability use real database records.

A request expresses interest; **only published assignments are confirmed**. Eligible volunteers
can request future Open event roles, withdraw a pending request after confirmation, and review
request history. Requests never directly create or remove assignments. Confirmed assignments
show event/role, organization-local date/time, location and public instructions. Attendance or
eligibility problems show a warning and coordinator contact details; assignments remain stored.

Coordinators grant/revoke access from volunteer profiles and review requests from event details.
Names, email matches and shared contact accounts never create automatic access. Pending requests
act as a soft scheduling preference after existing placements and workload; every hard constraint
still applies. Availability editing reuses the existing intervals/exceptions editor and makes
saved drafts stale without removing published commitments.

Apply **0009_portal** using `python -m flask --app backend/volunteer_scheduler db upgrade`.
The migration preserves existing grants, drafts and published assignments. See the
[portal setup, API and walkthrough](backend/README.md#volunteer-portal-mvp-0009) for creating
volunteer accounts and linking profiles. Invitations, password recovery, and assignment guarantees
remain outside the portal. Organization communications are available through Notifications below.

## Self-service account registration

The login page links to `/#/register`. Registration uses the existing database's unique,
normalized email identities, scrypt password hashing, CSRF protection, and revocable sessions.
Passwords require 12–128 characters and an exact confirmation; the form includes a password
visibility checkbox and accessible validation errors. New accounts have no organization or
profile access. Creating an organization grants coordinator access to that new organization
only. Joining existing organizations and accessing volunteer profiles still require explicit
grants; matching contact details never grant access.

No new migration is needed: the existing `users` email constraint and `auth_sessions` table
already support registration. For a database behind the current schema, run
`.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade`, then restart the
backend and rebuild the frontend with `npm run build`. Existing data is preserved.
`REGISTRATION_RATE_LIMIT` defaults to `5 per minute;20 per hour` per client IP, using the
existing rate-limit store (shared Redis is already required in production).

Registration coverage lives in `backend/tests/test_registration.py`,
`backend/tests/test_rate_limits.py`, `tests/api.test.js`, and
`tests/browser/registration.spec.js`. Run the standard backend, Node, browser, and build
commands documented above. All backend and browser tests use isolated databases.

## Notifications

Coordinators can open **Notifications** from the existing sidebar. New organizations start
with empty history and real zero counts. **New Notification** supports assignment confirmations,
event reminders, schedule changes, event cancellations, replacement requests, and custom announcements.
Combine individual volunteers, groups, assigned events/positions, eligible unassigned candidates,
or all active volunteers. The preview deduplicates volunteers, personalizes messages, shows each
channel's delivery mode, and identifies blocked recipients. Deselect individuals in the preview,
then preview again before explicitly authorizing delivery. Drafts can be edited or deleted.

Use **Message Templates** to customize built-in starting templates or create, duplicate, edit,
and delete organization templates. **Notification Settings** saves default channels, templates,
and workflow suggestions. Record email opt-outs and explicit SMS consent on volunteer profiles;
having a phone number does not enable SMS. Contact-account details are not inherited for messaging.

Published schedules offer assignment confirmations; republishing changed assignments offers messages
only for affected volunteers. Event pages and published schedules link to manual reminders and
eligible replacement requests. Cancelling an event releases its current published commitments,
preserves published run history, and offers a cancellation message using a saved recipient snapshot.
Publication and cancellation never send messages automatically. Replacement requests never assign anyone.

**Simulation is the default**, requires no provider credentials, and never contacts real addresses
or numbers. Simulations have their own visible status and are excluded from sent counts. History
and recipient attempts persist in the database. Provider acceptance is distinguished from confirmed
delivery. Known failures can be retried without resending successes; uncertain provider results
require reconciliation and are not automatically retried.

Apply migration **0010_notifications** before running the updated backend:

```sh
.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade
npm run build
```

Restart/deploy the backend and serve the rebuilt frontend. No new dependencies are required beyond
the existing requirements and npm lockfile. No database reset or reseed is needed. Delivery runs in
bounded batches; use **Continue pending deliveries** for remaining recipients, or run the optional
operator command `.venv/bin/python -m flask --app backend/volunteer_scheduler notifications deliver-pending --limit 100`
to drain already-authorized work. Timed reminders are deliberately manual because there is no
reliable reminder scheduler in this deployment.

For real messaging, configure backend-only SMTP/Twilio variables and `NOTIFICATION_MODE=live` as
described in the [notification configuration and API guide](backend/README.md#notifications-0010).
Unconfigured channels remain clearly labeled simulations. Render's free tier blocks standard SMTP
ports; see the [deployment notes](docs/render-deployment.md#notifications-and-provider-configuration).
Live providers and hosted PostgreSQL/Redis were not used in automated tests.

## Reports and Statistics

Coordinators can open **Reports** from the existing sidebar. Choose **Overview**, **Events**,
**Volunteers**, **Fairness**, or **Notifications**. Use Last 7/30/90 days, All time, or an inclusive
custom date range. Additional controls select events, status, positions, volunteer groups, individual
volunteers, names, and notification type/channel/current delivery status. Click **Apply report
filters**; **Reset all filters** clears the selection. Tables support sorting and pagination, and
event/volunteer links open detailed reports or the existing management pages.

Coverage is filled **current published** staffing slots divided by required slots, including positions
requiring multiple volunteers. Cancelled events and draft proposals never fill normal coverage.
Zero required slots gives **N/A**. Event-level coverage uses all published volunteers; volunteer/group
filters select participation and communication recipients without hiding other filled staffing slots.
The event table separately shows selected volunteers' contributions. Snapshot cards show current
volunteer status and upcoming events; the date range selects event/assignment activity by event date.

Participation counts are **assignments, not attendance**. Scheduled hours use current event durations
and are not actual hours served. Fairness charts describe assignment distribution, current group
participation, and current availability/qualification matches. Equal counts do not prove fairness.
Role-request match rates use only requests saved in the assignment's source publication snapshot,
with an explicit evaluable denominator. Priority credits, attendance, historical eligibility, and
complete manual-placement/replacement attribution are not tracked and are not fabricated as zero.

Notification reporting separates records created, recipients authorized, channel deliveries, and
processing attempts. Retries increase attempts without duplicating notification/volunteer recipients.
Provider acceptance, confirmed delivery, simulation, failure, blocking, cancellation, and uncertainty
retain their existing meanings. Simulations never count as live acceptance or confirmed delivery.
Reports read recorded statuses without polling providers, sending messages, or changing operational data.

Use **Download CSV** for the entire filtered table, including rows beyond the visible page. Exports
include scope/definitions, use UTF-8 for Excel, and protect text against spreadsheet formula injection.
Use **Print / Save PDF** to load the complete filtered report and open the browser print dialog with
organization name, report title, applied filters, generation time, tables, and accessible charts.

No new models, migration, or dependencies are required. Reporting uses the existing schema through
**0010_notifications**. Rebuild with `npm ci && npm run build`, then deploy/restart the updated backend
and serve the rebuilt frontend. If an installation is behind the existing schema, first run
`.venv/bin/python -m flask --app backend/volunteer_scheduler db upgrade`; no reset/reseed is needed.
Simulation-only notification installations work without external credentials.

See the [reporting API, metric definitions, limitations, and verification guide](backend/README.md#reports-and-statistics)
for precise filter/time scopes, safety limits, and test commands.

## Full-stack Render deployment

[Render deployment guide](docs/render-deployment.md) covers the root `render.yaml`, exact
dashboard setup, environment checklist, PostgreSQL migrations, initial coordinator provisioning
without a paid shell, and post-deployment smoke checks. The frontend uses a same-origin `/api`
rewrite; set its literal destination to the API's actual public hostname before sign-in.

All four resources have free options in this Blueprint. Free PostgreSQL expires after 30 days;
durable hosting requires an explicit paid database upgrade. No deployment, commit or push
happens automatically. Local Vite/Flask workflows and the development-only demo are preserved.

To create the first hosted coordinator, use the [local provisioning runbook](docs/first-render-coordinator.md).
It requires explicit production-target confirmation and read-only migration verification,
then uses the existing trusted CLI with hidden password input. No public provisioning route
or paid Render shell is required.
