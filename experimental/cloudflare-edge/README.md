# Experimental Cloudflare public edge — not production ready

The existing public Cloud Run application remains the source of truth. This experiment preserves the dynamic public routes, snapshot exports, CSP and freshness behavior rather than duplicating the dashboard in JavaScript or writing hundreds of R2 files on every publication.

## Current status - November 30, 2026

Read the [current continuation handoff](../../docs/ai/handoffs/2026-11-30-keyless-edge-monitoring.md) first. It supersedes outstanding-gate wording in dated historical acceptance sections below. The preferred analytics transport is a separate private Worker with the native Analytics SQL binding, successfully tested in an isolated hosted environment. The adapter and managed metric transport have been ported into the staging-only [report transport candidate](REPORT-TRANSPORT.md). Independent review and hosted acceptance remain open; this is not a production feature. The existing direct-credential collector and SQLite outbox below remain experimental. Log-to-email handoff and native metric write/readback passed; native metric incident lifecycle, authenticated report transport and private dashboard acceptance remain open. Production cutover and retirement are not authorized.

## Trust model

- A dedicated service account receives only Cloud Run Invoker on the isolated public canary; never on the private dashboard or other services. No service account key or broad project role.
- A dedicated Cloud Scheduler job obtains a Google-signed short-lived ID token and sends it over HTTPS to the experimental Worker's refresh path. The audience is the exact isolated Cloud Run origin, not a general Google Cloud access token.
- The Worker verifies the Google signature, fixed issuer, exact audience and immutable subject, optional email, and strict time bounds using Google's fixed JWKS endpoint. No claim values or tokens appear in logs. The Durable Object stores only the current short-lived origin identity with an expiry alarm; it has no Internet-accessible read route. A stale credential cannot be used after expiry; do not treat the alarm alone as a revocation control.
- The public edge accepts only GET/HEAD for the explicit public route set, forwards no caller credentials or cookies, follows no redirects, and preserves approved response headers. It never accesses private GIS data, never performs provider polling, never modifies snapshots, and never accepts arbitrary upstream URLs.
- Hashed brand assets retain the origin cache policy on successful and 304 responses. Dynamic routes and asset errors use no-store.
- Separate rate-limit bindings protect the refresh endpoint and public paths. Workers rate-limit counters are approximate and location-specific; compare the existing Cloud Armor behavior, evaluate abuse and cost ceilings, and add stronger global protection if needed before cutover.
- Credential-bearing request logging must remain off. Fixed diagnostic labels may be enabled only during isolated acceptance. Review Cloudflare platform and Durable Object retention/backup behavior before production.

## Local validation

Run `node --test experimental/cloudflare-edge/worker.test.mjs` (Node 24 or a compatible release; no npm dependencies). Tests use locally generated synthetic signing keys and fixture identities. They do not establish live Google or Cloudflare interoperability.

## Deployment boundaries

Use a separate Worker and a new SQLite Durable Object class. Set ORIGIN to the exact HTTPS canary run.app origin, INVOKER_SUB to the dedicated service account immutable numeric ID and INVOKER_EMAIL to its address. Bind IDENTITY to OriginIdentity, PUBLIC_LIMIT to the existing public request threshold, and REFRESH_LIMIT to a tighter test threshold. No production hostnames, account IDs, credentials, or deployment configuration belong in this public repository.

Before exposing real public traffic:
1. Verify the isolated refresh returns 204 and that repeated scheduled rotation succeeds.
2. Verify unauthenticated, expired, wrong audience, wrong subject, tampered and replayed older tokens cannot activate or roll back the stored identity; verify alarms/expiry and revocation.
3. Verify direct anonymous Cloud Run access is denied, and anonymous public edge access preserves pages, county navigation, source detail, dynamic summary/revision conflict semantics, GAC filters, JSON/CSV/XLSX/PDF, brand asset caching and CSP.
4. Test load, cold starts, health endpoint (direct Cloud Run may reserve /healthz), failure behavior and total incremental Google/Cloudflare cost. Check query and response-header parity, cross-location rate limit behavior, and monitoring.
5. Separately test authenticated private dashboard rendering via direct IAP, exact authorization and links. Preserve the county administration/scanner boundary. Do not enable direct private access unless IAP and access policies have been independently verified.
6. Require a reversible migration plan, an accepted DNS cutover, and observation on both paths before removing any load balancer, Cloud Armor, IP or certificate. Preserve production publisher, provider polling, watchdog and scheduler settings.

