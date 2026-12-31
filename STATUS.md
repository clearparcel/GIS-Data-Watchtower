# Project status

## v0.7.3 maintenance release, December 30, 2026

The [v0.7.3 release](docs/release-v0.7.3.md) makes County Editor status checks read-only, requires explicit retries, reports private dashboard directory sync failures and prevents single-county writes from recreating either shared object. New environments need both objects initialized before use. All four services and three scheduled job definitions now use the same tested application image. The schedules are unchanged.

[PR #322](https://github.com/clearparcel/GIS-Data-Watchtower/pull/322) also protects monitoring removals during competing saves and delayed enrollment, checks both statuses against one saved revision, preserves outstanding publication retries and distinguishes incomplete saves from synchronization failures.
Manual retries warn when the displayed county revision has changed and preserve unsaved edits for comparison.

## v0.7.2 coordinated UI, private parity, and CI deployment, December 30, 2026

[PR #319](https://github.com/clearparcel/GIS-Data-Watchtower/pull/319) merged as `b9f45d9db450f6d3fe755e1f8bc9ec4e33208406`. All seven [merged-main CI jobs](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/52768340932) passed (including expanded `python, javascript-typescript` CodeQL and both Trivy scans), a weekly Monday scheduled CI trigger is active, and `CodeQL` is now required on `main`. Production dashboards, county editor, attachment scanner, regular cloud worker, public publisher and weekly digest run the validated v0.7.2 application image (registry scan `FINISHED_SUCCESS`, zero fixable vulnerabilities), with the unchanged ClamAV 1.5.5 scanner container and v0.7.1 rollback revisions preserved. The private dashboard now syncs the published county directory read-only (`WATCHTOWER_COUNTY_PUBLIC_BUCKET`) with live parity verified on `/county?slug=aitkin`, and the county editor links back to the private dashboard (`WATCHTOWER_PRIVATE_DASHBOARD_URL`) with natural scrolling, steady-state status copy, disabled clean buttons, and a version/build footer. Live public, private, and read-only county editor browser verification passed with zero console or network errors, and the first ordinary scheduled v0.7.2 public publisher run succeeded on December 30 at 14:33 UTC. No schedules or source enrollments changed, and no extra GIS provider run was triggered. The [v0.7.2 release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.7.2) is published. See the [release record](docs/release-v0.7.2.md).

## v0.7.1 coordinated security maintenance deployment, December 30, 2026

[PR #317](https://github.com/clearparcel/GIS-Data-Watchtower/pull/317) merged as `2fe877094782828220861c295314824402896cd6`. All seven [merged-main CI jobs](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/52759622578) passed, and Dependabot alert #1 (`pypdf`) is resolved. Production dashboards, county editor, multi-container attachment scanner (ClamAV 1.5.5), regular cloud worker, public publisher and weekly digest run the validated v0.7.1 images. Both registry vulnerability scans completed with zero fixable vulnerabilities (zero total on the scanner image; only upstream unfixed OS advisories and the documented unfixed `Pillow 13.0.0` Moderate advisory on the application image). Live public and authenticated private reads, county profile and statewide exports (JSON, XLSX, PDF), disabled private default-URL checks, and anonymous scanner rejection passed. Legacy service traffic tags were pruned and an orphaned unmounted configuration volume was removed from the private dashboard while preserving IAM, schedules, rollback revisions and source enrollment; no extra GIS provider run was triggered. The first ordinary scheduled public publisher execution on v0.7.1 succeeded on December 30 at 13:43 UTC. The [v0.7.1 release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.7.1) is published, and public README and user-guide screenshots were refreshed to v0.7.1 (archiving the November 18 v0.5.4 captures under `docs/images/archive/2026-11-18/`). See the [release record](docs/release-v0.7.1.md).

## v0.7.0 coordinated deployment, December 8, 2026

[PR #314](https://github.com/clearparcel/GIS-Data-Watchtower/pull/314) merged as `9fda2a2d4a2a3a295294fa328a7779f68b0fa967`. All seven merged-main CI jobs passed. Production dashboards, county editor, attachment scanner and three scheduled job definitions use the validated v0.7.0 images. Live public and authenticated private reads, all county exports and scanner smoke checks passed. Production IAM, schedules and source enrollment were preserved; the MnGeo participation adapter is deployed but dormant. The first ordinary scheduled public publisher execution passed on December 8, and subsequent ordinary daily provider and weekly digest runs executed under v0.7.0. The [v0.7.0 release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.7.0) is published. See the [release record](docs/release-v0.7.0.md).

## December 7 county currency follow-up

[Two-county currency evidence and Roseau cutover follow-up](docs/lqp-red-lake-currency-2026-12-07.md): Lac qui Parle native 9,038 vs hosted 7,103 and state 8,876; Red Lake viewer 4,215 vs state 4,200. Actual publisher vintage and full access terms remain open. Roseau replacement configured; first regular observation pending. No new monitoring enrollment for these two counties.

## December 7 Roseau source replacement candidate

The [Roseau incident and replacement ledger](docs/roseau-source-replacement-2026-12-07.md) records the seven scheduled ArcGIS 404 errors, official Atlas parcel layer identity and matching one-time count of 16,011. Two replacement inventory products are recorded without runtime enrollment or inherited source observations. Terms review and owner-authorized cutover remain outstanding; full Roseau research stays open.

## December 7 statewide currency and parcel-name reporting candidate

The [statewide screening ledger](docs/statewide-review-2026-12-07.md) compares all 87 saved county parcel observations with the candidate registry and screens the 66 outside the recent detailed review set. MnGeo September corrections to St. Louis STATE_PIN and Murray OWNER_NAME are reflected in current field-population results. New candidate reporting separates owner and taxpayer name fields without adding direct-source queries. Detailed source currency and policy reviews, exact-head CI and release acceptance remain outstanding.

## December 6 county research update (development only)

Initial research corrections and outstanding approval mapping are recorded in the [December 6 implementation ledger](docs/county-research-update-2026-12-06.md). Roseau remains open. No production release or monitoring configuration change is claimed. A separate PI-20 development candidate corrects either-side road attribution while preserving unique statewide statistics and labeling retained legacy observations. Live verification and release acceptance remain pending. A separate endpoint-reconciliation candidate preserves safe hosting categories through public projection and prevents disputed Douglas/Koochiching observations from inheriting unmatched inventory or schema evidence; current production endpoint receipts remain outstanding. The December 7 second research tranche updates evidence for thirteen additional counties, including fee distinctions and Dodge statewide participation, while preserving all runtime monitoring decisions. Exact approval-ID mapping and unresolved evidence remain open.

## December 7 container security follow-up; included in v0.7.0

[PR #308](https://github.com/clearparcel/GIS-Data-Watchtower/pull/308) merged as `a818829522c4e002ba8d3537be02cccac402d86e`. The patch requires updated Debian OpenSSL packages and Alpine BusyBox packages; see the [dated security follow-up](docs/security-openssl-2026-12-07.md). Its exact-head CI and merged-source CI succeeded (runs [47829671394](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/47829671394) and [47836863000](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/47836863000)). The v0.7.0 release record documents the subsequent production image scans and smoke acceptance.

## December 8 MnGeo participation source; dormant implementation

[PR #312](https://github.com/clearparcel/GIS-Data-Watchtower/pull/312) merged as `c9d4a116ce6becfa544de4c7a894fe8df56ec22f`. All seven merged-source CI jobs passed ([48110182687](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/48110182687)). The separate participation adapter is now deployed in v0.7.0 but is not enrolled. On December 8 the owner confirmed verbal permission from MnGeo for the discussed low-frequency monitoring and attributed reporting scope; see the [participation authorization and enrollment gate](docs/county-participation.md). Separate operational enrollment approval remains open. No participation monitoring activation is claimed.

## v0.6.3 security release deployed November 29, 2026

The dashboards, county editor, attachment scanner, regular cloud worker, public publisher and weekly digest use the security release from `0686a08491452f5d648cd8569d0dd6dbfed52492`. Zstandard, XML and OpenSSL runtime libraries were refreshed. Both actual production images passed independent scans with zero fixable high or critical findings at verification. Staging and production smoke checks passed; the first ordinary scheduled publisher execution succeeded. No monitoring schedules or invocation policies changed. See the [release record](docs/release-v0.6.3.md). Cloudflare migration PR #294 remains separate.

## v0.6.2 deployed November 19, 2026

The dashboards, county editor, cloud worker, public publisher and weekly digest
use v0.6.2 from `f66846c`. Curl now requests configured URLs literally, including
paths containing braces or brackets. See the
[release record](docs/release-v0.6.2.md) and [PR #291](https://github.com/clearparcel/GIS-Data-Watchtower/pull/291).

## v0.6.1 deployed November 19, 2026

The dashboards, county editor, cloud worker, public publisher and weekly digest
use v0.6.1 from `908b80f`. The worker now retains a provider's HTTP 429
backoff when curl is interrupted after receiving the response headers. See the
[release record](docs/release-v0.6.1.md) and [PR #288](https://github.com/clearparcel/GIS-Data-Watchtower/pull/288).

## v0.6.0 sixth-review fixes deployed November 19, 2026

The public dashboard, internal dashboard, county editor, regular cloud worker,
public publisher and weekly digest use the v0.6.0 image built from `ecfd832`.
The first scheduled v0.6.0 publisher execution succeeded. Release checks covered
all 87 county profiles, a public county PDF, the statewide workbook, and source
health and worker provenance. See the [release record](docs/release-v0.6.0.md)
and [PR #285](https://github.com/clearparcel/GIS-Data-Watchtower/pull/285).

## v0.5.9 fifth review fixes — deployed, 2026-11-19

Deployed November 19, 2026 from `ddc1c39` (PRs #282 and #283); see the
[release notes](docs/release-v0.5.9.md). Regression tests are in
`tests/test_fifth_review.py`. The private registry and stored aggregate passed
the added checks before rollout (every completeness settings object passes the
new validation, no stored worker name or source `worker` carries surrounding
whitespace), with no registry change needed. The weekly digest job runs the
release image too.

Publication integrity: a single source or worker record already in private
storage with an unreadable or future time no longer stalls the whole fleet. The
publisher keeps that record's last published version, publishes the rest,
reports it under `clock_quarantine` and logs a
`watchtower_publisher_clock_quarantine` line; a future fleet `generated_at` is
still refused (V01). A stored future heartbeat no longer blocks retiring an
inactive worker in private storage (V02). A zero-attempt deferral no longer
reinstates a retired source, privately or publicly (V03). A present but
unreadable source `checked_at` is refused at the private write and quarantined
by the publisher, and a rebuilt aggregate's zero-attempt deferral keeps the
published measurement (V04). Last success and availability times no longer
depend on the order in which workers' reports arrive (V05). A worker name with
surrounding whitespace is refused by aggregation, publication and the digest,
and the watchdog does not report it as a missing worker (V06).

Provider checks: a participation row without a county identifier, or with an
unreadable participation flag, fails the quality check and keeps the last valid
measurement (V07). The grouped-total check counts null-county and excluded
groups too (V08). Recognized fields inside a completeness settings object are
validated before any request (V09). Layer URLs with a query string build
count, statistics, metadata and sublayer requests from the parsed path (V10).
Extents in different spatial references are recorded as an informational
`spatial_reference` change instead of a shift, and inverted or non-finite
bounds are unmeasured (V11).

Operations: the weekly digest reads ISO acquisition dates in the county catalog
as the county views do (V12) and refuses an aggregate whose `generated_at` is
more than five minutes in the future (V13).

Pre-deploy checks for the next release: no `gac_completeness` or
`mngac_completeness` object in the private registry has an invalid recognized
field, and no stored source `worker` carries surrounding whitespace.

## v0.5.8 fourth review fixes — deployed, 2026-11-18

Deployed November 18, 2026 from `f923be9` (PRs #279 and #280); see the
[release notes](docs/release-v0.5.8.md). The private registry and stored
aggregate passed the added checks before rollout (completeness settings are
booleans or objects, source `worker` values are plain names, no future check
times), with no registry change needed. The weekly digest job runs the release
image too.

Fixes from the fourth review of `754859e` (v0.5.7).

Publication integrity: a complete report no longer retires a source whose
provider check is newer than the report, and a retired source returns only
with a provider check after its retirement; the publisher applies the same
ordering (Q01). A worker report with a source `checked_at`, or a worker
retirement, more than five minutes ahead of the merging clock is refused at the
private write, so it can no longer block publication of other workers' updates
(Q02). A stored future heartbeat no longer blocks a valid worker retirement in
the publisher (Q03). A same-worker deferred first check keeps the shared
aggregate's last measurement and check time, with the backoff warning (Q04).

Provider options and quality checks: `gac_completeness` and
`mngac_completeness` must be `true`, `false` or a settings object (Q05).
Parcel completeness groups by the canonical Minnesota county like Address and
Road, so an alias is never a second county, a typo is an excluded group, and a
non-text county value is malformed (Q06). Conflicting, malformed or empty
participation metadata fails the quality check and keeps the last valid
measurement instead of replacing it (Q07). Grouped records larger than the
layer total fail the quality check instead of reporting complete (Q08). A
layer response without a usable extent keeps the last valid bounds, so a later
shift is a `spatial_extent` change with its configured severity (Q09).

Operations: a malformed source `worker` assignment is an explicit input error
for the publisher and weekly digest; the publisher's watchdog now runs before
input validation and still alerts on valid overdue workers (Q10). The weekly
digest refuses an invalid `schema_version` or `generated_at`, and an empty
legacy fleet without a generation time needs explicit ok/warn/error tallies
(Q11).

## v0.5.7 third review fixes — deployed, 2026-11-18

Deployed November 18, 2026 from `206c4be` (PRs #274 to #277); see the
[release notes](docs/release-v0.5.7.md). The private registry and stored county
catalog passed the added checks below before rollout, with no registry change
needed. The weekly digest job now uses the release image too, so the v0.5.6
digest fix (#268) and the watchdog default below are live.

Fixes from the third review of `2310764` (v0.5.6).

Publication integrity: a source's measured values are ordered by its provider
check time, so overlapping workers can no longer republish an older
observation in either arrival order, and `last_success_at` is the source's own
check time (T01). The publisher refuses an aggregate dated more than five
minutes ahead of its clock, and stored or published future times no longer
block a corrected aggregate (T02). A mistyped source status is refused instead
of publishing beside an all-clear fleet (T03). A worker whose first report is
filtered records only its heartbeat until its first complete report (T10). The
public worker card now reads "Last fully successful worker run" (T11).

Provider options and change detection: request-producing options (`count`,
`discover_parcel_layer`, `parcel_quality`, `geometry_sample`, `item_metadata`,
`prefer_curl`) must be JSON booleans (T04). The Minnesota county catalog must
name all 87 counties once, checked per raw row, with aliases stored under the
canonical name (T05). A statistics group without its county attribute, or a
duplicate-ID group smaller than two, is malformed rather than zero (T06). A
check that did not read the parcel layer reports no parcel-schema change, and
tracked values keep a per-key baseline (T07). An explicit `null`
`extent_shift_percent` is refused before any request (T08).

Operations and test reliability: the publisher watchdog's default now also
expects every non-retired worker a source is assigned to, so a missing
assigned worker alerts even without `WATCHTOWER_WATCHDOG_WORKERS` (T09). The
Windows live-lock contention test stops its owner gracefully and retries
temporary-directory cleanup (T12). The CRM terms client closes HTTP error
responses (T13).

## v0.5.6 follow-up review fixes — deployed, 2026-11-18

Deployed November 18, 2026 from `9979b63` (PRs #266 to #272); see the
[release notes](docs/release-v0.5.6.md). The private registry and stored county
catalog passed the added checks below before rollout. The scanner and weekly
digest images were outside this release; the digest fix below applies when
that image is next updated.

Fixes from the follow-up review of `f8f0997` (v0.5.5). Provider controls fail
closed: `enabled` must be a JSON boolean, a long zero-padded `Retry-After`
keeps its full delay, numeric change thresholds must be finite, the
layer-name guard follows the canonical adapter and service layer selection,
and a `cloud-job` with no eligible source claims no provider-run slot (#266).
Change detection keeps each field's last valid baseline across partial and
rate-limited checks, the Minnesota county catalog must name every county once,
and malformed ArcGIS statistics are unavailable rather than zero (#267). A
county with an unknown check or worker-report time counts as check overdue,
the weekly digest reports missing workers and refuses an empty aggregate
(#268). The publisher refuses invalid or disagreeing counts, padded approval
values publish, and year-boundary dates are unknown instead of failing county
output (#269). The private dashboard drops cached history after a confirmed
hosted removal (#270). Finding F16 is accepted as designed: the editor's
status read may replay the saved private enrollment
([ADR 0001](docs/adr/0001-status-read-reconciles-county-enrollment.md)). The
county editor now lets a client read an early 403/413/415 rejection before
closing a connection with an unread body, which fixes an intermittent Windows
connection abort (WinError 10053) in CI. The added registry checks are
JSON-boolean `enabled`, finite thresholds, `expected_layer_name` on a service
only with `discover_parcel_layer`, and catalog county names that all resolve to
Minnesota counties.

## v0.5.5 November 18 review fixes — deployed, 2026-11-18

This release deploys the fixes from the November 18 review of `ff9f9a7`
(PRs #258 to #263, described below). The private registry passed the stricter
v0.5.5 checks before rollout, and the predicted coverage counts matched the
live dashboard. The public site reports v0.5.5. Production provider schedules
were not changed, and no provider run was started for this release. See the
[release notes](docs/release-v0.5.5.md).

## Repository housekeeping — done (#263)

Items R4 to R6 of the November 18 review. The three missing triage labels
(`needs-triage`, `needs-info`, `ready-for-human`) now exist in the issue
tracker, and the audit digest issue (#254) states the pilot and the
November 18 review with links. The user guide and README screenshots were
recaptured from the public dashboard running v0.5.4; the October 12 captures
are archived under `docs/images/archive/2026-10-12/`.

## Low-severity review cleanup — deployed in v0.5.5 (#262)

Findings 13, 16, 19, 20, 22, 23, 26, 27, 29 and 30 and repository item R2 of
the November 18 review of `ff9f9a7`. The statewide export no longer fills a
never-checked source's check time with its worker's report time; the report
time has its own column. MnGeo catalog approval reads `yes`/`no` and
`true`/`false` the same way and leaves a missing value blank instead of
"false". Catalog acquisition and refresh dates are read once as calendar dates
everywhere, and an implausibly future date is unknown rather than recent.
`watchtower status` reports a missing state file as uninitialized with exit 1.
County REST layer links are validated by URL segment instead of a
backtracking pattern (the open CodeQL alert). `WATCHTOWER_WORKDIR` is now the
parent of each `cloud-job` run's own directory. Build provenance (schema v2)
names CI's value `image_config_digest`. The geometry-sample "multipart" fields
are documented as multiple-ring counts. An unused statistics helper is removed,
a statewide snapshot reads the county list once, and `.worktrees/` is ignored.

## Run-lock restart review fix — deployed in v0.5.5 (#261)

Finding 07 of the November 18 review of `ff9f9a7`. A check now waits up to
five seconds for the run lock before reporting that another check is running.
Windows can keep a killed process's lock for a moment after it exits, which
made an immediate restart fail. A live owner still holds the lock past the
wait, so overlapping checks are refused as before.

## Publisher and coverage review fixes — deployed in v0.5.5 (#260)

Findings 04, 10 and 11 of the November 18 review of `ff9f9a7`. The public
publisher now rejects a private aggregate whose `counts`, `sources` or
`workers` containers are missing or malformed before projecting it, so a fresh
destination can no longer receive a healthy-looking empty fleet. An assigned
source whose worker record is missing is no longer counted as current. A stored
observation from a county-direct source that the county's research decision
now blocks (`hold-for-terms`, `not-appropriate`, or a stop request) is kept in
the county profile as history but no longer counts as an active monitoring
path; a valid statewide path still counts.

## Provider-control review fixes — deployed in v0.5.5 (#259)

Findings 05, 06, 09, 14, 17, 24, 25 and 28 of the November 18 review of
`ff9f9a7`. The registry check now refuses `execution_profiles` that are not a
list of exact profile names, `expected_layer_name` on adapters that cannot
honor it, and non-finite or over-hour retry delays, all before any request. A
stored backoff with an unreadable deadline becomes an operator hold instead of
releasing its host, and merged backoffs compare instants rather than text.
`Retry-After` accepts any number of digits. A `check` that selects no source no
longer claims the provider-run slot, and its CLI JSON keeps `scope.type=empty`.
Provider cadence and 429 handling are otherwise unchanged.

## Review fixes for ff9f9a7 — deployed in v0.5.5 (#258)

Monitoring accuracy (findings 02, 03, 08, 15, 18, 21): a failed check keeps
the last usable observation as its comparison baseline, so a schema or count
change made during an outage is reported on recovery. A county catalog with
fewer counties than `expected_count` is rejected and the complete catalog kept.
A change configured at `error` severity fails the source, and unsupported
severities stop the run before any request. Service checks compare the
selected parcel layer's schema. A configured WKID the layer no longer reports
is a warning, and inconsistent completeness counts are unavailable rather than
0%. Provider requests and cadence are unchanged.

### Dashboard table filters

Table filters now hide rows with the `hidden` attribute, and the table CSS keeps
hidden rows hidden at phone widths. Before this change, the mobile table rule
kept every row visible, so county, source and MnGeo field searches had no effect
at widths up to 760 px. On the counties page, **Actively checked** and **Check
overdue** now filter on check age, separate from health, so a current county
that needs attention is still listed as actively checked. A new **Checks
passing** option filters on health. These are findings 01 and 12 of the
November 18 review of `ff9f9a7`. Merged in #258; not deployed yet.

## v0.5.4 layer renumbering check — deployed, 2026-11-18

This release lets an ArcGIS layer source name the layer it expects, so a
provider renumbering layers inside a service fails with a clear "layer name
mismatch" error. It also gives the county catalog's transfer-limit error a real
status and message, and updates `opentelemetry-api` to 1.45.2. MnGeo swapped
the Plan Parcels Open layers in November 2026; the private registry was updated
separately on November 17 and both statewide MnGeo sources recovered on the
November 18 run. The public site reports v0.5.4. Production provider schedules
were not changed, and no provider run was started for this release. See the
[release notes](docs/release-v0.5.4.md).

## v0.5.3 review fixes — deployed, 2026-11-12

This release applies the November 12 repository review fixes. A
`not-appropriate` decision now blocks every county-direct parcel source. OGC
capabilities errors are now reported as source errors. The modern GAC parcel
result counts toward coverage. Incomplete registry entries stop a run before
dispatch. The loopback dashboard is protected from rebinding, and editor scans
stay within the request deadline. The public page refreshes when county
freshness changes, and county PDFs show observation dates and the cache warning
on every page. The public site reports v0.5.3. Production provider schedules and
monitoring registries were not changed, and no provider run was started for this
release. See the [release notes](docs/release-v0.5.3.md).

## v0.5.2 county monitoring — deployed, 2026-11-09

This release makes policy links and permission dates optional in the County
editor, adds the county's reported direct-data update frequency, and allows a
bounded public REST metadata/count check when reviewed available policies show
no restriction. A specific county stop request, explicit decline, applicable
terms restriction, fee or licensing hold continues to block monitoring. Direct
file checks still require affirmative county permission. The update-frequency
field describes county publishing practice and does not set Watchtower cadence.
The public site reports v0.5.2. Production provider schedules and monitoring
registries were not changed, and no provider run was started for this release.
See the [release notes](docs/release-v0.5.2.md) and
[source monitoring guide](docs/county-source-monitoring.md).

## v0.5.1 review corrections — deployed, 2026-11-08

The public dashboard, internal dashboard, county editor, regular cloud worker
and public publisher use v0.5.1, built from committed source
`f7e82feaa05afaa01f2766a57a3ad9371ad31c02` and merged through PR #231.
The public footer, readiness, county routes and exports passed live checks.
All 24 source observations and worker provenance matched the retained aggregate;
87 county profiles remain available. Runtime settings, IAM and schedules were
preserved; previous revisions remain available for rollback.

1,081 local tests, the full Windows/Linux CI matrix, dependency/container scans,
148 installed-image tests, source hashes and runtime inventory comparison passed.
Actual staging storage verified bounded attachment reads and private atomic audit
records. Staging browser access required Google sign-in, so no authenticated
browser walkthrough is claimed. No extra provider run was made. Manual publisher
execution was rejected by automatic approval review and was not performed;
the existing scheduled publisher subsequently completed successfully on v0.5.1.

The fixes cover enrolled DNS destinations, corrupt private state, directory
outages, LAN authentication, save attribution and redundant storage/research work.
See the [release record](docs/release-v0.5.1.md) and
[review disposition](docs/review-remediation-v0.5.1.md).

## v0.5.0 coordinated release — deployed, 2026-11-07

The public and internal dashboards, county editor, regular cloud worker and
public publisher ran source `69619565646372aa3e7b346a2e9a3bbfc06901ec` from
merged release PR #228. All six CI combinations and container scans passed;
1,058 local tests and 39 installed-image tests passed. Installed source and
OS/Python inventories matched the reviewed and scanned artifacts. Scoped worker
storage access, live version, authentication, source results, provenance and
unchanged schedules were verified. The public publisher completed successfully;
no extra provider run was made. Rollback revisions remain available. The owner
provided a screenshot confirming the revised editor and review controls.
See the [release record](docs/release-v0.5.0.md).

## County editor source checks — deployed in v0.5.0

The editor connects explicitly approved direct service and data-file links
from the county editor to the normal worker registry. Enrollment requires open
access, reviewed restrictions and terms, affirmative county permission, and a
worker assignment. Revisioned private saves preserve removals and concurrent
county edits. Checks read service details and one count, or file headers; their
results reach the existing aggregate and public publisher without permission
references. Existing terms holds, stop decisions and backoff remain in force.
The cloud worker's exact-object read access is configured and verified. The
hosted editor offers its active regular schedule; local workers require an
explicit operator configuration. Saved enrollments join the next regular run.
See the [source monitoring guide](docs/county-source-monitoring.md).

## County information editor improvements — deployed in v0.5.0

The editor replaces the long contacts form with section navigation, compact
dataset summaries and a separate save area that does not cover editing controls.
Save changes explains public publication and private records; a change review,
discard confirmation and contact-removal undo help protect edits. Confirmed saves
survive list-refresh failures, ambiguous writes retain their retry request, and
validation feedback identifies fields. Private uploads explain linking and file
checks, retain selected files during form updates and show progress locally.
Conflict comparisons preserve the draft, and repeated Central times request an
occurrence only when needed. These changes are included in v0.5.0. See the
[editor guide](docs/county-editor-guide.md).

## Internal UI review fixes — deployed in v0.5.0

The dashboard preserves paused refresh and open sections when a change link
returns to a source. Saved preferences are restored before disclosure events
can persist state, and linked evidence opens after restoration. A count measured
during a failed quality check uses that observation's time; retained counts with
no trustworthy measurement time show Unavailable. These fixes follow the two
independent v0.4.3 review findings and are included in v0.5.0.
See the [fix handoff](docs/ai/handoffs/2026-11-07-internal-ui-review-fixes.md).

## Internal UI v0.4.3 — deployed, 2026-11-07

The internal dashboard was updated from merged source
`81807110dca882a57fed7d7f3acf7449badc7946`. Main CI, both container scans and
14 installed-image acceptance steps passed. The installed artifact and live
revision identity were verified, and the owner confirmed the updated signed-in
UI. Non-image runtime settings and IAM match the rollback baseline. The
previous revision was retained. At that release, the public site remained
v0.4.2 and provider jobs and schedules were not updated. Saved source results and worker provenance were
rechecked; bounded live request logs showed successful responses and no server
errors.
See the [release record](docs/release-v0.4.3.md).

## Internal dashboard workflow — included in v0.4.3

The internal UI puts linked failures and overdue reports first,
adds saved change evidence and source-specific checks, preserves reading state
during refresh, completes mobile navigation, and adds Provider Terms action
filters and scoped downloads. County profiles use shorter sections and link
one detailed field-results view. It builds on the public UI candidate below.
Authentication, read-only hosting, provider permissions and polling are preserved.
Synthetic validation preceded deployment; live identity and owner UI confirmation
are recorded in the release above. See the [UI guide](docs/internal-dashboard-ui.md)
and [implementation handoff](docs/ai/handoffs/2026-11-07-internal-ui.md).

## Plain-language public UI — deployed in v0.5.0

The public UI simplifies county search and access columns, separates recent
checks from overdue coverage, and replaces technical metric labels with data
completeness language. Public directory pages show a readable update time and
purposeful source links. Detailed comparisons move to the completeness page;
field names, schema evidence and earlier research remain in expandable details.
Stored observations, permissions and export schemas are preserved. The public
deployment includes these changes in v0.5.0. See the [implementation handoff](docs/ai/handoffs/2026-11-07-plain-language-ui.md).

## v0.4.2 county PDF summaries — deployed

County PDF downloads now use the approved three-page summary: contacts and
access; policy, restrictions and monitoring; MN GAC field summaries. Each page
uses the GIS Data Watchtower logo and name. Long text links to the full online
profile. Missing observations remain unknown. The public dashboard serves the
new PDF as of November 6, 2026. See the [release record](docs/release-v0.4.2.md).

## v0.4.1 county access display consistency — deployed

Published county-editor settings now lead the county page and populate the
county list, map/overview profile, and export summaries. Packaged parcel-access
research remains separately labeled for provenance and monitoring decisions.
Apply does not change monitoring sources, permissions, or administrator notes.
The public dashboard was deployed November 6, 2026. Live Aitkin page, index,
map profile, and JSON/CSV/Excel/PDF checks passed; its saved directory and the
monitoring snapshot were unchanged. See the [release record](docs/release-v0.4.1.md).

## Scanner readiness — historical evidence reconciled, 2026-11-08

The November 6 record retained on PR #213 states that the startup fix was
promoted and that clean/encrypted PDF checks and authentication checks passed.
Its exact historical source is preserved in the
[v0.4.0 record](docs/release-v0.4.0.md). This reconciles the stale candidate label;
it does not claim a new live acceptance test on November 8.

## v0.4.0 county directory and administration

The public dashboard and separate, IAP-protected county editor went live on
November 6, 2026. The public dashboard serves county profile HTML, JSON, CSV,
XLSX, and PDF. Live checks matched all 87 county identities and 116 contacts
and confirmed the pilot could open a county record. A production Aitkin edit
was verified in public JSON and HTML on November 6.
The attachment check remains pending. See the
[release record](docs/release-v0.4.0.md) and
[county directory contract](docs/county-directory-contract.md).

## Washington County parcel service — proposed, 2026-11-05

The county-operated GISViewer/Parcels MapServer layer 0 is now a research
candidate for one daily read of service metadata and a parcel count. County GIS
staff reported typical monthly data updates and no fees for standard data.
The public research records the open-data resolution and its usage-agreement
condition without claiming explicit county permission for automated checks.
`check_scope` limits this candidate to details and a count. A private source
registry change, schedule/cadence check, release, and observed worker result
are still needed before Watchtower can report an active county-direct check.
## v0.3.13 provider terms view and digest follow-ups — deployed, 2026-11-03

All surfaces run v0.3.13 (`d1ee22d`, tagged `v0.3.13`). The private dashboard
has a **Provider Terms** page: each county and state agency's data-use terms
status, read-only from the private CRM with a dedicated credential that the CRM
allows only that one read, overdue follow-ups first, cached while the CRM is
unreachable (#201, closes #185). The weekly digest adds a provider-terms line and
follow-up lists. Only the private dashboard and the digest job gained settings;
the public dashboard and the other jobs changed only their image. See
[the release record](docs/release-v0.3.13.md).

## v0.3.12 coordinated release and weekly digest — deployed, 2026-11-03

All surfaces run v0.3.12 (`4b8f02b`, tagged `v0.3.12`). Data freshness (when the
publisher last changed its data, against an expected interval) is shown on the
private dashboard separately from check freshness, and is never an alert (#197).
A dedicated job sends the weekly digest every Monday at 7:45 AM Central: stale
and undated sources and overdue checks, emailed through an informational alert
policy. The dashboards and existing jobs changed only their image. See
[the release record](docs/release-v0.3.12.md).

## v0.3.11 coordinated release — deployed, 2026-11-03

All four surfaces run v0.3.11 (`21eecb7`, tagged `v0.3.11`). The private
dashboard now runs `watchtower private-dashboard` from the standard image; the
out-of-repo wrapper and separate dashboard image are retired. Its overview shows
alerts derived from source status and freshness, and run history records check
time, rate limiting and deferral per source (#194). The public dashboard and the
jobs changed only their image. See [the release record](docs/release-v0.3.11.md).

## v0.3.10 coordinated release and provider-run alerting — deployed, 2026-11-03

All four surfaces run v0.3.10 (`6be9f09`, tagged `v0.3.10`): the October 31
audit fixes (#157–#166) and the provider-run watchdog (#192). The private
dashboard now has its own read-only identity. Schedules, the 23-hour spacing
guard and the execution profile are unchanged. Public acceptance passed and the
footer shows v0.3.10.

Provider-run alerting is active: tool failure (exit 3), no provider run
reported in 26 hours (publisher watchdog), and publisher absent for 1 hour.
Synthetic tests opened both log-based incidents; the old "any non-zero exit"
policy is disabled. The signed-in private-dashboard check passed on the
read-only identity. Pending: the first daily provider run on v0.3.10. See [the release record](docs/release-v0.3.10.md)
and [provider-run alerting](docs/provider-run-alerting-proposal.md).

## v0.3.9 coordinated release — deployed, 2026-10-29

All four surfaces run v0.3.9 (`0526041`, Cloud Build `08d5ecf8`) with the
county permission gate (#153) and the ClearParcel GIS Data Watchtower name
(#154). Only the job images changed; schedules, the 23-hour spacing guard,
and the execution profile are unchanged. The private registry (35 entries)
passed `validate_source_registry`. Public acceptance passed and the footer
shows v0.3.9. No job was executed. See [the release record](docs/release-v0.3.9.md).

## County check permission — deployed in v0.3.9, 2026-10-29

The checker follows the county research record before it contacts a server
the county itself operates. A `not-assessed` parcel source on that kind of
server is not polled unless affirmative permission is recorded.
`stop_requested` also skips a direct query of the county's ArcGIS Online
hosted feature or map service. MnGeo, Commons, and ArcGIS Online item
metadata stay outside those gates. `hold-for-terms` is unchanged. A
`details-and-count` permission reads service metadata and a record count
only on the hosts the gate covers. Public pages do not present a paused
county-server check as a failure.

A dry-run against the live registry skips `awaiting-permission` for aitkin,
beltrami, dakota, olmsted, pipestone, ramsey, rice, st-louis, and waseca, and
`hold-for-terms` for brown and swift. Koochiching is still checked by design:
its source is on ArcGIS Online (`services3.arcgis.com`), not a county-operated
server, and the gate applies only to county servers (ArcGIS Online only for a
stop request). No job was executed. See [the release record](docs/release-v0.3.9.md).

## v0.3.8 coordinated release — deployed, 2026-10-24

All four surfaces run v0.3.8 (`2a688d6`, Cloud Build `a05785e2`) with the
October 24 audit fixes (#145–#150). Only the job images changed; schedules,
cadence, environment and execution profiles are unchanged. The private
registry passed the new source-ID check before the provider job was switched.
Public acceptance passed and the first v0.3.8 publisher run succeeded; a
signed-in private check is pending, and the first v0.3.8 provider run is the
October 25 05:00 schedule. No job was executed by hand and no provider was
polled. See [the release record](docs/release-v0.3.8.md).

## v0.3.7 dashboard release — deployed, 2026-10-23

The public and private dashboards run v0.3.7 (`39cff31`, Cloud Build
`7e16d1bf`) with the October 23 review fixes (#131–#141), including hosted,
immutably cached brand images. The provider and public-publisher jobs stay
on v0.3.6, unchanged, by owner decision. Public acceptance passed; a
signed-in private check is pending. No job was executed and no provider was
polled. See [the release record](docs/release-v0.3.7.md).

## Backup check and access review — passed with recommendations, 2026-10-20

A read-only check restored every operational object into isolated storage
byte for byte, and the publisher replay reproduced the live public snapshot.
At the time, protection was only a 7-day soft delete. Since November 3,
2026 (#181), the state storage also keeps object versions, deleting
superseded versions 90 days after they are replaced; an independent copy in
another project and region is deferred by owner decision. The access review
found least-privilege bucket roles and no service account keys; its
recommended changes were decided and applied on November 3 (one moved to
#205). See [the review](docs/backup-access-review-2026-10-20.md).

## v0.3.6 coordinated release — deployed, 2026-10-20

All four surfaces run v0.3.6 (`77dd1e4`, Cloud Build `da835e18`) before the
first observed daily run on October 21. The provider job enforces the
owner-approved 23-hour minimum between provider runs with no start-delay
tolerance (the spring daylight-saving day's run is skipped if it would start
under 23 hours after the previous one), and the MnGeo county
catalog reads each county's ArcGIS item metadata dates (never for
hold-for-terms counties). Public and private acceptance passed; no provider
was polled. See [the release record](docs/release-v0.3.6.md).

## Provider-run spacing guard and county metadata dates — deployed in v0.3.6, 2026-10-20

Two owner-requested changes, merged and deployed October 20 in v0.3.6.
`WATCHTOWER_MIN_DISPATCH_HOURS`
makes the owner-approved 23-hour minimum between provider runs a technical
control: every `cloud-job`, `check` and private-dashboard refresh claims a
per-profile compare-and-swap slot before any provider request, and an early
run exits 4 unless it records an override reason. The start-delay
tolerance defaults to 10 minutes, which keeps the spring daylight-saving run
(23 elapsed hours) from being skipped; production sets it to zero, so that
run is skipped (see the v0.3.6 entry above). The MnGeo county catalog can
also read each county's own
ArcGIS item metadata (`item_metadata: true`, never for hold-for-terms
counties), so dashboards show the county's
metadata publication and content dates beside MnGeo's acquisition date, now
labeled as such. Both are enabled in production by v0.3.6. See
[configuration](docs/configuration.md#provider-run-spacing).

## WT-15 sign-off — accepted with Todd open, 2026-10-20

The owner accepted dispositions for the October 16–18 FEMA, Beltrami and
Hennepin issues and closed the historical recovery-certification requirement
as unachievable from retained evidence (original reports are not recoverable
from logs), superseded by per-run receipts from October 21. A single October 20
Todd direct-parcel timeout stays open until a receipt-backed ordinary run shows
recovery. Shawn is the responsible operator. See
[the sign-off record](docs/operations-wt15-signoff-2026-10-20.md).

## v0.3.5 coordinated release and live alert delivery — deployed, 2026-10-20

All four surfaces run v0.3.5 (`48124dc`, Cloud Build `54708f9f`) with certifi
2026.10.19. Public and signed-in private acceptance passed. Synthetic failure
and recovery digests were emailed and acknowledged without provider polling,
and alert delivery is now enabled on the daily provider job. The five
ordinary-cycle observation runs October 21–25. See
[the release record](docs/release-v0.3.5.md).

## v0.3.4 provider-job security release — deployed, 2026-10-20

The daily provider job now runs v0.3.4 (`64fd26b`, Cloud Build `b8ddb5e9`)
with certifi 2026.10.19 (#119, GHSA-6q48-6c7w-9gw2) and the unchanged v0.3.3
receipt and disabled-delivery settings. Readback confirmed all other settings
and the schedule unchanged; the job was not executed. Dashboards (v0.3.2) and
the publisher job (v0.3.0) still carry the old pin and need a separate
coordinated rebuild. See [the release record](docs/release-v0.3.4.md).

## v0.3.3 provider-job release — deployed, 2026-10-20

With owner approval, #115, #116 and #117 merged and the daily provider job now
runs v0.3.3 (`1b30dbd`, Cloud Build `a590ab0b`) with private run receipts on
and alert delivery disabled (logged dry run). Readback confirmed all other job
settings and the 5:00 AM schedule unchanged; the job was not executed. A
provider-job failure alert policy now emails the existing channel. Dashboards
stay on v0.3.2 and the publisher job on v0.3.0. First scheduled-run evidence,
delivery enablement, a test delivery and five ordinary cycles remain open.
See [the release record](docs/release-v0.3.3.md).

## Alert delivery candidate — local, disabled by default, 2026-10-20

A delivery module and CLI add a durable compare-and-swap ledger over the merged
preview: accepted (`queued`), `sent`, and operator-`acknowledged` states, with
key-based idempotency, held ambiguous outcomes, bounded retries, recovery
resolution, incident reopening and rollback by disabling. A `structured_log`
transport candidate runs only inside a Cloud Run job. An optional run-evidence
stage (off by default) records each provider run's exit code and minimized
original report, then runs delivery over that history with a registry-derived
scope. Tests use injected fake transports and synthetic evidence. Hosted notification routing was inspected
read-only; it covers infrastructure symptoms only. No message was sent and no
route, policy, IAM, schedule or production configuration changed. Activation,
approved delivery/acknowledgement and five ordinary cycles remain open.
See [the runbook](docs/alert-routing.md).

## Alert-routing rehearsal — local candidate, 2026-10-20

An offline preview tool prepares private email message candidates for source
failure/warning, rate limit/backoff, overdue checks, evidence gaps and verified
recovery. It uses original correlated reports and an explicit expected scope.
Deterministic incident keys support delivery design but do not implement a
delivery ledger. No transport, channel activation, notification, provider check
or schedule change occurs. Real delivery/acknowledgement and five ordinary
cycles remain unverified. See [the runbook](docs/alert-routing.md).

## WT-02 actual inventory reconciliation — local evidence, 2026-10-20

The current 35-source registry was evaluated: 22 county-scoped parcel sources
need complete approval records, 2 parcel rows require separate scope review,
2 remain held by research, and 9 are outside this tool's parcel scope.
Aitkin/Morrison published product identities and existing issue constraints
were verified; no complete current approval/cadence ledger was supplied.
Private disposition drafts remain pending, and combined dispatch spacing is
unverified. No source, schedule, research decision or production configuration
changed. See [the evidence assessment](docs/monitoring-authority-evidence-2026-10-20.md).

## WT-15 historical diagnosis — local evidence, 2026-10-20

Execution-labelled logs and original persisted history explain October 16–18:
FEMA transport reset, Beltrami ArcGIS query error, and Hennepin imagery
fingerprint-change warnings. Later history records OK results for those
sources, but incomplete stdout and missing per-source timing/backoff fields
prevent formal recovery certification. The offline triage receipt correctly
retains five missing-report gaps. No operational changes or provider polling
occurred. See [the bounded diagnosis](docs/operations-diagnosis-2026-10-20.md).

## v0.3.2 private GAC correction — deployed, 2026-10-20

Both dashboards serve 100% traffic from merged source `3c078d8` (PR #108).
Hosted PR/postmerge CI and all 12 immutable build steps passed; local validation
ran 583 tests with 3 platform skips and required Node tests enabled.
The migrated private wrapper now preserves county, standard and view parameters.
Authenticated candidate and production checks passed form/map selection,
standard/scope navigation and standard-specific export identity within the
[release receipt](docs/release-v0.3.2.md)'s recorded scope. Public routes/exports
also passed. Service settings, IAM and provider/publisher jobs remain unchanged;
no provider polling was triggered. Jobs remain on v0.3.0; dashboards retain
v0.3.1 rollback revisions. The existing Todd source error remains outside scope.
See the [implementation handoff](docs/ai/handoffs/2026-10-20-private-gac-selector.md).

## v0.3.1 dashboard release — deployed, 2026-10-20

At the v0.3.1 release, both dashboards received 100% traffic from source `9ee6c5a`, following the
authorized merges of PR #105 and release preparation #106. All hosted checks
and the immutable image build passed; local validation ran 575 tests with
3 platform skips. Public routes/exports and signed-in private county pages,
filters, JSON and the identical candidate workbook passed bounded acceptance.
The separate private GAC county selector failed to retain selection. That gap was corrected and verified by v0.3.2 above.
An existing Todd source error remains. Provider/publisher jobs and schedules
are unchanged at v0.3.0; no provider polling was triggered.
See [the release receipt](docs/release-v0.3.1.md) for exact images, traffic,
validation limits and retained v0.3.0 dashboard rollback revisions.

## Isolated aggregate restore — merged, 2026-10-20 (#105)

A synthetic rehearsal exercises exact aggregate restoration, corrupt-backup
rejection, occupied/stale-write refusal and concurrent publisher conflict/retry
through the existing local storage backend. It preserves worker provenance,
observation clocks and retirement tombstones. See
[the rehearsal runbook](docs/isolated-restore-rehearsal.md).
GCS, complete operational backups and production restore remain unverified.
PR #105 merged as `cd2e071` after all eight hosted PR checks passed.

## Monitoring-authority reconciliation — merged, 2026-10-20 (#104)

An offline evidence matcher binds county-direct parcel sources to dated
approval/research/cadence records and flags missing, stale or conflicting
evidence. Existing disabled sources and research holds are preserved. Receipts
grant no activation authority. See [the reconciliation runbook](docs/monitoring-authority-reconciliation.md).
Initial tool validation was synthetic. The subsequent actual inventory
assessment above preserves the remaining approval/cadence evidence gaps.
PR #104 merged as `6a2f791` after all eight PR checks passed. No deployment
or source/schedule changes occurred at that merge. Post-merge hosted CI also passed.

## Offline operations triage — merged, 2026-10-20 (#103)

An offline receipt tool classifies saved execution exits and worker reports,
flags missing or contradictory evidence, and tracks source failure/backoff and
supported recovery. It does not poll, send notifications, or change operations.
See [the operations runbook](docs/operations-triage.md). Historical WT-15
provider causes were subsequently attributed in the diagnosis above;
complete original reports and formal recovery evidence remain unavailable.
WT-02 approval reconciliation, live alert delivery, restore/IAM proof and five
ordinary daily cycles remain open.
PR #103 merged in `464a767` after its hosted CI passed; no deployment occurred at that merge.

## WT-01 county scan labels — merged, 2026-10-20 (#102)

A read-only projection now combines county measurements with shared schema/scan
metadata from the same saved observation. The county profile and MN GAC county
view agree on completed scans, including zero-populated fields; explicit false,
unknown, and unavailable results remain distinct. JSON and Excel county detail
use the same projection; stored observations and provider behavior are unchanged.

Merged in `5af87ef`; PR and post-merge hosted CI passed. Deployed in v0.3.1,
with bounded public and authenticated private county acceptance recorded above.
See [the WT-01 handoff](docs/ai/handoffs/2026-10-20-wt01.md)
for validation, review status and the later deployment receipt.

**2026-10-14: v0.3.0 is deployed to production** from `main` `4e4dbec`.
That covers the public and private dashboards and the provider and publisher
jobs; the rollback baseline is v0.2.3 for the services and v0.2.2 for the
jobs. See [docs/release-v0.3.0.md](docs/release-v0.3.0.md) for the evidence.
- The validation provider run checked 33 sources: 27 ok, 1 warn, and 5 errors
  on provider servers during the MnGeo outage.
- Brown and Swift county-direct parcel sources are now skipped under
  hold-for-terms, so counties with parcel observations are 68/87.

## Cass County research update — merged 2026-10-14 (#100), deployed in v0.3.0

The owner asked on 2026-10-14 to update Cass. The county GIS/Map Services page
states that shapefile datasets are free to the public, so Cass's county-direct
access is now **free parcel data**. The county-direct review is complete;
the county profile stays incomplete because the statewide-repository and
county REST inventory categories are still unresolved. Monitoring
stays **not assessed**; no source was added or enabled. Research totals are now
83 complete (59 free, 13 fee-based, 11 viewer-only) with 4 unresolved.

## Content Security Policy hardening — merged 2026-10-14 (#99), deployed in v0.3.0

The owner approved this change on 2026-10-14. Both dashboards now allow inline
scripts only by SHA-256 hash, never with `'unsafe-inline'`. Only scripts the
templates wrote are hashed: each one carries a marker attribute whose name is
random per process, and the marker is removed before the page is sent. A
`<script>` that reached the page through data has no marker and does not run.
The six inline filter handlers were moved to `addEventListener`. Chromium
checks of the public and private pages showed no policy violations, the
filters still work, and an injected script and `onerror` handler were blocked.

Other owner decisions from the same day: the GAC denominator, stored query
strings and county contact data all stay as they are.

## Codex review fixes — merged 2026-10-14 (#79–#88), deployed in v0.3.0

An independent Codex review of the whole v0.3.0 stack (`adf3c38`...`a1cb2c7`)
found 14 issues. The fixes sit on top of `release/v0.3.0`:

- **Provider compliance:**
  - `Retry-After` is honoured in full up to a year, and is no longer capped at
    7 days. Backoffs longer than a week are flagged for operator review.
    Longer requests are held until an operator clears them.
  - Redirects to a host under 429 backoff are refused for the rest of the run,
    and the source stops without retries.
  - Enabled county-direct parcel sources for `hold-for-terms` counties are now
    skipped at run time, read from the data file on every run. Before this
    fix, only the dashboards applied hold-for-terms.
- **Shared aggregate:**
  - Reports with no source observations are refused, except an explicit
    fleet drain. A filter that matches nothing is an empty run.
  - A fleet report whose inventory shrink is refused keeps the worker's last
    fleet-level health and cannot take sources from another worker.
  - Source freshness follows the provider-check time, so a deferred record no
    longer looks freshly checked. `last_available_at` uses the source's check
    time.
- **Public accuracy:**
  - Stale warnings and failures count as overdue on the Counties page.
  - Missing static-site counts show "—" instead of 0.
  - Nested tables keep correct header scope.
- **Robustness:** huge decimal strings never become Infinity, and atomic
  writes also flush the directory on POSIX.

## v0.3.0 release candidate — merged 2026-10-14 (#79–#88), deployed in v0.3.0

The owner set **v0.3.0** as the next release. `pyproject.toml` is bumped on
this branch, which sits at the top of the review stack (#79–#86). It was
deployed on 2026-10-14. Read the
[release record](docs/release-v0.3.0.md) for its contents, the operator
compatibility notes (exit code 3, required build revision, publishable
profiles, new state fields) and the release gate. Merging, building and
deploying each need explicit owner approval.

## Tests and dead code — merged 2026-10-14 (#79–#88), deployed in v0.3.0

Housekeeping from the 2026-10-13 review (Package 8), stacked on
`fix/engine-hardening`. No behavior changes.

- Removed dead code: the uncalled `_destination_publicity`, `MNGAC_FIELDS_FILE`
  copies, the watch-module `_load_mngac_schema`, both `_county_mngac_summary`
  helpers, an overwritten monitoring-paths build in `_county_status`, the
  unused `_json` panel helper, two unused locals, and unused imports. Names
  other modules or tests reach through `dashboard.*` stay re-exported.
- Compatibility: every module attribute that v0.2.3 exposed and the review
  stack removed or moved still resolves, through `clearparcel.datawatch._compat`,
  for code built against v0.2.3 such as the private dashboard wrapper.
  `tests/test_compat.py` pins the list.
- New topic test modules: `test_aggregate.py`, `test_storage.py`,
  `test_cli.py` and `test_analytics.py` (the PostHog tests moved out of
  `test_gac_standards.py`, with added script-URL and token checks).
- UI tests check visible text (`tests/html_text.py`) instead of exact markup
  and full sentences, so copy and layout edits don't break CI. Policy caveats
  are still pinned.
- The test run prints nothing beyond unittest's own summary. `TOOLS_ROOT` is
  now `REPO_ROOT`.

## Engine and server hardening — merged 2026-10-14 (#79–#88), deployed in v0.3.0

Lower-severity engine items from the 2026-10-13 review (Package 7), stacked
on `ci/maintenance`. Deployed with v0.3.0 on 2026-10-14. Provider cadence, execution
profiles and request volume are unchanged.

- Exit codes: 0 ok, 1 warnings, 2 source error or empty run, 3 Watchtower
  failure (configuration, storage, refused merge, unexpected exception;
  previously 2).
- Provider values: only plain decimal strings become numbers, so leading-zero
  codes stay text (an SDA tracked value such as `007` may report one change
  after deployment). `NaN`/`Infinity` in provider JSON or older state files is
  read as missing, and state is always written as standard JSON.
- Requests: HTTPS→HTTP redirects are refused. Provider field names are placed
  in ArcGIS query clauses only when they are plain identifiers.
- Observations: each source's `checked_at` is its own check start. Aggregate
  records add `last_available_at` (the provider answered) next to
  `last_success_at`, and the private source page shows both. GAC
  observations report `observation_status` `none` when no population was
  scanned.
- Public: only `cloud` and `local` worker names are published, and
  `aggregate --worker` accepts only those; a run that publishes to the shared
  aggregate under any other profile (including `any`) is refused before
  polling. The public server answers `HEAD`.
  County exports are cached per published state, without blocking page views.
- Private dashboard: Basic-auth and refresh-token comparisons handle non-ASCII
  input. Links use the public URL sanitizer. Static-site counts are projected
  to integers.
- Storage: the unused unconditional `upload()` is removed, so every shared
  write is version-conditional. GCS read races back off with jitter.
  `cloud-job` uses a per-run temporary directory (inside `WATCHTOWER_WORKDIR`
  when that is set).
- Owner decisions after review (2026-10-14): schema-missing GAC fields stay in
  the mandatory-population denominator; the CSP drops `'unsafe-inline'` for
  scripts (separate change above); stored query strings stay in private state.
  Not changed, by decision: `tracemalloc` stays on, because it feeds the
  private memory chart, and no extra retry layer was added, because it would
  increase provider load.

## CI, build and supply-chain maintenance — merged 2026-10-14 (#79–#88), deployed in v0.3.0

Repository-tooling changes from the 2026-10-13 review (Package 6). No
application behavior changes. The owner has set **v0.3.0** as the next
release version (prepared separately at the top of the review stack).

- Dependabot now also updates the Docker base image; CI reads the base-image
  digest from the Dockerfile instead of keeping a second copy, and the
  supply-chain tests check that actions are SHA-pinned rather than which SHA,
  so Dependabot updates no longer fail the suite.
- CI: pushes to `main`, every pull request, and manual dispatch; superseded
  PR runs are cancelled; 30-minute job timeouts; CodeQL skipped for fork PRs.
- Preview/production container builds require the source revision;
  `setuptools>=77` matches the PEP 639 license field; the PowerShell setup
  helper checks Python 3.12+ and warns about Node 24; release, receipt and
  SBOM scripts handle truncated responses, byte-order marks and malformed
  inventory lines; ignore and line-ending rules cover agent scratch, the
  generated `build_info.json`, the Dockerfile and Windows scripts.

## Mobile and accessibility — merged 2026-10-14 (#79–#88), deployed in v0.3.0

UI changes from the 2026-10-13 review (Package 5), stacked on the
public-hygiene branch. Deployed with v0.3.0 on 2026-10-14.

- Phones: the header keeps a "READ ONLY" label and a one-line **Pause refresh**
  button; tabs use short labels (Counties, Sources) so all four are visible at
  375 px (the last runs under a 16 px edge fade), with scroll snapping on
  narrower screens; nothing scrolls sideways at 320–1280 px (the counties page
  previously did at 320 px).
- Keyboard: **Skip to content** is the first Tab stop on public and private
  pages and moves focus into the content; maps start with **Skip county map**,
  shown beside the map when focused; map focus and selection use two-tone
  outlines that stay visible on every fill; both layouts respect reduced motion
  and leave room for the sticky header when jumping to content. (The reusable
  county-profile dialog's focus trap now covers every control, though no
  current production page uses that dialog.)
- Percentage maps use a brighter sequential palette (1.6–2:1 between
  neighbouring bins, up from 1.2–1.8) and a hatched **No data** fill instead of
  a near-black colour.
- Tables get captions and region labels from their section heading, with row
  headers scoped as rows; small text, placeholders, inline links and private
  muted text meet contrast and size guidance.
- axe-core reports no violations on the public overview, counties, county,
  and MN GAC pages or the private overview, counties, and MN GAC pages, at
  320–1280 px (synthetic data), and none of them scrolls sideways.

## Public-repository hygiene — merged 2026-10-14 (#79–#88), deployed in v0.3.0

Documentation and test changes from the 2026-10-13 review (Package 4),
stacked on the public-accuracy branch. No application behavior changes.

- Deployment identifiers (GCP project ID/number, service-account email,
  buckets, Cloud Run URLs, user-profile paths) were replaced with placeholders
  such as `<project-id>`; a test now fails if those shapes reappear.
- Dated notes, reviews, release records and superseded plans moved to
  `docs/archive/`, with every link rewritten; the documentation index lists
  them all. Status sections from v0.2.2 back moved to the archived October
  2026 status log, so this file holds current and in-review state only.
- README, release policy and the parcel-access audit no longer state stale
  versions or counts; configuration documents the publisher and public-server
  variables; validation instructions include `scripts`, the status-sync
  check and Node.js, and CI now fails (not skips) the JavaScript tests if
  Node is missing.
- Repository screenshots will be refreshed after the next release so they
  show the released UI.

## Public-accuracy fixes — merged 2026-10-14 (#79–#88), deployed in v0.3.0

Source-only changes from the 2026-10-13 review (Package 3), stacked on the
shared-state guards branch. Deployed with v0.3.0 on 2026-10-14.

- County acquisition and catalog-refresh dates show the correct calendar day
  (they previously displayed one day early in Central time).
- A county whose last result was healthy (or unknown) but whose check or worker
  report is older than the freshness window shows **Check overdue** instead of
  "Actively checked"; the counties card is now "Counties with a monitoring
  path" and states how many are overdue. AGENTS.md now defines "actively
  checked" as a monitoring path plus a recent check (owner decision).
- Cached county profiles and exports recompute freshness at least every ten
  minutes, so "current" becomes "overdue" even if publication stalls.
- The private statewide parcel field table has one cell per column again
  (it rendered 7 cells under 9 headers); a test checks table shapes on the MN
  GAC pages (all standards, both views) and the counties page.
- Wabasha (`mn-wabasha-parcels`) appears in the county parcel-quality charts.
- The mandatory-field gap list shows only fields with gaps; record counts use
  thousands separators; the overview card states the county overlap.
- County contacts fall back to the MnGeo directory when the county site lists
  no phone or email; the Fillmore "TBD" placeholder is gone.
- Exports: the GAC Detail "Population scanned" column reports the scan; Excel
  text cells no longer get a formula-guard apostrophe (CSV still does).
- Missing statistics show "—" instead of zero; publication status uses
  Central time.

## Shared-state guards — merged 2026-10-14 (#79–#88), deployed in v0.3.0

Source-only changes from the 2026-10-13 review (Package 2), stacked on the
provider-compliance branch. Deployed with v0.3.0 on 2026-10-14.

- A run that checks no sources is an error (exit 2): no state save, upload or
  aggregate merge. A full report covering under half of a worker's own
  sources (counting deliberately disabled or reassigned ones as covered)
  retires nothing unless `WATCHTOWER_ALLOW_INVENTORY_SHRINK=1` marks a
  one-time deliberate drain.
- Single-source reports no longer overwrite the worker's fleet-level health.
- Reports dated more than five minutes in the future are rejected by
  independent mergers (the offline `aggregate` command); readers flag
  `clock_skew`. A worker's own publish cannot detect its own clock skew.
- State and aggregate files are written atomically with fsync and keep the
  replaced file's permissions; an undecodable state file falls back to its
  backup, and an unreadable primary never overwrites a good backup.
- `cloud-job` refuses the placeholder example configuration, so the container
  default exits with an error (code 3 since the engine-hardening change)
  instead of silently checking nothing.
- GAC metric times and optional-metric diagnostics no longer register as
  dataset changes (expect one info-level "fingerprint changed" event per GAC
  source on the first run after upgrade); a failing optional
  parcel-ID null-count query no longer fails the whole source; the validation
  receipt reports a failed GAC check instead of crashing.

## Provider-compliance fixes — merged 2026-10-14 (#79–#88), deployed in v0.3.0

Source-only changes from the 2026-10-13 review (Package 1). Production remains
v0.2.3 until a separately approved release.

- `"enabled": false` sources are never polled (previously only the candidate
  manifest honored it).
- HTTP 429 now stops every request to the host that returned it (including a
  `metadata_url` host) for the rest of the run and persists a private per-host
  backoff honoring `Retry-After` (60 s–7 days, default 1 h). Deferred sources
  keep their previous observation and `checked_at`; backoff timing and hosts
  stay out of worker reports, the aggregate, and public output.
- A check without `--execution-profile` or `WATCHTOWER_EXECUTION_PROFILE` no
  longer polls profile-assigned sources; only unassigned and `any` sources run.
- County hold-for-terms decisions come only from
  `minnesota_county_parcel_access.json` (11 counties); the hard-coded
  four-county override and the stale AGENTS.md list were removed.

Release note: any source already in the aggregate that is now `"enabled": false`
will be retired from the aggregate (and the public dashboard) by the next full
report from its worker, consistent with the candidate manifest. Re-enabling it
restores it on the following report.

## GIS Data Watchtower v0.2.3 — deployed and verified, 2026-10-13

The user-approved branding PR #77 merged at `f95d9315510497ae25cfd058f9a175b240b6debd`.
Both public and private Cloud Run dashboard services now serve v0.2.3 at 100%
traffic: public `00019-4zl` and private `00026-6gg`. The public header now
shows the supplied dark-background Watchtower logo beside the title, and both
packaged favicons use the supplied blue-background artwork. Responsive styling
and static-export links are covered by regression tests.

All seven GitHub checks passed, Cloud Build `78969f3e-021f-41f6-8704-8c7133f21e3a`
passed all six steps, and live Overview, Counties, MN GAC, and health checks
returned HTTP 200. The deployed logo and both favicon assets matched packaged
bytes. Exports retained 35 sources, 87 counties, 350 parcel-source rows, and
12 workbook sheets. Private anonymous access still redirects to Google sign-in.
The verified private wrapper, IAM, ingress, non-image runtime configuration,
provider and publisher job images, and both schedules remain unchanged.
Earlier v0.2.2 service revisions are retained for rollback. See the
[full v0.2.3 release record](docs/release-v0.2.3.md).

## Earlier status

Dated sections from v0.2.2 back to the first deployments are in the
[October 2026 status log](docs/archive/status-log-2026-10.md); older engineering,
release and review records are indexed in the [documentation index](docs/README.md).
