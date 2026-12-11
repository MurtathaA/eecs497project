# Final corrections and submission report — December 11, 2026

This pass preserves the React/Flask architecture, Stage 2 design and existing Render deployment. December 13 database expiry is accepted for the December 11 submission. No commit, push, cloud deployment, production database mutation, paid service or infrastructure migration was performed. Long-term hosting and Docker verification are intentionally out of scope.

## A. Issue resolution matrix

“Verified” below means the stated local source/test/browser evidence, not live Render or complete accessibility certification. Final execution totals are recorded in section C.

| Issue | Reproduction/root cause | Correction and important files | Evidence | Status |
| --- | --- | --- | --- | --- |
| Organization deletion | No authenticated DELETE route or ownership distinction existed | `models/organization.py`, `0012_ownership.py`, `services/organizations.py`, `api/organizations.py`, `OrganizationManagement.jsx`: owner-only, exact-name/password/revision/confirmation, scoped transactional deletion, redirect and feedback | `test_corrections.py`: populated graph, authorization, other organizations/global users, rollback; browser `corrections.spec.js` | Resolved and verified locally |
| Fairness-driven oscillation | Current balances included the same event's earned/spent outcome | `fairness.optimization_balances`, `optimizer.py`, `workflow.py`: per-event replay before first publication, exclude own and later outcomes, persist exact maps | Repeated unchanged publications, future credit selection, restored same-event spending, mixed-event generation, changed eligibility and duplicate prevention tests | Resolved and verified locally |
| Disabled-fairness reconciliation | Changed-event set voided every volunteer's outcome | `fairness.apply_publication`: compare each existing volunteer/event's assigned state and eligibility; leave unrelated missed-request awards intact | Unrelated replacement, re-enable, relevant correction, cancellation/withdrawal and dependent spending regressions | Resolved and verified locally |
| Volunteer credit explanation/placement | Technical paragraph was outside portal tab conditions | `VolunteerPortal.jsx`: dashboard-only prominent balance and Earn/Use/Get priority; concise disabled state | Browser verifies absence on My Profile; existing availability/opportunity flows retained | Resolved and verified locally |
| Credit history pagination | Own-profile endpoint ignored offset and UI lacked navigation | `api/features.py`, `fairness.credit_data`, portal: bounded 100-row pages, names/dates/change/reason, count, Previous/More; event names bulk loaded | 105-row backend and browser fixtures, nonoverlap/authorization/invalid-offset checks | Resolved and verified locally |
| Recovery onboarding | Setup was discoverable only through account settings | `RecoveryReminder.jsx`, shell, Account Security: post-registration reminder, setup/deferral, invite return path, refresh after issuance, copy/download; no browser persistence | Owner registration/setup/deletion workflow; invited-contact setup in integrated browser workflow; deferred setup at 375px | Resolved and verified locally |
| Registration enumeration | Public message and error code explicitly named existing email | Generic `registration_unavailable` and guidance; existing throttling/automatic sign-in retained | Complete registration backend tests and duplicate-account browser assertions | Partially resolved: automatic success and failure remain distinguishable |
| Organization Without a Name | Existing required-name validation rejects blank/whitespace names on creation/edit | Existing organization validators and form errors retained | Organization/backend/browser suites | Already resolved and verified |
| Time Travel | Single-day end must exceed start; editing uses same validators | Existing `services/events.py`, model checks retained | Event create/edit validation regressions | Already resolved and verified |
| February 31st | Date and interval parsers reject impossible/malformed values | Existing event/readiness validation retained | Event/readiness suites | Already resolved and verified |
| Ghost Assignments | Scoped foreign keys and authoritative validator reject nonexistent/foreign profiles | Existing scheduling constraints retained; deletion removes scoped children atomically | Scheduling/models/authorization and deletion tests | Already resolved and verified |
| Forgotten Group Overrides | Exact membership/event/present subset approval is persisted and revalidated | Existing override policy retained; fairness eligibility continues to honor exact approvals | Workflow/group decision and final-feature override regressions | Already resolved and verified |
| Suboptimal Scheduling | Greedy counterexamples are already covered by local branch-and-bound | Objective order preserved; only fairness score inputs changed | Exhaustive small-instance comparisons, role/group greedy counterexamples, corrections tests | Already resolved and verified |
| Cancelled Event Assignments | Existing cancellation removes current published placements and corrects outcomes | Existing event, portal/report/in-app context integration retained | Events/workflow/report/final-feature tests | Already resolved and verified |
| Deactivated Volunteer Assignments | Existing API blocks deactivation while published assignments remain; raw invalid inputs are flagged and cannot publish | Conservative blocking policy retained; it also blocks when only historical published rows remain | Published lifecycle, inactive eligibility and review-warning tests | Already resolved and verified; conservative historical restriction remains |
| Flask Initialization Failure | Development/production validation, schema readiness and fail-closed Redis already exist | Startup architecture retained; new additive migration checked | Foundation/deployment tests, SQLite checks, PostgreSQL SQL compilation | Already resolved and verified locally; live hosting unverified |
| Incorrect Test Output Directory | Reproduced: production run removed another suite's trace directory | Separate `test-results/browser` and `test-results/production` in Playwright configs; same-suite runs must still be sequential | Earlier ENOENT artifact failure and reruns after separation | Resolved and verified locally |
| Mobile Trash | Actual 375/768/1440 screenshots inspected; navigation wraps, panels/readable controls stay within width | Existing responsive styling retained, new credit/deletion styles reuse it | New viewport tests plus existing responsive and keyboard regressions | Resolved and verified for tested views |
| Prehistoric UI | Stage 2 shell/panels were present and preserved | No redesign or replacement | UI restoration/browser suites and visual screenshot inspection | Already resolved and verified |
| Application-wide accessibility | Source, keyboard/focus, labels, status/error, responsive layouts and chart alternatives reviewed | Reused native labeled controls, explicit permanent-action confirmation, non-color statuses, short credit language | Browser suites and manual screenshots; no external screen-reader certification | Partially resolved: full WCAG compliance not established |
| Security/data integrity | Risk-based review of scoped permissions, credentials, tokens, imports, transactions, exports and destructive operation | Reauthentication and owner restriction, generic registration guidance, no unsafe recovery bypass; established protections retained | Auth/registration/models/import/portal/transaction regression suites | Resolved and verified within tested scope; not a penetration-test claim |
| Permanent hosting/Docker | Current user scope accepts existing Render evaluation period | No migration away from Render | Current deployment instructions | Intentionally out of scope |
| Live Render smoke/deployment | No credentials or explicit deployment authorization supplied | Manual steps and checklist in `render-deployment.md` | Repository inspection and isolated production configuration tests only | Implemented but not fully verified live |