## Acceptance status — isolated preview

The original live refresh returned HTTP 401 because Workers does not implement the Fetch API redirect mode "error". Manual redirects plus an exact 200 check preserve fail-closed key retrieval. Google signing-key response structure is also checked. No IAM permissions were expanded.

Cloud Run reserves some paths ending in z on its default hostname. The application now has an equivalent /api/health endpoint sharing the legacy /healthz handler. The Worker maps the public /healthz path to that alias and restores the existing load balancer's HSTS and Permissions-Policy headers.

Verified on an isolated preview only:

- Two Google Scheduler identity refreshes returned HTTP 204. The anonymous public edge could serve the protected public origin, while direct anonymous origin access returned 403.
- Twenty sampled routes matched the existing public deployment in HTTP status and response byte count, including county pages, GAC variants, state/summary, JSON, CSV, Excel, PDF, unknown county, obsolete revision and health. This is not byte-for-byte, browser-interaction or exhaustive route parity.
- Health returned 200 with a fresh publication and available county directory. The new alias has regression coverage for healthy and invalid snapshots.
- Missing refresh credentials returned 401; public POST returned 405. Security headers were observed on the preview.
- Thirteen Node tests and nine focused Python snapshot-validation tests passed. An additional local Python regression suite could not complete because an optional Google Cloud dependency was not installed; the full GitHub CI matrix is a separate release gate.
- The temporary refresh job was deleted, the public canary endpoint disabled, and temporary diagnostic logging disabled. Existing production and its schedules were verified unchanged. The preview image and isolated test resources are retained.

This draft remains unmerged. Complete CI, independent security review, credential-expiry and scheduled-rotation soak, rate-limit/cost verification, browser and content parity, direct IAP private dashboard acceptance, and rollback/cutover approval before retiring any production networking resources.

The alternative private R2 rendering prototype is viable for synthetic content but not full Watchtower parity. If this edge experiment fails subsequent acceptance, revisit publication of only changed content, accounting for R2 write operations and existing account-wide storage.

## Follow-up security review and release gates

The prior CI run reported a fixable high-severity Zstandard runtime vulnerability (CVE-2026-124851). The Dockerfile now requires the Debian fixed package or newer; the scan remains enforcing. A standalone remediation is tracked in #295 so routine security patching does not depend on this experimental edge.

The edge now performs a cheap unsigned-claims prefilter before entering the shared identity object, while retaining the full signature check inside that object. Cached and stored identities must match the configured origin audience and immutable subject. Authenticated origin fetches explicitly bypass Cloudflare caching. JavaScript regression tests run in CI and CodeQL includes JavaScript/TypeScript. The hardened implementation must be accepted live again; the earlier 20-route test was on the preceding implementation.

Remaining review conditions:

- Cloudflare SQLite Durable Object point-in-time recovery can retain historical state for 30 days. Short-lived bearer credentials may remain in that history after alarm deletion, although expired credentials must not authorize requests. Review namespace access and restore/revocation behavior. Remove obsolete external invoker grants.
- Per-IP Worker rate limits are approximate and location-specific. They do not bound aggregate spend or protect the shared refresh object against distributed abuse. Measure request/compute/storage costs and traffic distribution, define acceptable global origin capacity and cost ceilings, and validate overload behavior before any cutover.
- The private dashboard already uses service-level IAP; confirm inherited IAP/Cloud Run IAM permissions, then separately test a parallel default service URL while the existing load-balancer URL remains intact. A signed-in authorized user must verify rendering and key links; an unauthenticated request and forged identity headers must not yield private content. Do not proxy private content through the public Worker. Prefer a fixed redirect to the verified IAP-protected service if retaining the old bookmark, rather than forwarding private sessions through Cloudflare.
- Do not treat local automated tests or CodeQL as independent human security approval. Complete the full required CI matrix and independent review, and follow the repository versioned-release policy.
- Preserve existing production networking until the security patch is deployed and both replacement routes, monitoring, rollback, and observed reliability/cost acceptance pass.


## Optional aggregate monitoring (candidate, not live accepted)

