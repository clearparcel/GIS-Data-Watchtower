# Configuration reference

Last reviewed: **2026-10-11**

Start from `config/example_sources.json`. The public example is deliberately provider-neutral.

## Core top-level keys

| Key | Purpose | Default |
| --- | --- | --- |
| `timeout_seconds` | Overall wall-clock budget for one provider HTTP request, including redirects/fallback | `20` |
| `retries` | Provider-aware source retry count | `1` |
| `retry_delay_seconds` | Delay between retryable source attempts | `1` |
| `state_file` | Current saved state | required by normal checks |
| `history_file` | Bounded JSONL history | required by normal checks |
| `alerts_file` | Structured alert output | optional |
| `alerts_text_file` | Human-readable alert output | optional |
| `history_max_mb` | Rotate history when this approximate size is reached | `10` |
| `run_lock_stale_seconds` | Legacy compatibility key; ignored by process-owned locks. Process termination releases the lock (on Windows, possibly a moment later; a new check waits up to five seconds for it before reporting that another check is running). Age never transfers ownership. | `7200` |
| `sources` | Source definitions | `[]` |

The supported history size key is `history_max_mb`. Older experimental keys such as `history_max_lines` and `history_max_bytes` are not supported.

Curl treats each requested URL literally, including braces and brackets in the
path. This applies to both curl-preferred requests and fallback requests.

Automatic whole-source retries stop after HTTP 401, 403, 404, or 410, as well as
the separate HTTP 429 stop/backoff signal. If a curl transfer is interrupted
after the provider returns 429 headers, Watchtower still honors the host-wide
stop and the provider's `Retry-After`. Changing transport does not turn these
responses into retryable failures. Transient failures, including timeouts and
HTTP 5xx, retain the configured bounded retry behavior. This does not change the
normal daily schedule or authorize another provider request.

Cloud jobs persist both `history.jsonl` and its one retained rotated file,
`history.jsonl.1`, using independent conditional object writes. The history is
bounded to those two generations. Each run's per-source summary records
`status`, `checked_at` (the provider-check time; a deferred source keeps its
previous check time), `rate_limited` and `deferred`, along with timing, counts
and changes. Rows written before this was added (November 2026) lack the
last three fields; readers return them as `null`. The PowerShell helper installs editable and
GCS dependencies under `constraints.txt`; update that lock deliberately when
refreshing the supported runtime set.

The repository example configuration is available to source and container
users. A wheel installation without that repository tree must pass `--config`
or set `CLEARPARCEL_WATCHTOWER_CONFIG`; the CLI reports this requirement before
it attempts a check.

## Dashboard and aggregate keys

| Key | Purpose | Default |
| --- | --- | --- |
| `aggregate_state_file` | Prefer a unified hybrid aggregate for dashboard/status reads | unset |
| `aggregate_object` | Shared object name to publish profiled worker results | unset |
| `worker_stale_minutes` | Worker freshness threshold | `1560` |
| `source_stale_minutes` | Source freshness threshold | `1560` |
| `dashboard_refresh_cooldown_seconds` | Minimum interval between built-in manual refresh actions | `300` |
| `dashboard_execution_profile` | Built-in dashboard refresh profile (`cloud` or `local`); required when sources have profile assignments. `WATCHTOWER_EXECUTION_PROFILE` overrides this value. Invalid values fail startup. | unset |
| `dashboard_request_timeout_seconds` | Built-in dashboard socket timeout | `10` |
| `dashboard_max_connections` | Built-in dashboard concurrent handler bound | `32` |
| `public_dashboard.internet_exposure` | Marks a deployment as Internet-exposed; authentication is then required | `false` |

The dashboard API always serves a **sanitized state representation**. There is no `raw_state_api` switch.

## Common source keys

Every source normally defines:

- `id` — unique across the whole registry, compared case-insensitively, including disabled sources and sources assigned to other execution profiles. A missing, blank or duplicate ID fails the run (exit 3) before any provider request, dispatch-slot claim or state write.
- `name`, `url`, and `adapter` (or legacy `kind`) — required non-blank strings on every source that is not `"enabled": false`. A runnable entry missing one fails the whole run the same way, before any request; a disabled entry may keep only its `id`.
- `name`
- `provider`
- `category`
- `kind` (or `adapter`)
- `url`

Optional common controls include:

- `enabled`: set `false` to park a source. A disabled source is never polled,
  is excluded from candidate manifests, and is reported in the run's
  `skipped_sources` with reason `disabled`. Defaults to enabled. When present it
  must be a JSON boolean; a string such as `"false"`, a number or `null` is
  rejected by the registry check, and is never read as enabled.