## B. Implementation summary

### Ownership and deletion

`0012_ownership` adds nullable `organizations.owner_user_id` referencing the global users table. New organizations assign the creating coordinator. Existing organizations are assigned only when exactly one active coordinator membership exists; zero/multiple active coordinators leave ownership unset. There is no self-claim or ordinary organization-edit owner field. Ambiguous legacy ownership requires a trusted operator to verify an active coordinator before setting the field through authenticated administration.

Deletion requires an active coordinator who is that owner, the exact current name, current password, explicit confirmation and current revision. The route is rate limited. The service locks the organization, deletes all tables with scoped organization IDs in reverse foreign-key order and deletes the parent in one transaction. This covers memberships, contacts/profiles/access decisions, readiness/qualifications, events/roles/requests, groups/exclusions, draft/published schedules/overrides, fairness, invitations/imports and notifications. Global users, password hashes, sessions, recovery codes and other organizations remain. FK/write conflicts roll back; backups are not promised erased. Populated downgrade refuses data loss. No working production database was used in tests.

### Exact optimization credit policy

The ledger policy itself remains first-publication-order earn/spend reconciliation. Optimization now has a separate read-only event-aware view: for an already published event, replay other outcomes whose events were first published before its earliest publication timestamp, in stable outcome-created/event/ID order. Earned adds one; assigned spends at most one available. Exclude the event itself and events first published at/after its cutoff, including events in the same publication batch. Legacy outcomes without a saved publication timestamp fall back to outcome creation time. For a new event, use all already recorded other outcomes. Mixed selections use one map per event, with no hypothetical credits from the proposal. This removes both same-event awards and same-event spending, including dependent-spending effects, without circular draft simulation.