Bind EDGE_DIAGNOSTICS to a separate Analytics Engine dataset for the new
public edge, in addition to the existing fixed-label REFRESH_DIAGNOSTICS
binding. Keep canary and production datasets distinct. These optional writes
are best-effort, not authorization, and never change an admission decision or
an HTTP response. Do not enable request/header logging, tail or logpush.

The new dataset has two fixed index categories:

| index1 | blob1 | double fields |
| --- | --- | --- |
| admission-v1 | reserved | weight, committed minute units, committed day units, UTC minute number, UTC day number |
| public-result-v1 | fixed outcome | application sample multiplier (1 or 32) |

Only after a successful durable reservation transaction does admission telemetry
record the weighted counters. A reservation can exist even if the origin call
fails or the caller disconnects. The durable counter, not analytics, enforces
the actual limits. Bucket numbers are the counter's UTC buckets, not the
event delivery timestamp. No extra durable state, public diagnostic endpoint,
identity data, fingerprints, IPs, URLs, queries, headers, response bodies or
raw errors are added. There is no change to admission or identity thresholds.

Response categories distinguish IP/global limits, missing admission,
origin authorization failure, redirected/failed origin calls, and upstream
HTTP classes including 304. A durable reservation can succeed but its internal
response can fail in transit, or its credential can become unusable before
the Worker consumes it. In that case the committed reservation remains in
admission telemetry while the Worker reports a sampled admission_unavailable
outcome. Do not expect the two event families to reconcile exactly. Eligible requests that obtain an admission produce
one result point; other eligible requests are sampled at 1/32, with multiplier
32. Unknown routes, invalid methods and requests without a client address
are excluded. A result point measures the response selected by the Worker,
not completion of the response stream at the client. Use independent HTTP
uptime probes and aggregate platform analytics for the full traffic picture.
Application sampling and platform sampling/loss mean a missing point does not
prove no failures. Sampling reduces additional telemetry costs but does not
provide a hard cost ceiling under distributed abuse.

Read-only Analytics Engine SQL examples (replace the illustrative dataset
identifiers with the separately approved deployment dataset names):

    SELECT double4, max(double2), sum(double1 * _sample_interval)
    FROM edge_dataset
    WHERE timestamp > NOW() - INTERVAL '1' HOUR
      AND index1 = 'admission-v1'
    GROUP BY double4 LIMIT 65

    SELECT double5, max(double3)
    FROM edge_dataset
    WHERE timestamp > NOW() - INTERVAL '2' DAY
      AND index1 = 'admission-v1'
    GROUP BY double5 LIMIT 4

    SELECT blob1, sum(double1 * _sample_interval) AS estimated_count
    FROM edge_dataset
    WHERE timestamp > NOW() - INTERVAL '15' MINUTE
      AND index1 = 'public-result-v1'
    GROUP BY blob1 LIMIT 16

    SELECT blob2, max(timestamp) AS last_seen,
           sum(_sample_interval) AS estimated_count
    FROM refresh_dataset
    WHERE timestamp > NOW() - INTERVAL '1' DAY
      AND index1 = 'refresh-v1' AND blob1 = 'object_rotation'
    GROUP BY blob2 ORDER BY last_seen DESC LIMIT 16

    SELECT blob2, max(timestamp) AS last_new_rotation
    FROM refresh_dataset
    WHERE timestamp > NOW() - INTERVAL '1' DAY
      AND index1 = 'refresh-v1' AND blob1 = 'object_rotation'
      AND blob2 = 'accepted'
    GROUP BY blob2 LIMIT 1

The minute and day queries intentionally use unaliased grouping columns and
no ORDER BY: that form was verified against isolated live Analytics Engine
data; the earlier aliased grouping/ordering form returned HTTP 422.
Read the minute number from double4, observed maximum from max(double2),
and estimated weight from sum(double1 * _sample_interval). Read the day
number from double5 and observed maximum from max(double3). Select the
intended UTC bucket in the monitoring consumer, not by result row order.
Treat a missing bucket, query failure, or an unexpectedly full result
limit as unknown; do not substitute a previous bucket or zero.

