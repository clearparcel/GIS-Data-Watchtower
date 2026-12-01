# GIS Data Watchtower v0.6.4 - edge migration release candidate

Status: proposed, not merged, tagged, or deployed. The current supported and deployed release remains v0.6.3. This candidate prepares backward-compatible hosting changes in [PR #294](https://github.com/clearparcel/GIS-Data-Watchtower/pull/294); the experimental gateway is not authorized as the production route.

## Intended changes

- Add the equivalent read-only /api/health route for direct-host compatibility; retain /healthz.
- Preserve existing public page, download and publication behavior behind the optional authenticated-origin gateway.
- Keep public storage read-only and isolated from private operational routes, provider polling and scheduling.
- Preserve current authentication checks, public indexing policy, and bounded global admission controls.
- Update release records to match the already-published v0.6.3 security release.
- Add optional fixed-label admission and public response monitoring, with sampled pre-admission denials and corrected concurrent duplicate-rotation classification. Add a local read-only evaluator and synthetic notification rehearsal. Add a bounded read-only collection preview and separate durable SQLite test outbox. The direct-token collector is a retained experiment; the preferred keyless analytics adapter has been proven in private staging and ported into this branch with an isolated report transport candidate. Synthetic log-to-email handoff and native metric submission passed. Hosted integration and native metric incident lifecycle remain open.

## Candidate acceptance and release gates

The [hosted acceptance checkpoint](ai/handoffs/2026-11-30-keyless-report-hosted-acceptance.md) records passing CI at the earlier published head, successful isolated token issuance, the hosted framing failure and its locally verified, independently reviewed correction. CI run 1115 passed at `4ea5932`; subsequent hosted negative-access cases passed but legitimate requests returned 401. Local Workerd reproduced unsupported redirect mode error. Corrected runtime `b78be4b` passed local Workerd signing-key retrieval, local regression and focused independent review. CI run 1116 passed; subsequent hosted authentication and both replay checks passed, but query read-time validation detected receiver clock lag. Local corrected runtime `696e709` preserves strict validation with a single bounded receive-time hold and passed regression and focused independent review. CI 1117 and focused strict hosted report acceptance passed at `d6b805f`; cumulative request budget 28/28 exhausted. The [collector acceptance plan](ai/handoffs/2026-11-30-cloud-run-collector-acceptance-plan.md) records local packaging and synthetic loopback validation; hosted collector and metric delivery remain separate gates. The [November 30 continuation handoff](ai/handoffs/2026-11-30-keyless-edge-monitoring.md) is the current acceptance matrix. Scoped gateway, Wrangler bundle, native Analytics SQL binding, six-signal evaluator integration, metric submission and synthetic log-to-email handoff passed. The keyless adapter and managed transport are locally tested staging-only candidate code. Independent review of the original transport and its four remediation categories is complete; the corrected implementation `b225d56` has no confirmed blocking findings (17 packets, including two findings refuted by direct runtime tests). Fresh remote CI and hosted transport acceptance remain open. See the [remediation review handoff](ai/handoffs/2026-11-30-keyless-report-review-remediation.md). See the [implementation handoff](ai/handoffs/2026-11-30-keyless-report-implementation.md). Native metric incident opening/recovery/absence, authenticated report transport, full private navigation/downloads and production acceptance are still open. An earlier gateway implementation head had eight passing CI checks; the corrected report-transport candidate and updated PR head need fresh checks. Small isolated latency samples and cost estimates are not sustained-load or verified savings evidence.

- [ ] Review the exact versioned candidate diff and run its full CI matrix.
- [ ] Recheck live semantic version and verify the version preflight before the coordinated rollout.
- [ ] Build immutable images from clean committed source with explicit build identity; enforce applicable vulnerability and staging checks.
- [ ] Integrate and review the approved keyless monitoring report path; independently accept native metric incident opening/recovery and heartbeat absence.
- [ ] Verify production-specific origin isolation, signed refresh, monitoring, public and authenticated private route/download acceptance, and rollback readiness.
- [ ] Obtain explicit cutover approval; observe performance, availability and incremental costs. Preserve existing networking for rollback.
- [ ] Record actual deployed source, verification scope and date; tag and publish per the release policy. Separately approve any later retirement.

No provider or publisher schedule changes, data writes, IAM changes or infrastructure retirement are authorized by these candidate notes.
