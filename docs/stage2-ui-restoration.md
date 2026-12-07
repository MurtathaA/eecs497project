# Stage 2 UI restoration

The authenticated application uses the original Stage 2 layout with the current
Flask-backed workflows. The proposal was extracted under `/tmp` and compared file
by file with the current source before integration. The existing prototype shell,
dashboard, directory, calendar, and shared CSS supplied the visual reference.

## Restored experience

- Persistent grayscale sidebar with active-page navigation, organization settings,
  contacts, qualifications, scheduling groups, and the working volunteer portal.
- Organization selection cards, current organization header, organization switcher,
  account controls, and server persistence labels.
- Live dashboard statistics, scheduling attention, upcoming event previews, and
  quick actions. Counts come from organization-scoped API responses; draft counts
  and published assignments remain distinct from staffing requirements.
- Event list and monthly calendar with the existing search, status, priority,
  period, and date-range filters. Calendar queries intersect the displayed month
  with the selected date range on the server. Months with more than 100 matches
  have page controls so every event remains reachable. The initial month and
  current-day highlight use the organization's timezone.
- Volunteer/contact tables with search, status filtering, pagination, profile
  links, and responsive contact columns.
- Shared form, panel, typography, button, and scheduling review styling. Mobile
  navigation wraps and wide calendars scroll inside their panels.
- Keyboard skip links that preserve hash routes, active-link announcements,
  accessible scroll regions, and heading focus after asynchronous route loading.

## Integration decisions

The proposal's shell and dashboard were adapted to share the loaded organization
and membership through route context. Changing organizations remounts workspace
content; prior drafts, search fields, and selections cannot carry into a different
organization. Successful organization edits refresh the shared header as well as
the overview. Failed sign-out preserves the session view and reports the error.
Loading and denied organization states include a return to organization selection.

Coordinator management routes retain their role guard, and volunteers receive an
organization overview and portal navigation without coordinator controls. Direct
navigation to management URLs cannot mount the management components or issue
private roster/scheduling requests. Existing Flask authorization remains the
authority for every API operation, including explicit volunteer profile grants.

Event and roster editors retain revision conflicts, previous-draft recovery,
idempotency keys, role removal/cancellation confirmations, and all API fields.
Availability, qualification requirements, eligibility review, required-together
groups, generation, conflict explanations, manual assignments/replacements/removals,
group-separation acknowledgments, exclusions, and publication remain operational.
The volunteer request, availability, confirmed assignment, and profile-access
workflows also remain available inside the restored shell.

No backend source, model, migration, dependency, authentication, API contract, or
production storage mechanism was changed. The authenticated pages do not mount
`StoreProvider` or read/write demo storage. `src/main.jsx`, `src/PrototypeApp.jsx`,
and the demo's state modules are unchanged. Production builds exclude demo routes
and fictional-data code. The authenticated Notifications section provides communication management,
and Reports provides persisted statistics, CSV exports, and browser printing. See
[Notifications](../README.md#notifications) and [Reports](../README.md#reports-and-statistics).

## Changed files

| File | Purpose |
| --- | --- |
| `src/App.jsx` | Nest existing authenticated routes in the restored shell; guard planned coordinator pages. |
| `src/components/CoordinatorShell.jsx` | Sidebar, shared organization context, header, entry frame, and sign-out. |
| `src/components/UI.jsx` | Hash-safe skip link and asynchronous heading focus. |
| `src/pages/CoordinatorDashboard.jsx` | API-backed cards, upcoming events, quick actions, stale-draft and published-schedule attention, and retry. |
| `src/pages/OrganizationManagement.jsx` | Organization selection/overview, dashboard integration, and header refresh after edits. |
| `src/pages/EventManagement.jsx` | Real event list/calendar, filters, timezone handling, pagination, and accessible links. |
| `src/pages/RosterManagement.jsx` | Shared coordinator guard/context and volunteer/contact tables. |
| `src/pages/SchedulingWorkflow.jsx` | Consistent scheduling panels, event selection, and publication controls. |
| `src/styles.css` | Production workspace, directory, scheduling, and responsive refinements; existing prototype styles retained. |
| `tests/browser/ui-restoration.spec.js` | Restoration, role guards, calendar paging/filtering/timezone, organization switching, retries, keyboard and mobile regressions. |
| `tests/browser/roster.spec.js` | Add the organization response required by the shared shell to the existing API mock. |
| `tests/support/auth_server.py` | Isolated UI organizations, volunteers, and 103 events for calendar pagination checks. |
| `README.md` and this document | Restoration overview, integration notes, and verification. |

## Verification

Use the existing repository environment and commands:

```sh
npm test
npm run build
npm run test:e2e -- --workers=2
.venv/bin/python -m pytest backend/tests
git diff --check
```

Playwright launches isolated Flask/Vite servers with temporary SQLite data and a
random test password. The suite includes the existing complete authentication,
organization, roster, event, readiness, group, scheduling adjustment/publication,
and volunteer portal flows, plus the preserved development demo tests.

Verified on November 18, 2026:

| Check | Result |
| --- | --- |
| `npm test` | All 4 frontend test files passed. |
| `npm run build` | Production build passed. |
| `npm run test:e2e -- --workers=2` | All 44 Chromium browser tests passed. |
| `.venv/bin/python -m pytest backend/tests` | All 413 tests passed. |
| `git diff --check` | Passed. |
| Production bundle inspection | Demo sample names, storage key, reset controls, and simulated scheduling text absent. |

The sandbox initially blocked the local Flask socket; the successful browser run
used permission to launch the local servers and Chromium. An initial browser run
also caught a changed event-link name and an incomplete roster API mock; both were
corrected before the full successful run. Desktop dashboard and 390px mobile
calendar screenshots were inspected and retained under `/tmp`, outside the source.
The supplied ZIP and its download metadata were moved outside the repository.

The calendar shows staffing requirements; confirmed assignment coverage remains
available in Scheduling. Calendar pages contain at most 100 matching events.
Validation uses local Chromium and SQLite; hosted PostgreSQL/Redis and other
browser engines are outside this UI restoration's verification scope.