Use observed maximum counters as lower bounds, not estimated exact maxima;
compare only the currently configured UTC windows and ceilings. Initial
proposed warning levels are 80% of the selected production admission limits.
A sampled estimate does not establish saturation or a precise denial rate.
An absent or stale dataset is unknown, not zero. Account for ingestion lag and
validate the query syntax and sampling behavior against an isolated deployment.
Use the last, accepted-only query as the sole freshness input. The grouped
outcome query is for diagnosis, never the freshness clock. Zero returned rows
or an unavailable result mean no confirmed fresh rotation, not a healthy
deployment. A duplicate acknowledgement never resets that clock. Concurrent identical
verified candidates now report only one new rotation even when both receive
HTTP 204. Alert on missing new rotation after 40 minutes while the service
is expected to be active; separately inspect authoritative Scheduler
AttemptFinished results and independent health. Disabled canaries must not
generate renewal-staleness alerts. A query error or incomplete data must not
be interpreted as healthy. No automatic account-wide spending pause.

Before production: independently review this change, confirm live fixed-label
events and correct accounting on isolated signed refresh/admission, validate
alert delivery and ingestion delay, measure actual incremental telemetry
charges, and repeat applicable staging/CI checks. These examples are not
a deployed alerting system or a claim of live monitoring acceptance.


## Local alert evaluator and delivery rehearsal

The independent monitor module is a pure function over bounded, sanitized
evidence. It does not query cloud services, run GIS provider checks, send a
notification, choose a recipient, store state, or change any cloud setting.
The local preview command reads one JSON document on stdin (up to 256 KiB)
and emits fixed-label findings, proposed transitions, caller-owned state,
and a clearly labeled synthetic test digest on stdout. There is no send flag:

    node experimental/cloudflare-edge/monitor-preview.mjs < sanitized-observation.json

Input envelope:

- config: explicit UTC now, optional minuteLimit and dayLimit (defaults are
  proposed 300 and 25000, not deployed limits).
- snapshot.active: explicitly true only for an expected-active deployment.
  False suppresses every signal, retaining prior open notification state.
- snapshot.queries.minute/day/results/rotation: four independent objects
  containing ok, read_at (UTC time of the actual successful read), rows
  (returned group count) and data (the returned rows from the four queries
  above; rotation uses only the accepted-only query). A failed query must
  not be labeled successful. Numeric counter/group values must be numbers.
  Query collection must be scoped to the correct deployment and its dedicated
  datasets, using the documented fixed queries and bounded result limits.
- snapshot.scheduler: ok, read_at, data containing a bounded latest-attempt
  set for the exact configured refresh job (each finished_at in UTC, and
  http_status as a number). Normalize log timestamps to millisecond UTC
  precision; do not substitute 204 on missing or ambiguous status.
- snapshot.health: checked_at in UTC, HTTP status and body_ok boolean
  verified by the independent probe (expected healthy publication, freshness,
  directory availability and correct response schema).
- prior: optional map from fixed signal IDs to prior announced problem
  states returned by the preceding preview. This is not a durable ledger.

The proposed evaluator uses 80% warnings, observed-at-limit criticals, a
five-minute observation read freshness bound, two minutes of ingestion grace,
the latest five completed minute buckets, and current UTC day. A partial
minute window can establish a warning/critical from an observed lower bound,
but cannot establish below-threshold evidence. Missing data is unknown.
The scheduler's latest known 204 must be within 30 minutes; a 40-minute-old
new rotation is critical. Observed adverse response categories warn; absence
does not prove recovery. Unknown and disabled states never clear an incident;
only confirmed ok health, scheduler and rotation observations can propose
recovery. Counter/response warnings require separate operator reconciliation
or a reviewed authoritative recovery signal. The preview suppresses identical
consecutive problem states but is not crash-safe, distributed, or durable
notification deduplication. Never advance the delivery state merely because
a preview was rendered.

The tests rehearse synthetic failure/recovery delivery to an injected local
file receiver, including explicit confirmation, receipt validation and
unconfirmed outcome handling. No real email, provider or cloud transport
is included. Before activation, implement and review the least-privilege
query/health/scheduler collector and durable delivery adapter, verify real
alert routing and operator acknowledgment in separately approved test scope,
and tune thresholds, ingestion delay, escalation and reconciliation. Existing
provider alert ledger and schedules are untouched.


## Bounded collection and durable test outbox