`optimizer_metadata.event_credit_balances` records the exact per-event inputs; `credit_balances` remains a display snapshot. Hard constraints, priority/coverage, requests/preferences, credits, workload and retention remain lexicographic. Relevant eligibility/input changes and coordinator edits remain effective. Historical void/correction decisions change future replay legitimately.

When fairness is off, no new outcomes are created. Existing outcomes are evaluated individually: void only when their own requested eligibility no longer holds or their own assigned/unassigned state changed. Replacing another assignee leaves an unaffected missed-request credit intact. Role changes that preserve an eligible event assignment retain that event outcome. Cancellation/withdrawal and dependent historical spending still reconcile atomically without negative balances or duplicate unchanged transactions.

### UI, onboarding and accessibility

The dashboard credit panel uses short Earn/Use/Get priority sections, clear enabled/disabled state, a prominent balance and expandable paginated history. Profile/availability/opportunities tabs do not fetch or render that panel. History identifies event/date, signed change, balance after and a reason; gain/use/correction are expressed in text.

Authenticated post-registration surfaces show a recovery reminder until unused codes exist. Setup confirms the current password and supports local copy/download; deferral is in memory only. The existing invitation/workspace path is preserved in the return link. Issuance refreshes the reminder without persisting secrets. Existing cryptographic generation, digest-only storage, single use, regeneration, rate limits, CSRF and global session invalidation remain.

Usability review followed Nielsen's principles: asynchronous status/resource feedback; ordinary event/credit language; setup deferral/cancel controls; consistent Stage 2 panels; deliberate deletion error prevention; visible actions rather than recall; clipboard/download options; dashboard-only minimal explanation; actionable form errors; updated help. POUR review covered readable labels/text alternatives, keyboard/native controls/focus, understandable errors/status and semantic forms. Existing charts retain non-color values and table alternatives. Actual screenshots at 375/768/1440 were inspected. Full screen-reader/contrast-matrix/WCAG certification was not performed.

No runtime dependencies or new environment variables were introduced. No email/SMS/paid APIs were added. The user-provided untracked archive was left untouched.

## C. Test results

Baseline for this pass: Node runner **4 passing test-file entries** and production build succeeded before implementation. The prior-phase report's backend baseline is historical, not a newly executed pre-edit baseline for this pass.

Early runs caught stale migration-head/export expectations, SQLite FK-reflection differences, a downgrade guard wording regression, an asynchronous profile-picker assertion and overlapping artifact directories. Tests were corrected only for legitimate changed contracts (schema head, generic public error) or strengthened to await the same expected data. No assertions were removed or timeouts enlarged to conceal failures.

| Executed check | Actual result | Scope |
| --- | --- | --- |
| `.venv/bin/python -m pytest backend/tests -q --tb=short` | **687 passed**, 879.26 seconds (14 minutes 39 seconds) | Complete fresh run against the final implementation, including all 13 correction cases; no failures or skipped tests |
| `npm test` | **4 passed**, no failures | Node test-file entries, baseline and final run |
| `npm run build` | **Passed** | Final Vite production build; also rebuilt for production smoke |
| `npm run test:e2e -- --workers=1` | **71 passed**, 5.4 minutes | Clean complete browser run; includes seven new correction scenarios, existing integrated coordinator/volunteer workflows, recovery, responsive/keyboard checks |
| Final affected-browser rerun (`final-features.spec.js`, `corrections.spec.js`) | **11 passed**, 42.7 seconds | After the simultaneous-publication cutoff correction; first attempt timed out starting the isolated backend during heavy local migration I/O, retry passed without assertion or timeout changes |
| `npm run test:e2e:production` | **1 passed**, 50.4 seconds | Built application, same-origin assets/API, isolated local server |
| Complete backend run, before the final publication-batch boundary correction | **683 passed, 1 failed**, 27 minutes | Failure was the populated-downgrade exception wording; corrected without changing the assertion and confirmed by the targeted migration rerun below |
| `pytest backend/tests/test_corrections.py backend/tests/test_final_features.py -q` | **94 passed**, 130.47 seconds | Final fairness correction, including simultaneous first publication/regeneration, and all 81 existing final-feature cases |
| Earlier preservation-focused correction rerun | **12 passed**, 33.75 seconds | Global password/session/recovery preservation; ownership migration, atomic deletion/rollback, event-aware fairness, mixed scopes, disabled unrelated changes and 105-row history; the later 94-case run includes these plus the new publication-batch regression |
| `pytest backend/tests/test_registration.py -q` | **56 passed**, 64.76 seconds | Entire registration module after generic public error-code change |
| `pytest backend/tests/test_final_features.py -q` | **81 passed** | Existing fairness, recovery, invitations/imports and report integration regressions after initial corrections |
| Targeted populated downgrade and notification migration regressions | **2 passed**, 36.53 seconds | `test_models::test_populated_schema_cannot_be_downgraded` and `test_notifications::test_populated_0009_migration_preserves_links_and_defaults`, after guard/schema corrections |
| SQLite `flask db upgrade` / `flask db check` | **Passed**, no new upgrade operations | Isolated file database at `0012_ownership`; populated legacy/ambiguous-owner preservation also exercised in correction tests |
| PostgreSQL `flask db upgrade --sql` | **Passed** | Offline SQL generation through `0012_ownership`, including owner FK/backfill; no live PostgreSQL execution |
| `pytest --collect-only -q` | **687 collected** | Current complete backend collection; collection is not a passing test result |
| `git diff --check` | **Passed** | Whitespace/error check |

