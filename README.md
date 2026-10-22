# EECS 497 · Volunteer Desk

A working, low-fidelity volunteer coordinator prototype built with React, Vite, JavaScript, and plain CSS. **This iteration implements Priority 1 only.** All data and interactions run in the browser; there is no backend or real authentication.

## Run locally

Install **Node.js 22.12 or later** (including npm), then run these commands in this directory:

```sh
npm install
npm run dev
```

Open the local URL printed by Vite, normally **http://localhost:5173**. Start with the populated **Ann Arbor Community Collective**, or create a new organization. Vite may select a different port if 5173 is already in use.

Build and serve the production version:

```sh
npm run build
npm run preview
```

The production build is written to `dist/`. Hash-based routing keeps navigation and refreshes working without server-side route configuration.

## Completed in Priority 1

- Organization selection, creation, and switching. New organizations have empty, separate event lists, accounts, and volunteer directories.
- Persistent coordinator navigation, current organization header, responsive layouts, and labeled future workflows.
- Dashboard statistics derived from shared data: individual volunteer profiles, accounts, upcoming events, and unfilled positions. Includes upcoming events, coverage guidance, quick actions, and recent coordinator activity.
- Event list with search, priority/status filters, and a monthly calendar with previous/next/today navigation. Both views open the same event details.
- Event creation and editing: name, description, date, times, location, priority, planning status, role counts, optional role eligibility, and manually designated event exclusions.
- Add/remove roles, count validation, positive whole-number requirements, and end-time validation. Roles with read-only sample assignments cannot be removed or reduced below their existing coverage.
- Event details with role coverage, assigned/interested sample volunteers, and saved manual exclusions. Exclusion relationships are stored symmetrically; their scheduling enforcement is deferred.
- Volunteer Directory with profile/account views, search, and profile status filtering. Profiles display contact details, account, preferred roles, sample availability, assignment count, and status.
- Account creation with one or multiple individual volunteer profiles, account contact editing, individual profile creation/editing, and reassociation of a profile with another existing account.
- Browser localStorage persistence, useful empty states, form feedback, reset confirmation, and confirmations for event cancellation/profile deactivation.
- Explicit field labels, keyboard controls, visible focus, route heading focus, a skip link, accessible native confirmation dialogs, and horizontally scrollable tables/calendars on small screens.

## Walkthrough for review

1. Open the sample organization. Compare the dashboard counts with Events and the Volunteer Directory. The sample has seven individual profiles across six accounts; John and Emma share an account.
2. Create an event, add multiple required roles, and save it. Confirm it appears on the dashboard, in the event list, and in its calendar month. Edit its role counts and verify the totals change.
3. Create an account with two people. Open both profiles from the account detail page and edit one person’s name, contact details, or preferred roles.
4. Create another account, then edit an existing profile’s **Associated account**. Verify that both account pages and the directory show the new relationship.
5. Create a new organization. Verify its dashboard, events, and directory start empty, then switch back to the unchanged sample organization.
6. Refresh to check persistence. Use **Reset Demo Data** to restore the sample, after confirming the dialog. Reset affects every organization stored by this prototype in the current browser.

## Verification

```sh
npm test
npm run build
```

Model tests cover derived counts, organization isolation, symmetric exclusion storage, event validation, and cancelled/past-event behavior. Browser tests cover the main coordinator workflows, persistence, reset, profile/account relationships, future navigation, and a 390px mobile viewport.

To run browser tests, install Chromium for Playwright once:

```sh
npx playwright install chromium
npm run test:e2e
```

Playwright starts Vite automatically. Linux hosts may also need browser system libraries, which Playwright identifies when launching. Browser binaries and dependencies are development tools, not part of the built application.

## Structure and data model

```text
src/
  App.jsx                Routes and coordinator layout
  components/UI.jsx      Reusable fields, headings, feedback, and dialogs
  pages/Organizations.jsx
  pages/Dashboard.jsx
  pages/Events.jsx        List, calendar, details, creation, and editing
  pages/Volunteers.jsx    Directory, accounts, and individual profiles
  state/model.js         Data helpers, selectors, validation, sample data
  state/Store.jsx        Shared React context and localStorage persistence
  styles.css             Responsive low-fidelity styling
tests/
  model.test.js
  browser/core.spec.js
```

Each organization owns its `events`, `accounts`, `volunteers`, `assignments`, and coordinator `activity`. Relationships use stable IDs. An account represents a responsible contact; a volunteer profile represents one actual person. Account membership never implies a scheduling group. Dashboard counts and coverage are calculated from the same records used by the detail, list, and calendar views.

Sample assignments and event interests are distinct, read-only records. New events have no assignments or interest. Seed event dates are relative to the day the demo is initialized or reset, so the sample remains useful for future walkthroughs. **Upcoming** means today or later, includes draft events, and excludes cancelled events. Total registered profiles includes inactive profiles.

To add future workflows, extend the organization model and shared update functions, then replace the relevant Coming Soon routes. Storage is versioned under `eecs497-volunteer-desk-v1`; future model changes should migrate this data or explicitly reset it.

## Limitations and scope decisions

- Scheduling optimization, conflict detection/visualization, scheduling groups, availability editing, manual assignment changes, and schedule publication are not implemented.
- Spreadsheet imports, notifications, reports, organization settings, and the Volunteer Portal Preview lead to explanatory **Coming Soon** screens.
- Manual exclusions and role eligibility are captured as event requirements only. They do not enforce assignments. Both mutually exclusive events can still take place.
- `Draft`, `Open`, and `Cancelled` are event planning statuses. Opening an event does not publish a schedule. Cancelled events retain their read-only sample records.
- One-day events only: the end time must be later than the start time on the selected date. Times are treated as local to the organization, with no timezone conversion or calendar integration.
- No actual account access, invitations, credentials, email, SMS, uploads, or external services. `password` appears only as illustrative text on coordinator-created account details and is never stored or checked as a credential.
- Changes are local to one browser and origin. There is no cross-device sharing or multi-tab synchronization. Storage failure shows a warning and leaves the app usable in memory. Use fictional contact information for demonstrations.
- Removal of entire events, accounts, or volunteers is outside this iteration. Event cancellation and profile status changes support basic lifecycle review.

## Recommended next step

Review the core coordinator workflows first. After explicit approval, proceed with Priority 2: availability and scheduling groups, conflict visualization, then simulated schedule generation and review. Keep scheduling constraints separate from account ownership and event interest.