The one-shot collector uses four previously validated Analytics Engine
queries, one exact-scope Google Cloud Logging entries:list request, and
one independent public HTTPS /healthz probe. The analytics and Logging
POSTs are read-only query APIs. The probe carries no credentials. Each
request rejects redirects, has a 12-second deadline covering headers and body consumption, and a 256 KiB response
bound. Failed or malformed evidence is unavailable, not zero. The Logging
adapter requires exact project, location, job ID, AttemptFinished type and
job resource name; rejects pagination/ambiguous HTTP evidence; and projects
only UTC completion timestamps and HTTP status. The health adapter verifies
publication timestamp, age, available directory and status. Configure the
publication age to match the reviewed origin. An explicitly inactive
deployment produces no requests at all.

The hosted keyless collector reads one exact observation object populated
by the authenticated Scheduler event receiver. Completion records can establish
the last observed HTTP outcome. A missing, rejected, or delayed completion can
leave the object unchanged. The hosted Scheduler finding stays unknown until
independent evidence covers the scheduled runs and bounds delivery lag. The
independent public health probe retains its own finding.

The local collection preview consumes a private JSON configuration on
stdin (64 KiB bound), and outputs only fixed-label findings, transitions
and a synthetic digest. It neither schedules nor sends anything:

    node experimental/cloudflare-edge/monitor-collect-preview.mjs < private-config.json

Configuration envelope: scope contains active (boolean), account (Cloudflare
account ID), edgeDataset and refreshDataset (distinct deployment datasets),
project, location, job (exact dedicated refresh job ID), healthUrl (exact
reviewed HTTPS /healthz URL), maxPublicationAgeSeconds. The outer document
may contain minuteLimit, dayLimit and prior as in the evaluator preview.
The operator must independently verify deployment identity, dataset
ownership, host and limits; syntactic validation alone cannot establish
correct ownership. Keep real configuration outside Git. Use only an
explicitly authorized Analytics Engine read credential in
WATCHTOWER_EDGE_CF_ANALYTICS_TOKEN and an authorized short-lived Logging
read access token in WATCHTOWER_EDGE_LOGGING_ACCESS_TOKEN, injected by an
approved runtime; do not put credentials into JSON, command arguments,
source, logs or persistent state. No credential discovery or renewal is
provided. Missing credentials return unknown for the corresponding reads.
The collector does not bypass platform permission checks. Direct Google
Logging and health reads passed in isolated tests. Direct Cloudflare token
authentication failed; the preferred separate native Analytics SQL binding
passed hosted staging instead. The direct-token preview is retained for
historical context, not the preferred unattended design. See the current
continuation handoff for integration gates.

The separate Node 24 SQLite TestLedger requires an explicit local .sqlite
file and immutable test-* scope, and does not open the existing provider
alert ledger. It atomically records monotonic observations, incident
transition state and queued fixed-label events. Same-time replays do not
enqueue again; older observations fail closed. A SQLite immediate
transaction claims one oldest queued batch at a time across connections.
No send is implicit. A confirmed test receiver handoff marks sent, not
operator-acknowledged. A failed/uncertain handoff becomes ambiguous; a
crash after claiming leaves sending. Both block further claims across
restarts until explicitly reconciled by an operator who has first
confirmed the sender stopped and checked the actual outcome. Confirmed
non-delivery is discarded, not automatically retried. Operator
acknowledgement requires a separate confirmed action. Inactive deployment
holds queued work. Batches older than 24 hours are held; an operator may explicitly discard a stale queued batch with discardStale after reconciliation, preserving its record. The test ledger
is bounded to 1000 batches, with explicit archive/reconciliation needed
before further use. Do not delete or replace a ledger to bypass a hold.

The local outbox is a test-only prototype, not the deployed durable
delivery service. Its explicit receiver is injected by tests; it has no
production email transport, external API write, service scheduler or
automatic recovery of abandoned claims. Do not use a shared/network
filesystem, concurrent operator reconciliation with a running sender,
or a production provider ledger. The test outbox preserves chronological
transitions; production stale-event supersession, escalation,
persistent storage and acknowledgement policy require separate review.
Before activation, integrate the approved private keyless report transport
and native managed incident path, verify actual issue and absence lifecycle
and operator acknowledgement, and measure operating cost. The isolated
log-to-email repeat test verified receipt; the local test ledger is not
production delivery. The existing provider alert framework, data, public
Worker and schedules are unchanged.