- `timeout_seconds`
- `retries`
- `prefer_curl`
- `expected_update_days`: how often the publisher is expected to update this
  source's data, in whole days (1–3650). Overrides the learned or default
  interval; see [data freshness](#data-freshness).
- `expected_layer_name`: for an ArcGIS layer source, the layer name the URL
  should return (compared without regard to case or surrounding space). If the
  provider renumbers layers inside a service, the layer definition names a
  different dataset; the source then fails with a "layer name mismatch" error
  before any count or completeness query. MnGeo swapped `plan_parcels_open`
  layers 0 and 1 in November 2026, so set this on statewide parcel sources.
- `execution_profiles`: for example `["cloud"]`, `["local"]`, or `["any"]`.
  A worker polls an assigned source only when it declares a matching profile
  through `--execution-profile` or `WATCHTOWER_EXECUTION_PROFILE` (the
  command-line flag wins). Without a declared profile, only unassigned legacy
  sources and `["any"]` sources run; other assigned sources are skipped with
  reason `execution-profile-unresolved`.
- `thresholds`: change-detection settings. `schema_change_severity` (default
  `warn`) and `extent_change_severity` (default `info`) accept `info`, `warn`
  or `error`; any other value stops the run before a request. A change at
  `error` fails the source, its alert and the CLI exit status.
  `feature_count_change_percent` turns a count change of at least that percent
  into a warning. A failed check keeps the last usable observation as a private
  `comparison_baseline`, so the first successful check after an outage still
  reports schema and count changes against it (`previous_observed_at` names
  that observation). A partial observation, such as a service listing whose
  parcel layer could not be read, or an HTTP 429 that carries the previous
  values for display, replaces only the fields it measured: the others keep
  their last valid value and observation time (`field_observed_at`), and a
  later change to them names that earlier observation. Tracked values are kept
  key by key, so a value missing from one check is still compared when it
  returns. A check that did not read the parcel layer reports no parcel-schema
  change. A service check with
  `discover_parcel_layer` also compares the selected parcel layer's own schema
  (`parcel_schema`).

The `arcgis_county_catalog` adapter (MnGeo's county catalog) reads one result
page. If the provider flags that page with `exceededTransferLimit`, the source
fails for that run without a retry or further pages, and the last complete
county records are kept (`catalog_retained`). A page whose county count differs
from `expected_count` is rejected the same way: the complete records and their
observation time are kept, and a first catalog that is short is unavailable.
The Minnesota catalog (`mn-parcel-county-catalog`, or any catalog with
`county_membership: "minnesota"`) must also name each Minnesota county exactly
once: an unrecognized, duplicated or missing county is rejected the same way,
even when the total matches and whether or not `expected_count` is set. Each
raw row is checked before it is keyed, and a recognized alias (such as
`Saint Louis`) is stored under the canonical county name the dashboard reads. Other catalogs keep only the count rule. An ArcGIS duplicate-ID summary
whose group query is flagged the same way is reported with
`duplicate_scan_capped: true`, so its totals are lower bounds. A statistics,
duplicate-ID or geometry-sample reply without a valid `features` array (or a
duplicate group without its count, a duplicate group smaller than two, or a
statistics group without its county attribute) is malformed rather than an
empty result:
the measurement is marked unavailable and the previous completeness values are
kept, never reported as zero. It also accepts:

- `item_metadata`: `true` reads the county's own ArcGIS item metadata record
  for each catalog county whose `data_url` links a hub or opendata dataset
  page on an arcgis.com host (generic `?id=` item links are ignored because
  they may name a web app rather than the data layer), from
  `https://www.arcgis.com/sharing/rest/content/items/<id>/info/metadata/metadata.xml`.
  Each item is read once per run. The publication, revision, content and
  metadata dates (FGDC or ArcGIS format) are stored as `item_metadata` on the
  county's catalog record and shown separately from MnGeo's acquisition date.
  Hold-for-terms counties are never read (`held`). A failed read marks the
  county `unavailable` and keeps the last good dates (`retained`, for at most
  30 days and never for a held county) without failing the catalog source. A host under an HTTP 429 backoff is not
  contacted (`deferred`); a new 429 stops the run's metadata reads, persists
  that host's backoff and keeps the catalog observation. XML declaring a DTD
  or entity is refused. The metadata never changes the catalog or observation
  hashes, and only typed dates and the read status reach the public snapshot.
  Off by default.
- `item_metadata_max_items` (default 100, at most 200),
  `item_metadata_budget_seconds` (default 90, at most 300) and
  `item_metadata_timeout_seconds` (default 10, never above the source timeout)
  bound the reads; counties past a bound are marked `skipped`.

## Run-safety environment variables

State, backup, alert, and local aggregate files are replaced atomically and keep
the permissions of the file they replace. A file created for the first time is
owner-only (0600 on POSIX); grant read access explicitly (permissions or ACLs)
if a dashboard or publisher runs as a different user. A state file that is valid
JSON but not a state object (for example a list or `null` root, or non-object
`sources` or `rate_limits`) is treated like an unreadable one: the reader falls
back to a backup with the same minimum shape, and a save never rotates such a
primary over the existing `.bak`.

| Variable | Effect |
| --- | --- |
| `WATCHTOWER_ALLOW_INVENTORY_SHRINK=1` | Marks the run's fleet report as a deliberate inventory drain so it may retire most or all of the worker's sources. Without it, an empty run is an error and a report covering under half of the worker's sources retires nothing. |
| `WATCHTOWER_ALLOW_EXAMPLE_CONFIG=1` | Lets `cloud-job` run against a configuration whose sources all use reserved example hosts. For synthetic tests only. |
| `WATCHTOWER_RUN_RECEIPTS=1` | After each `cloud-job` run, appends a private execution receipt (exit code, start/end, minimized original worker report) to `runs/receipts.json` in the job's storage. Off by default; never changes the exit code. See [alert routing](alert-routing.md). |
| `WATCHTOWER_MIN_DISPATCH_HOURS` | Minimum hours (1–168) between provider-polling runs of one execution profile. When set, `cloud-job`, `check` and the private dashboard's refresh claim a slot in the private `runs/dispatch-guard-<profile>.json` object (compare-and-swap) before any provider request, and a run that starts sooner than the minimum after the previous run of that profile is refused with exit 4. `--override-min-interval REASON` runs anyway and records the reason in the guard history (the reason is not logged). Off when unset. See [provider-run spacing](#provider-run-spacing). |
| `WATCHTOWER_DISPATCH_TOLERANCE_MINUTES` | Start-delay tolerance for the spacing guard, 0–30 minutes (default 10). It absorbs scheduler jitter and container cold starts so the 05:00 America/Chicago run on the spring daylight-saving change, exactly 23 elapsed hours after the previous run, is not skipped. The effective floor is the minimum less this tolerance. |
| `WATCHTOWER_ALERT_DELIVERY_CONFIG` | Also supplies routing for `watchtower alert-test`. Private JSON (`{"delivery": {...}, "routing": {...}}`, from Secret Manager) for the alert stage that runs after a receipt is recorded. Requires `WATCHTOWER_RUN_RECEIPTS=1`; `delivery.enabled` still defaults to false. |

## Provider rate limits (HTTP 429)

A 429 response is a stop signal for the provider's **host**, not only for the
source that received it. Watchtower:

1. stops retrying that source immediately (no fallback transport) and keeps its
   last good observation alongside the error, so change detection survives the
   backoff;
2. backs off the host that actually returned the 429 (which can be a source's
   `metadata_url` host rather than its main URL) and makes no further requests
   to it for the rest of the run. Every source configured to contact that host
   is recorded with `"deferred": {"reason": "provider-rate-limit"}`, its previous
   observation (including `checked_at`) retained so provider-check freshness
   does not advance without a real check, and status `warn` (or `error` if the
   last real result was an error);
3. persists a per-host `not_before` time in the worker's private `state.json`
   (`rate_limits`) and skips the host on later runs until that time passes.
   The backoff is written to `state.json` as soon as the 429 arrives, before
   any other source runs, so a run that later fails or is interrupted still
   leaves it on disk. That checkpoint keeps the previous observations; this
   run's observations are saved only when the run completes. If the backoff
   cannot be written, the run stops instead of polling further. A cloud job
   whose run fails uploads that checkpoint to its state object with the same
   version precondition as a normal upload. A cloud job also writes each
   backoff, as soon as it arrives, to a private `rate-limit-embargo.json`
   object beside `state.json` (version-conditional, merged with backoffs other
   jobs recorded; the longer or operator-held backoff wins). Every cloud job
   folds that object into its state before any request, so a container killed
   outright before its state upload still leaves the embargo behind. If the
   embargo cannot be written, or exists but cannot be read, the job stops
   instead of polling. To clear an operator hold (`hold_until_cleared`) on a
   cloud worker, remove the host from both `state.json` and
   `rate-limit-embargo.json`. A stored entry whose `not_before` cannot be read
   (missing, naive or malformed) never releases its host: it is treated as an
   operator hold marked `"invalid_backoff": true` until an operator repairs or
   clears it. Merged backoffs compare deadlines as UTC instants, whatever
   offset they were written with.

Numeric dispatch options (`timeout_seconds` and `retries` on any source, and
the top-level `timeout_seconds`, `retries`, `retry_delay_seconds`, and
`rate_limit_default_backoff_seconds`) are validated with the registry before
any request, so a malformed later entry can no longer abort a run after an
earlier host has signaled a 429. Values must be finite and not negative, and
`retry_delay_seconds` is at most 3600. The registry check also requires
`execution_profiles`, when present, to be a list of exact names (`cloud`,
`local`, `any`), and accepts `expected_layer_name` only on `arcgis_layer`
sources and on `arcgis_service` sources with `discover_parcel_layer`, which read
the selected layer's definition. Legacy adapter aliases such as
`arcgis-feature-layer` are judged by their canonical adapter. The numeric
change thresholds `feature_count_change_percent` and `extent_shift_percent`
must be finite, nonnegative numbers; `extent_shift_percent` cannot be `null`
(omit it for the 0.5 default). Options that add provider requests (`count`,
`discover_parcel_layer`, `parcel_quality`, `geometry_sample`, `item_metadata`,
`prefer_curl`) must be JSON booleans when set, so a string such as `"false"`
can never turn a request on.

`not_before` honors `Retry-After` (delta-seconds of any length, any number of
leading zeros allowed, or HTTP-date) in full, with a
60-second minimum and a one-year maximum (an effectively indefinite hold); a
requested backoff is never shortened. Backoffs longer than a week are marked
`"operator_review": true` in the private `rate_limits` entry so an operator can
confirm the provider's intent. A request at or beyond the maximum is also
marked `"hold_until_cleared": true` and is never resumed automatically.
Clearing either early is a deliberate, manual change to private state. When the header is absent or unparseable the
top-level `rate_limit_default_backoff_seconds` applies (default `3600`).
During a run, redirects to a host under backoff are refused before any
lookup or request, whichever source would follow them; that source stops at
once, without retries or a fallback transport.
Backoff timing and hostnames are private worker state; they are not included
in worker reports, the shared aggregate, or the public projection. Runs with
`--no-save` do not write state and therefore do not record a backoff; avoid
repeating them against a host that has just returned 429.

ArcGIS layer checks may use `count`, `expected_geometry`, `expected_wkid`, `required_fields`, `parcel_quality`, `geometry_sample`, and `geometry_sample_size`.

The geometry sample's `geometry_sample_multipart` and
`geometry_sample_multipart_percent` count sampled shapes with **more than one
ring**. A polygon with one interior hole counts, the same as a polygon with two
separate parts, because rings alone do not say which is which. The dashboard
labels the measure "Shapes with multiple parts or holes". The names are kept
for compatibility with saved state and the public projection.
A layer that reports no spatial reference while `expected_wkid` is set is a
warning (`quality_warnings`), not a pass; a different WKID is an error. A field
completeness measure whose missing count exceeds the total is reported as
unavailable with `inconsistent_counts: true` and its raw counts, not as 0%.

Minnesota GAC completeness is implemented by a shared standards engine. New
sources use `gac_completeness` with `standard` set to `parcel`, `address`, or
`road`. Existing parcel deployments using `mngac_completeness` remain supported
for backward compatibility.

```json
"gac_completeness": {
  "standard": "address",
  "timeout_seconds": 90,
  "batch_size": 12,
  "population_scope": "mandatory",
  "metadata_url": "https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mngeo/loc_addresses_open/FeatureServer/1"
}
```

Each setting must be `true` (default settings), `false`, or a settings object;
other types (for example the string `"false"`) are refused before any request.
An empty object is off. Recognized fields inside the object are checked before
any request too: `standard` must be a supported standard (`gac_completeness`
only), `timeout_seconds` and `batch_size` whole numbers of at least 1,
`metadata_url`, `county_name_field` and `county_code_field` text, and
`population_scope` / `text_population_mode` one of their documented values.

Parcel retains `CO_NAME` / `CO_CODE`. Address defaults to canonicalized
`CO_NAME` grouping. In the PI-20 candidate, Road requires `CO_NAME_L` and
`CO_NAME_R` and groups by their raw pair; each distinct canonical county gets
one association, while statewide record and populated-cell counts remain unique.
Road county-code grouping and alternate single-side name fields are not accepted.
Address/Road county-code fields remain schema-checked but are not used for
grouping because code anomalies can split one named county into multiple
provider statistics groups. Other grouping fields may be overridden only when a
deployment has an evidence-backed compatible schema.

For Address and Road, `population_scope` defaults to `mandatory`: every
standard field is schema-checked, but routine population statistics are
calculated only for Mandatory fields. `population_scope: "all"` is supported
for deliberate deeper validation but is materially heavier and should not be
enabled at routine production cadence without provider-specific validation.
`text_population_mode` defaults to `nonblank`, using
`COUNT(NULLIF(field,''))` so NULL and empty-string text values are unpopulated.
A faster `non_null` mode exists for provider-specific diagnostics but may count
empty strings as populated and is not the validated routine default.

The source must expose the configured county field, an object-id field, and GAC
field names. Standard fields are split into bounded grouped-statistics requests.
Any response marked `exceededTransferLimit` or any mismatch in county groups
or record counts between field batches fails the configured quality check; it
does not publish statewide percentages from partial results. A failed configured
GAC check marks the source `warn` and retains the last successful GAC observation
with its own `observed_at` time.
`batch_size` is capped at 20, but **12 is the validated routine default**;
full live scans with 20-field batches produced ArcGIS 503 wait-timeouts.
Address and Road metadata may additionally report NG911 participation, GAC
public-data opt-in, and latest submission time. See
[`gac-standards.md`](gac-standards.md) for the complete methodology and
[`mngac-completeness.md`](mngac-completeness.md) for the parcel-specific
historical methodology.

Adapter-specific keys include `expected_layers` for WMS, `expected_feature_types`/`version` for WFS, `query`/`expected_columns`/`tracked_values` for Soil Data Access, and `expected_content_type` for `http_file`. WMS and WFS GetCapabilities replies must be a capabilities document: an OGC `ServiceExceptionReport`/`ExceptionReport` (even with HTTP 200) or any other XML root is recorded as a source error, and a capabilities document with no named layers or feature types is a warning. WMS layers are the `Name` children of `Layer` elements; the service name is not counted. The `http_file` adapter performs a HEAD-only check and tracks ETag, Last-Modified, Content-Length, and content type without downloading the file body.

## Public PostHog analytics

Browser analytics are **disabled unless** both the Watchtower project token and
the explicit IP-discard confirmation are configured. The intended deployment
uses a dedicated Watchtower PostHog project rather than sharing unrelated
application analytics.

- `WATCHTOWER_POSTHOG_PROJECT_TOKEN` — browser-safe PostHog project token.
- `WATCHTOWER_POSTHOG_HOST` — HTTPS ingestion origin; defaults to
  `https://us.i.posthog.com`.
- `WATCHTOWER_POSTHOG_SCRIPT_URL` — optional explicit HTTPS
  `.../array.js` loader URL for a compatible PostHog deployment.
- `WATCHTOWER_POSTHOG_IP_DISCARD_CONFIRMED=true` — required activation gate;
  set it only after the dedicated PostHog project's **Discard client IP data**
  setting has been enabled and verified.

A token alone does not activate analytics. Watchtower requires both the project
token and the explicit IP-discard confirmation.

When enabled, Watchtower deliberately configures explicit custom events only:
autocapture, automatic pageviews/pageleaves, exception capture, Session Replay
and feature-flag requests are disabled. Browser persistence is memory-only,
person profiles are identified-only, Watchtower never calls `identify()`, and a
pre-send filter removes automatic URL/referrer properties.

Client IP discard is controlled by the PostHog organization/project setting,
not by the JavaScript SDK. Do not activate Watchtower analytics until its
dedicated project has **Discard client IP data** enabled. The public CSP adds
only the configured PostHog script and ingestion origins, and only while the
token is configured.

## Content Security Policy

Both dashboards send a Content-Security-Policy whose `script-src` lists
`'self'` plus the SHA-256 hash of each inline script that Watchtower's
templates wrote (`clearparcel/datawatch/csp.py`). It never includes
`'unsafe-inline'`. Templates open their scripts with `csp.SCRIPT_TAG`, which
carries a marker attribute whose name is random per process. Before a response
is sent, `secure_html()` hashes only the marked scripts and removes the
marker, so a `<script>` that reached the page through data is not hashed and
does not run. The pages use no inline event-handler attributes, so injected
handlers are blocked too. New inline scripts must use `SCRIPT_TAG`, and
`tests/test_csp.py` checks every rendered page. Hashes come from the response
body, so cached pages and 304 revalidation keep working. The policy also sets
`object-src 'none'`, `base-uri 'none'`, `frame-ancestors 'none'` and
`form-action 'self'`. Inline styles still use `'unsafe-inline'`.

## Dependency and build reproducibility

`constraints.txt` pins the resolved Python runtime dependency set. Docker builds
use that constraint file and pin the Python base image by OCI digest. CI runs a
pinned dependency vulnerability audit, CodeQL analysis, and a Trivy scan that
fails on fixable High/Critical container findings. The container lane also
generates CycloneDX SBOM and build-provenance JSON files and uploads them with
the built image ID as a workflow artifact. The provenance record (schema v2)
names that value `image_config_digest`: Docker's image ID is the digest of the
image configuration, not the registry manifest digest a deployment references.
When a release image has been pushed, pass its manifest digest with
`--registry-manifest-digest` so the record carries both. Schema v1 called the
configuration digest `image_digest`.

The lock and base-image digest are deliberate release inputs. Refresh them in a
reviewed dependency-update change rather than allowing an ordinary rebuild to
silently select different Python packages or a different base image.
Dependabot proposes monthly updates for GitHub Actions, Python packages and the
Docker base image; the Dockerfile is the only place the base-image digest is
written (CI reads it from there for the provenance record). Every workflow
action is pinned to a full commit SHA, and a test enforces that.

Container builds with `WATCHTOWER_BUILD_ENVIRONMENT=preview` or `production`
fail unless `WATCHTOWER_BUILD_REVISION` is the full source commit SHA, so a
deployable image always carries its provenance. Development builds may omit it.
The OS `curl` package (the fallback transport) comes from the pinned base
image's Debian release and is not version-pinned separately, because Debian
removes superseded package versions from its archive; Trivy fails CI on fixable
High/Critical findings instead.

CI runs on pushes to `main`, on every pull request (whatever its base branch),
and on manual dispatch. A newer push to a pull request cancels the older run.
CodeQL runs for branches in this repository; pull requests from forks get a
read-only token, so they skip the CodeQL upload but still run tests and the
dependency audit.

## Path environment overrides

- `CLEARPARCEL_WATCHTOWER_ROOT`
- `CLEARPARCEL_WATCHTOWER_STATE_FILE`
- `CLEARPARCEL_WATCHTOWER_HISTORY_FILE`
- `CLEARPARCEL_WATCHTOWER_ALERTS_FILE`
- `CLEARPARCEL_WATCHTOWER_ALERTS_TEXT_FILE`
- `CLEARPARCEL_WATCHTOWER_AGGREGATE_STATE_FILE`
- `CLEARPARCEL_WATCHTOWER_CONFIG`

Relative configured paths are resolved from the Watchtower root.

## Dashboard authentication

- `CLEARPARCEL_WATCHTOWER_DASHBOARD_USER`
- `CLEARPARCEL_WATCHTOWER_DASHBOARD_PASSWORD`

A wildcard/public bind fails closed without a password. For Internet exposure, place the service behind TLS and a trusted authentication/reverse-proxy layer.

## Storage and hybrid execution

- `WATCHTOWER_STORAGE=local|gcs`
- `WATCHTOWER_STORAGE_ROOT`
- `WATCHTOWER_GCS_BUCKET`
- `WATCHTOWER_GCS_PREFIX`
- `WATCHTOWER_WORKDIR` (optional). Each `cloud-job` run uses its own
  temporary directory, removed when the run ends. When this is set, that
  directory is created inside it, so overlapping runs never share downloaded
  files; when unset, it is created in the system temporary directory.
- `WATCHTOWER_EXECUTION_PROFILE`
- `WATCHTOWER_AGGREGATE_OBJECT`
- `WATCHTOWER_COUNTY_MONITORING_BUCKET` or `WATCHTOWER_COUNTY_MONITORING_ROOT`
  (optional provider worker input for the county editor's private enrollment
  object; configure only one). See [county source monitoring](county-source-monitoring.md)
  for the required object-scoped permission and separate public/private boundaries.

GCS support requires the `gcs` package extra.

Local storage treats object names (for example `WATCHTOWER_AGGREGATE_OBJECT`)
as GCS-style keys under `WATCHTOWER_STORAGE_ROOT`: relative, `/`-separated,
with no absolute, drive, UNC, backslash, `.` or `..` segments. A name that
would resolve outside the root, including through a symlink or junction, is
rejected before any read or write.

Every shared object write is version-conditional (`upload_if_version`); the
storage backends deliberately have no unconditional upload. A GCS read that
races a writer backs off briefly (with jitter) before retrying, up to three
attempts.

## Exit codes

`check`, `status` and `cloud-job` exit with:

| Code | Meaning |
| --- | --- |
| 0 | Every checked source is OK. |
| 1 | At least one warning (an expected non-zero exit for scheduled runs). `status` also exits 1 when there is no state file yet; its JSON then has `"uninitialized": true` and `"overall": "unknown"`. |
| 2 | A source reported an error, or the run checked no sources (`scope.type=empty`). |
| 3 | Watchtower itself failed: bad configuration, a storage conflict, a refused aggregate merge or an unexpected exception. |
| 4 | The run was refused by the minimum provider-run spacing (`WATCHTOWER_MIN_DISPATCH_HOURS`) before any provider request. No report or run receipt is written. An invalid guard setting or unreadable guard record exits 3. |

Command-line usage errors (an unknown option or an invalid `--worker`) are
rejected by the argument parser with its conventional exit code 2 before any
work starts. A run that would publish to the shared aggregate must use the
`cloud` or `local` execution profile; any other profile (including `any`) is
refused with exit 3 before any provider request.

Keep the Cloud Run Job at `--max-retries=0` so a non-zero exit never repeats
provider requests.

### Provider-run spacing

`WATCHTOWER_MIN_DISPATCH_HOURS` makes the minimum spacing between
provider-polling runs a technical control rather than a procedure. Every
`cloud-job` and `check` run (including `check --source` and `--no-save`) and
every private-dashboard refresh claims the slot before polling, so a
scheduled run, a manual execution and a single-source recheck all count
toward the same spacing. A `check` whose filter and profile select no source
makes no request and claims no slot; it exits 2 with `scope.type=empty` (CLI
JSON keeps that scope and adds `source_filter`). Likewise, a `cloud-job` whose
worker profile has no eligible source (every source disabled or assigned to
another profile, including a deliberate inventory drain) claims no slot. The claim is a version-conditional write: of two runs
started together, only one proceeds. Slots are kept per execution profile
(`cloud`, `local`), because hybrid workers poll different sources while
sharing one storage backend. While the guard is on, a run that declares no
profile or `any` is refused (exit 4), because it can poll sources shared with
every worker. A run with its own separate storage has its own guard.

A refused run exits 4 and logs one `watchtower_dispatch_refused` line; a
`cloud-job` that cannot poll (for example a placeholder configuration) is
refused before it claims a slot. An override (`--override-min-interval "reason"`) is recorded with the run in
`runs/dispatch-guard.json` (the newest 60 runs are kept, with each run's hours
since the previous one) so cadence reviews can see it. A stored previous run
more than two minutes in the future refuses runs (exit 4), and an unreadable
guard record stops them (exit 3), until an operator reviews it.

## Data freshness

Check freshness asks whether Watchtower checked a source recently (the 26-hour
`source_stale_minutes` window). **Data freshness** asks whether the publisher
changed its data recently, and is always shown separately.

- **Publisher time.** Taken from what a check already observes: ArcGIS
  `editingInfo.lastEditDate`, then an HTTP `Last-Modified` header, then (for
  the MnGeo county catalog) the newest county acquisition time. ArcGIS epoch
  milliseconds and ISO timestamps preserve the same UTC instant. Date-only ISO
  values start at midnight UTC. County views display the UTC calendar date. Each run's
  history records it per source as `data_updated_at`. When the latest check
  observed no time (for example, because it failed), the newest time in the
  source's history within the one-day future tolerance is used.
- **Expected interval.** A source's optional `expected_update_days` (whole days,
  1–3650; anything else fails registry validation) wins. Otherwise, once its
  history holds at least three distinct publisher times within the same
  future tolerance, the interval is the
  median gap between them plus 50%. Otherwise it is 90 days. The dashboard and
  the weekly digest both learn from the same window (the newest 1,000 history
  rows per source).
- **States.** `current`, `stale` (older than the expected interval) or `unknown`
  (no publisher time, or one more than a day in the future). Unknown is never
  shown as current.

The private overview's **Data freshness** card counts the three states, and each
source page shows the publisher time, age, expected interval and where that
interval came from. Stale data is not an outage: it never becomes an active
alert.

### Weekly digest

`watchtower --config <registry> weekly-digest` reads the private aggregate
(`WATCHTOWER_AGGREGATE_OBJECT`, default `aggregate-state.json`) and the worker
history from the configured storage, and writes one structured log line,
`watchtower_weekly_digest` (severity `NOTICE`). It sends no provider requests and
does not take a provider-run slot. The line carries:

- `message`: the subject, for example
  `Watchtower weekly digest 2026-W46: 2 stale, 1 unknown` (ISO week in Central
  time), ending with `, N overdue` when checks are overdue and
  `, N terms follow-up(s) overdue` when terms follow-ups are;
- `body`: plain text under 900 characters. It always starts with the summary
  lines (data freshness counts, overdue checks and, when the CRM link is
  configured, provider-terms follow-ups), then lists terms follow-ups that are
  overdue, due this week or unanswered for 14+ days, stale sources oldest
  first, sources with no publisher time, and workers and sources past the
  check window. A source counts as overdue when its own check or its assigned
  worker's report is stale, and an assigned worker with no report on record is
  listed as overdue ("no report on record"). Each list is cut after eight entries with "and N more",
  and cut further if the body would exceed the limit;
- `counts`: the current, stale and unknown totals.

The aggregate must have `counts`, `sources` and `workers` objects (an
intentionally empty fleet keeps that shape). An empty or malformed object
stops the command with exit 3 and logs no digest, instead of a routine
"0 stale" notice.

The digest reads only the history in the configured storage, so a local-only
source (whose history stays on the local worker) learns no interval there; it
uses its `expected_update_days` or the 90-day default.

Provider-terms follow-ups come from one read of the CRM's read-only terms
status (see [Provider terms](#provider-terms)) when the digest job has the CRM
credential; without it the terms lines are left out, and if the CRM cannot be
read the digest still sends with a "CRM not reachable" line.

The rendered `weekly-digest` alert policy (see
`scripts/render_alert_policies.py`) matches that line on the digest job and
emails the subject and body to the alert channel. The digest job defaults to
the provider job; pass `--digest-job` when a dedicated job runs it. A dedicated
Cloud Run job with fixed `weekly-digest` arguments (same image, configuration
and storage settings as the provider job, no provider settings needed) is
preferred: its scheduler needs only permission to run that job, not to
override a job's arguments. The schedule and the policy are deployment changes
made separately from this repository.

## Hosted private dashboard

`watchtower private-dashboard` serves the private dashboard on Cloud Run behind
Identity-Aware Proxy. It replaces the earlier out-of-repo hosted wrapper and uses
the same server, routes, security headers and Content Security Policy as
`watchtower dashboard`, with these differences:

- **Read-only.** No "Check now" form, and every POST returns 405; it never
  contacts a provider.
- **Synced state.** It copies the unified aggregate and the cloud worker's
  `history.jsonl` (and its rotated `history.jsonl.1`) from Watchtower storage on
  request and in the background, at most once per sync interval, including
  after a failed read, and keeps the last good copy if a read fails. A local
  worker's history is not in storage, so history statistics for local-only
  sources stay empty in the hosted view. The first sync must
  succeed or the server does not start.
- **Upstream authentication.** IAP on the Cloud Run service authenticates every
  request, so the server binds all interfaces without Basic auth. This trust is
  accepted only inside a Cloud Run service (`K_SERVICE` set); anywhere else the
  usual password rule applies. Trusting a frontend also requires read-only mode.
  The application does not itself verify that IAP is enabled, so deploy the
  service only with IAP on.

| Variable | Purpose | Default |
| --- | --- | --- |
| `WATCHTOWER_GCS_BUCKET` | Bucket holding the aggregate and history (required) | — |
| `WATCHTOWER_GCS_PREFIX` | Object prefix in that bucket | empty |
| `WATCHTOWER_AGGREGATE_OBJECT` | Aggregate object name | `aggregate-state.json` |
| `WATCHTOWER_CONFIG` | Mounted source registry | `/secrets/data_sources.json` |
| `WATCHTOWER_COUNTY_PUBLIC_BUCKET` | Read the published county directory for the private dashboard. A failed refresh shows a warning and makes `/healthz` return 503 until recovery. | unset (packaged research) |
| `WATCHTOWER_COUNTY_ADMIN_URL` | HTTPS county editor URL; adds a link to private desktop/mobile navigation. The editor keeps its own authentication. | unset (link hidden) |
| `WATCHTOWER_PRIVATE_SYNC_SECONDS` | Minimum seconds between storage reads | `30` (5–3600) |
| `PORT` | Listen port (set by Cloud Run) | `8080` |

Run it from the standard Watchtower image with the argument
`private-dashboard`; no separate dashboard image or wrapper file is needed. The
service's identity needs only read access to the bucket and the registry secret
(and the CRM terms secret below, when the Provider terms view is on).

### Provider terms

The private dashboard's **Provider terms** view (`/terms`) and the weekly
digest show where each county and state agency stands on data-use terms, read
from the private CRM's `GET /api/terms/status`
([#185](https://github.com/clearparcel/GIS-Data-Watchtower/issues/185)). The
CRM owns those records; Watchtower only reads them and never changes a
monitoring decision from them.

- **Credential.** A Cloudflare Access service token used only for this route
  (the CRM refuses it everywhere else) and separate from any CI credential. The
  secret lives in Secret Manager and reaches the service and the digest job as
  an environment variable; it is never in the repository or the registry.
- **What crosses over.** Each provider row is reduced to an allow-list: name,
  type, CRM record link, stage, purposes, follow-up date, outcome, stop flag,
  decision and inquiry dates, gate-change link, and the last email and reply
  times. No email text, subjects, addresses, contact names or notes.
- **Cached.** The dashboard reads the CRM in the background, at most every 15
  minutes, never on a page request. The last good copy is kept for the life of
  the serving instance and shown with its age while the CRM is unreachable; a
  new instance that starts while the CRM is down says it has no copy yet until
  its first successful read. The rest of the dashboard is unaffected either way.
- **View.** Overdue follow-ups first (by the US Central calendar date), then
  the soonest follow-up, then the longest wait for a reply; each provider
  links to its CRM record. Archived providers with a stop request stay counted.

| Variable | Purpose | Default |
| --- | --- | --- |
| `WATCHTOWER_CRM_TERMS_URL` | The CRM's terms status URL (HTTPS only; deployment configuration) | — (view off) |
| `WATCHTOWER_CRM_ACCESS_CLIENT_ID` | Access service-token client ID | — (view off) |
| `WATCHTOWER_CRM_ACCESS_CLIENT_SECRET` | Access service-token secret, from Secret Manager | — (view off) |

All three must be set; record links are kept only when they point at the same
CRM as the terms URL.

## Public publisher and public server

The sanitized publisher (`watchtower public-publish`) reads the private
aggregate, projects it through the public allowlist, validates it, and
publishes it to public storage with compare-and-swap protection against
rollback; it never contacts GIS providers.

| Variable | Purpose | Default |
| --- | --- | --- |
| `WATCHTOWER_PUBLIC_SOURCE_BUCKET` | Bucket holding the private aggregate (required) | — |
| `WATCHTOWER_PUBLIC_SOURCE_PREFIX` | Object prefix in the source bucket | empty |
| `WATCHTOWER_PUBLIC_SOURCE_OBJECT` | Private aggregate object name | `aggregate-state.json` |
| `WATCHTOWER_PUBLIC_DEST_BUCKET` | Bucket that receives the sanitized snapshot (required) | — |
| `WATCHTOWER_PUBLIC_DEST_PREFIX` | Object prefix in the destination bucket | empty |
| `WATCHTOWER_PUBLIC_DEST_OBJECT` | Sanitized snapshot object name | `aggregate-state.json` |
| `WATCHTOWER_PUBLIC_PUBLISH_WORKDIR` | Parent of the unique temporary directory each publication uses | `/tmp/watchtower-public-publish` |
| `WATCHTOWER_PROVIDER_WATCHDOG` | `0` turns off the provider-run watchdog | on |
| `WATCHTOWER_WATCHDOG_WORKERS` | Comma-separated workers the watchdog expects to report | every current worker in the aggregate, plus every non-retired worker a source is assigned to |
| `WATCHTOWER_WORKER_STALE_MINUTES` | Watchdog staleness window | `1560` |

Before sanitizing, the publisher's provider-run watchdog logs one `ERROR`
line (`watchtower_provider_run_overdue`) per expected worker whose last
report is older than the staleness window, missing, unreadable, or ahead of
the clock, so a log-based alert can report "no provider run in 26 hours". It never changes the publication result. See
[provider-run alerting](provider-run-alerting-proposal.md).

The anonymous public server (`watchtower public-dashboard`) reads the sanitized
snapshot through the ordinary storage settings (`WATCHTOWER_STORAGE`,
`WATCHTOWER_AGGREGATE_OBJECT`, GCS bucket/prefix) and also reads:

| Variable | Purpose | Default (bounds) |
| --- | --- | --- |
| `WATCHTOWER_PUBLIC_WORKDIR` | Local cache directory for the downloaded snapshot | `/tmp/watchtower-public` |
| `WATCHTOWER_PUBLIC_REFRESH_SECONDS` | How often the server re-downloads the snapshot | `30` (5–300) |
| `WATCHTOWER_PUBLIC_MAX_PUBLICATION_AGE_SECONDS` | Age after which publication reporting shows "Overdue" and `/healthz` returns 503 | `1800` (60–86400) |
| `WATCHTOWER_PUBLIC_MAX_CONNECTIONS` | Concurrent request handler bound | `64` (1–256) |
| `WATCHTOWER_PUBLIC_REQUEST_TIMEOUT_SECONDS` | See [network hardening](#network-hardening) | `10` (2–60) |

Values are clamped to the bounds shown. A non-integer value for the refresh,
connection, or publication-age setting stops the server at startup; only the
request timeout falls back to its default.

## Network hardening

- `WATCHTOWER_MAX_RESPONSE_BYTES` — response budget; 16 MiB default, hard-capped at 128 MiB.
- `WATCHTOWER_MAX_REDIRECTS` — bounded redirect count. Keep at the default unless redirects are operationally required.
- `WATCHTOWER_REDIRECT_ALLOW_HOSTS` — comma-separated explicit host allowlist for any redirected host that would otherwise be rejected, including private same-host hops.
- `WATCHTOWER_PUBLIC_REQUEST_TIMEOUT_SECONDS` — anonymous public server idle socket timeout and absolute accepted-connection socket deadline; 10 seconds default, bounded to 2–60; malformed values use the default.

Enabled redirects bind urllib/curl connections to captured validated addresses and preserve Host/TLS hostname checks. Effective proxies reject redirected requests before dispatch because the proxy cannot enforce the binding. Initial operator URLs/proxy use remain supported; non-allowlisted redirect destinations must resolve exclusively public. Since v0.5.1, editor-enrolled sources additionally require exclusively public addresses on initial requests, count requests and redirects, regardless of the redirect allowlist; enrolled requests reject effective proxies and retain their validated addresses across fallback. See [county source monitoring](county-source-monitoring.md#public-destination-checks-v051). All curl requests ignore local curl configuration (`--disable` first); curlrc options are unsupported, including automatic redirect/TLS overrides. Initial environment proxy behavior for operator-configured sources remains supported. Provider request deadlines also bound DNS caller waits; native DNS calls may continue in up to eight daemon workers, retaining capacity until completion. Resolver saturation fails closed. An observed final HTTP 429 stops remaining optional checks and retries for that source even when curl reports a failed/truncated/oversized transfer or a timeout with a usable final 429 marker.

Redirects from HTTPS to plain HTTP are always refused, including for
allowlisted hosts. `NaN`, `Infinity` and out-of-range numbers in provider
JSON (and in older state files) are read as missing values (`null`), and state
is always written as standard JSON. Provider field names are used in
ArcGIS `where`/`having` clauses only when they are plain identifiers
(`[A-Za-z_][A-Za-z0-9_]*`). The curl fallback is bounded by the response
budget (`--max-filesize` plus a size check before reading), `--max-time` and
the request's shared deadline; Watchtower adds no extra retry layer on top of
the per-source `retries` setting.

Do not use the redirect allowlist to bypass provider access controls or to authorize cloud metadata, loopback, link-local, private, or other privileged endpoints without a deliberate network-boundary review.

## Static county parcel-source inventory

`clearparcel/datawatch/minnesota_county_parcel_access.json` uses schema v3 and
requires exactly the 87 canonical Minnesota county names in
`minnesota_counties.json`. Sparse schema v2 research fixtures remain supported.
Legacy `research_complete` describes county-direct access review only; overall
profile completion additionally requires reviews of all four inventory categories.

Every county preserves its direct-access classification, fee, terms, evidence
and review log, and adds `comments` and `source_inventory`. The inventory keys
are `mngac_public_parcels`, `mngeo_public_repository`, `county_arcgis_rest` and
`county_download`. These categories are independent: REST evidence does not
establish a download product or distinct MnGeo repository membership. Each
category contains `review_status` (`pending`, `reviewed`, `not-found`, `blocked`),
`availability` (`yes`, `no`, `unknown`), `review_date`, `finding`, `evidence` and
`sources`. Evidence references are URL strings present in the county's existing
`evidence` array. A reviewed absence requires a review date, factual finding
and official evidence references. Positive sources can be preserved while the
broader category review remains pending.

Each source contains `inventory_id`, `name`, `authority`, `dataset_type`,
`layer_id` (nullable), `approved_public_links` (`{label, href}` objects),
`review_date`, `monitoring_decision` and `evidence` references. Optional
`geometry_type` and `file_type` retain evidenced stable product facts. Geometry uses
recognized ArcGIS geometry names; file type is a validated MIME scalar for an
explicitly offered file. Both may be omitted or null. File Geodatabase/Shapefile
advertisement alone does not establish a MIME type or archive contents. Safe live
metadata takes precedence, with validated evidence used only when it lacks a value.
Profile interfaces remain unchanged (`geometry_type` and `file.type`). Optional
`monitored_source_id` joins an already monitored aggregate source; discovery
never activates monitoring. Approved links pass the shared offline
`safe_public_url` check, which rejects credentials, private/local hosts and
sensitive query parameters. Static category and source fields are allowlisted:
live counts, health, headers, provider edit/check/success dates, fingerprints and
worker telemetry belong in aggregate state.

Repository acquisition/refresh dates require a safe, exact catalog `data_url`
match to an evidence-backed approved product reference (a dataset/item, selected
REST layer or offered archive), unique among that county's repository products.
When `layer_id` is present, the exact reference must select that same REST layer
or carry the matching dataset layer suffix. Unqualified maps/items, service roots
and archives cannot identify a selected county subdataset. Generic county/Hub/search
links and ambiguous shared references cannot join dates.
Unmatched repository dates remain null; county contribution dates for the observed
statewide source retain their separate county-catalog association. Catalog checks,
health and counts never become repository dataset observations.

Migration retains all 35 existing direct-access findings and four terms holds.
The other 52 counties are seeded using existing official county contact URLs,
with pending reviews and unknown availability. Their legacy statewide coverage
`available` and `verified_date` are nullable in v3 to represent missing research
honestly. Historical statewide findings remain separate from current observed
membership. Public classification is `OPEN` for verified free machine-readable
access, `FEE BASED` for county-direct dataset fees, and `AMBIGUOUS` for incomplete
or viewer-only findings; free statewide access does not override a direct fee.

## Observation and dashboard contracts

- Each source's `checked_at` (and `provenance.observed_at`) is when that
  source's check began; the run's `generated_at` is when the run began.
- An enabled county-direct parcel source (one with a `county_slug` and a
  `Parcels` category) for a county whose `monitoring.decision` is
  `hold-for-terms` in `minnesota_county_parcel_access.json` is never polled,
  on any host; the run reports it under `skipped_sources` as `hold-for-terms`.
  The MnGeo catalog still skips ArcGIS Online item metadata for those held
  counties only. The same record may include outreach fields `contacted_date`,
  `reply`, `scope` (`none`, `details-and-count`, or `full`), and
  `stop_requested`. With no affirmative permission, a `not-assessed` parcel
  source is skipped as `awaiting-permission` only when its URL is a server the
  county operates. That gate does not cover MnGeo (`gisdata.mn.gov`), the
  Geospatial Commons, or ArcGIS Online item metadata. `stop_requested` skips
  the county's own server and a direct query of the county's ArcGIS Online
  hosted feature or map service (`services.arcgis.com` or `servicesN.arcgis.com`).
  `details-and-count` keeps service metadata and a record count on those same
  hosts and turns off parcel-quality, geometry-sample, GAC completeness, and
  owner, address, and duplicate-ID queries. Under `details-and-count`, only
  adapters that reduce to metadata, capabilities, a file header or a count
  (`arcgis_layer`, `arcgis_service`, `arcgis_image`, `wms`, `wfs`,
  `http_file`) are dispatched on those hosts; any other adapter, such as
  `arcgis_county_catalog`, is skipped as `awaiting-permission` before any
  request. A `declined` reply counts as `scope: none` even when no scope is
  recorded. A permitted scope does not override
  `hold-for-terms`. The data file is read on every run. Public pages say when
  a county-server check is paused or awaiting permission; that state is not
  shown as a failed check.
  A separately assessed `candidate-low-frequency` source may instead set
  `check_scope: "details-and-count"` without claiming a county reply of
  `permitted`. This applies the same metadata/count limit to a county-operated
  server. It does not activate a source, approve a provider schedule, or replace
  the private registry and release checks.
- A run whose source filter matches nothing is an empty run (exit 2), and the
  shared aggregate refuses any report with no source observations except an
  explicit fleet drain. A fleet report whose inventory shrink is refused
  keeps the worker's fleet-level health from its last complete report and
  cannot take sources over from another worker.
- `last_available_at` is the source's own check time.
- Aggregate source records carry `last_success_at` (last check with status
  `ok`) and `last_available_at` (last check where the provider answered,
  status `ok` or `warn`; rate-limit deferrals do not count).
- A GAC quality observation reports `observation_status` `none` when the
  schema was checked but no field population was scanned.
- The public state lists only the `cloud` and `local` workers; other worker
  names are dropped, since they may be host names. `aggregate --worker`
  accepts only those two.
- The public server answers `HEAD` with the same status and headers as `GET`.

Catalog retention timestamps/flags, public GAC observation time, compact read-only summary and revision-bound county routes, and private worker identity/receipt semantics are documented in [October 7 remediation](archive/watchtower-remediation-2026-10-07.md). These additions do not change provider cadence or execution-profile assignments.

### Dashboard authentication in v0.5.1

Password-free access is limited to loopback. Private IPv4, IPv6 ULA/link-local,
public and wildcard binds require `CLEARPARCEL_WATCHTOWER_DASHBOARD_PASSWORD`.
Use TLS at the reverse proxy when sending Basic authentication over a network.
The read-only Cloud Run IAP frontend retains its separate trust boundary.
A password-free loopback dashboard also requires exactly one `Host` header naming
`127.0.0.1`, `localhost`, `[::1]` or the bound loopback address with the served
port; any other or duplicate `Host` receives HTTP 421 before any page, so a
DNS-rebound hostname cannot read it. Password-protected binds and the IAP
frontend are unchanged.
