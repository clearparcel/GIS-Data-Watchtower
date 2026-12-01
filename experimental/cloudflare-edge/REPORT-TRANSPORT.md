# Keyless edge report transport — isolated staging candidate

Status: implementation candidate; not deployed to production. Owner approved the
Google-side pull architecture and temporary isolated staging on November 30,
2026. Separate authorization remains required for production, DNS, production
schedules/alerts, the previously blocked incident lifecycle execution, merging,
and retirement. The existing gateway does not expose this report endpoint.

The Cloudflare report Worker is a separate entry point (`report-worker.mjs`).
It accepts only an empty authenticated POST /v1/report. It verifies Google's
RS256 signature, exact staging audience, configured immutable subject and verified
email, expiry and 120-second issuance age. A separate SQLite Durable Object
atomically consumes a five-minute UTC slot before the four fixed Analytics SQL
queries; no token or report is stored. Duplicate slots do not collect. The
native binding is account-scoped; dataset names are deployment configuration
and not caller input. A per-source rate-limit binding is required before
signature verification; this is not a global anonymous-traffic budget.

The Google-side code mints an identity token for a dedicated report-only service
account using runtime metadata credentials and the IAM Credentials API. The
collector's endpoint is configured exactly, HTTPS workers.dev only for isolated
staging. It validates a bounded projected response, schema, scope, slot,
timestamps, row limits and allowed fields. An otherwise valid report with a latest
timestamp at most 1,000 ms ahead of the receiver may be held once for 1,000 ms
only within the original deadline and slot. It then undergoes complete strict
validation against the actual local clock; no future timestamp tolerance or
clock adjustment, and no network retry. Invalid, excessively future, stale or
over-budget responses fail closed. No redirects or retries. Separate
Google Logging and health observations run concurrently. A log view scoped to
the exact refresh job is required; no project-wide log-read fallback. Failed
reports become unknown; a confirmed duplicate does not write a sample.

The collector uses the existing evaluator and bounded isolated metric transport.
It validates both collection branches and evaluator limits before obtaining runtime
credentials or issuing requests. It rejects expired or wrong-slot observations
before duplicate classification. It writes state/issue points before a separate
heartbeat, using canonical slot timestamps and no retries. Each metric request
gets a single positive remaining deadline budget at dispatch. Uncertain or
partial state writes do not produce a heartbeat. Inactive collection skips all
reads and writes. The Cloud Run handler requires the configured Scheduler job
and a valid, current UTC scheduled time (including calendar-date validation) in
addition to platform IAM; its process-local duplicate guard is not durable.
The evaluator rejects sparse findings and observation arrays rather than
interpreting missing entries as complete evidence.
Monitoring rejects older/equal point timestamps; ambiguous partial writes are
not assumed successful. The report Durable Object limits analytics, not Google
metric API calls. Native issue lifecycle/heartbeat absence is still unverified.

## Isolated deployment requirements

- Separate Worker script, analytics datasets, rate-limit binding, and SQLite
  Durable Object namespace. No gateway route or existing DNS change. Temporarily
  allow workers.dev only for the explicitly approved report endpoint; disable
  previews and request/response logging. Use fixed private binding identifiers.
- Separate Cloud Run service, request-based CPU, min 0, max 1, concurrency 1,
  IAM authentication required; POST /v1/collect only. No public invoker.
- Dedicated Scheduler caller with only service-level Run Invoker. Dedicated
  runtime with OpenID Token Creator on the specific report-caller account,
  scoped log-view access, and minimal metric time-series write permission.
  Report caller has no project permissions. No service-account keys, API tokens
  or secret copying. Verify effective grants; do not silently broaden.
- Configure MONITOR_ACTIVE, MONITOR_ENV=staging, MONITOR_WRITE, MONITOR_PROJECT,
  MONITOR_LOCATION, COLLECTION_JOB, REFRESH_JOB, LOG_VIEW, HEALTH_URL,
  HEALTH_MAX_AGE, REPORT_ENDPOINT, REPORT_CALLER_EMAIL, MINUTE_LIMIT, DAY_LIMIT.
  Keep actual values and deployment receipts private.
- Precreate only isolated metric descriptors under operator authority, if
  testing metric writes. No incident or notification policy activation in this
  transport acceptance. Use a bounded temporary Scheduler invocation or
  equivalent verified invocation with the exact isolated identity.
- Validate anonymous/wrong identity/wrong audience denial, valid report,
  replay, scope validation, timeouts, partial state write and independent
  observations. Confirm cleanup of all newly created resources. Never delete
  existing credentials, baseline canary, policies or schedules.

Cost target remains <= $5/month incremental combined replacement cost; this
candidate has no actual cost or production acceptance evidence. See the
November 30 continuation handoff for existing accepted results and gates.
