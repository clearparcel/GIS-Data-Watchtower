# Hosted collector setup and diagnostic job memory checkpoint — December 1, 2026

**Hosted collector not accepted; production NO-GO.** CI 1122 passed all seven jobs on documentation-only head `f3828a4c57c05b2d1b7688ed13b1cdeeeb0a3514`. The accepted runtime and signed Distroless image are unchanged.

## Verified setup

- Verified authoritative workstation, clean checkout, prior receipts, retained successful native scan and exact accepted Linux/amd64 digest. Native scan has 35 occurrences, three HIGH and zero CRITICAL by effective severity, and 14 HIGH and one CRITICAL by original source severity. Reconciled both classifications; no fixable HIGH/CRITICAL by either. Resumed harness enforces both severity fields. No image rebuild, new paid scan type, new API, production registry or persistent credentials. Existing successful native scan reused, exact manifest upload verified, native gate passed.
- Renewed read-only IAM preflight inspected 19 existing service-account policies and the two previously verified external federated bindings. Three new temporary identities and exact scoped roles verified, no project grants or user-managed keys.
- Prepared bounded Logging correction passed hosted exact-name absence search across five pages. Exact synthetic-job view with resource-label filter and dedicated runtime grant created and read back; positive and decoy synthetic log records written. Runtime effective view access and independent observation acceptance remain untested.
- Isolated report and synthetic health Workers deployed using Wrangler. Temporary collector deployed with platform IAM required, dedicated caller invoker, exact image, inactive and MONITOR_WRITE=false, min zero, max one, concurrency one. Checked deployed configuration and IAM policy. No collector or report request sent.

## Diagnostic job blocker

After the propagation interval, the one-time diagnostic Cloud Run job creation was rejected before execution. The private orchestration receipt initially recorded a generic CLI failure. Independently retrieved local Google Cloud CLI diagnostic confirmed HTTP 400 INVALID_ARGUMENT: total memory below 512 Mi is not supported with Gen 2 execution environment and always allocated CPU. The diagnostic job specified 256Mi. This is a private harness resource-sizing error, not a collector code failure or an effective IAM verdict.

Prepared a separate private correction: diagnostic task memory 512Mi rather than 256Mi, with explicit post-create CPU and memory verification. Offline comparison of exact original and corrected generated manifests confirmed that only the memory field changes. Probe code, image, identity, CPU (1), one task, parallelism one, zero retries and 120-second task deadline remain unchanged. No change to collector service resources or application code. The corrected harness remains deliberately unpinned and unexecuted until a deliberate continuation and fresh CI. Do not automatically retry the failed cloud execution.

## Cleanup and budgets

The recorded 13 cleanup checks passed: collector service and scoped invoker grant, rejected probe job absence, both Workers, exact log view and grant, synthetic log records (complete two-page absence query), all three identities and scoped grants, temporary artifact repository, production baseline and project IAM, local registry tag, Docker Desktop stopped. Production fingerprints matched before and after. Worker absence was verified; actual Durable Object namespace removal is not independently verified, including older attempts. Do not treat Worker deletion alone as namespace evidence. Actual billing remains unverified.

0/9 newly authorized combined collector/report requests consumed; no provider polling, authoritative schedule, metric write, notification or production modification. This cloud stage including cleanup lasted 424 seconds; cumulative cloud time approximately 1,188 seconds (19m48s) within the two-hour authorized window. The cumulative planning reserve remains $0.818172 (two possible $0.26 scan charges, nominal prior review $0.148172, $0.15 other resources reserve); Google documents same-digest scan deduplication after initial successful scan. Do not infer actual billed charges or approve extra spend.

Next: verify fresh CI and exact private prepared correction, retained native scan and cumulative time/cost limits, then reproduce scoped temporary setup and run the corrected one-time runtime IAM and observation probe. Verify effective positive and negative permission scope and independent observations, complete bounded no-write hosted collector acceptance only if all gates pass, then verify cleanup and production baseline. No repeated unchanged application reviews, no production or retirement authorization. Current owner-approved CCE revision remains unverified.

References: [Artifact Analysis severity](https://docs.cloud.google.com/artifact-analysis/docs/severity-levels), [automatic scan pricing](https://cloud.google.com/artifact-analysis/pricing), [Cloud Run job memory](https://docs.cloud.google.com/run/docs/configuring/jobs/memory-limits), [Logging pagination](https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/entries/list).