Counts from focused reruns overlap with complete-suite coverage and must not be added together. Saved browser screenshots cover credit history and coordinator pages at 375, 768 and 1440 pixels. They were visually inspected in addition to automated width assertions. The initial overlapping browser runs were discarded as verification evidence; the clean 71-test run above completed successfully with separate standard/production artifact directories.

A source pattern scan across application, backend, tests and documentation found no matching private-key blocks or standard OpenAI/AWS access-key patterns. This narrow check is additional evidence, not a guarantee that every possible secret format is absent.

All test databases are isolated. No production database reset, downgrade or mutation occurred. PostgreSQL SQL generation is distinguished from executing transactions on a live PostgreSQL service. Browser-based production checks use the built frontend with isolated local Flask data, not Render infrastructure.

## D. Deployment readiness

Remain on existing Render. Review/back up, then deploy only after explicit authorization. Existing `render-start.sh` applies migrations once before Gunicorn. Require migration head **0012_ownership**, then deploy the matching frontend build and keep existing same-origin API rewrites. No new environment variables/dependencies are needed. Preserve PostgreSQL/Redis URIs, secret, trusted hosts/public origin, secure cookies, HTTPS, CSRF and fail-closed quotas.

Use the exact manual procedure and production smoke checklist at the top of [render-deployment.md](render-deployment.md). It covers health/readiness/database/Redis/migrations, registration/recovery, create/delete disposable organization, import/invite, availability/requests/optimization/publication, unchanged regeneration, disable/re-enable/corrections, reports and mobile usability. Verify ambiguous legacy ownership through an authorized operator before assigning an owner. No ordinary member or coordinator can claim it via the application.

## E. Remaining limitations

- Successful automatic registration and failed attempts can still be distinguished. Generic wording/code reduces explicit disclosure but does not provide complete enumeration resistance.
- Ambiguous legacy organizations intentionally lack destructive ownership until reviewed by an operator.
- Deletion does not guarantee erasure of historical backups. PostgreSQL live concurrency and Render deployment remain unverified without access/authorization.
- Recovery remains impossible without both password and saved codes; no insecure coordinator takeover is provided.
- The existing conservative deactivation rule also blocks profiles with historical published assignments; no historical data is silently removed.
- Existing bounded optimizer/search/import/report limits remain. Credits do not guarantee assignment, and pre-feature history is not fabricated.
- Complete WCAG compliance, screen-reader interoperability and a formal penetration test are not claimed.
- Long-term hosting and Docker validation are excluded from this submission scope. The current Render expiry is explicitly accepted by the user.

## F. Final assessment

The application is ready for final project submission and local demonstration within the documented scope: the complete final backend run passed all 687 tests, the complete browser run passed 71 scenarios, the 11 affected browser scenarios passed again after the final fairness correction, and frontend tests/build, production smoke and isolated migration checks passed. Using the corrected application on Render still requires the reviewed migration/redeployment and live smoke checks by an authorized operator. This report does not substitute local tests for live deployment verification.
