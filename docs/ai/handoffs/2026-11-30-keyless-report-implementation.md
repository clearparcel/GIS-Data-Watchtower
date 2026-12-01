# Watchtower keyless report transport implementation - November 30, 2026

**Latest checkpoint:** See the [hosted acceptance and HTTP framing correction record](2026-11-30-keyless-report-hosted-acceptance.md). The evidence below is historical where superseded.

**Superseding checkpoint (November 30 Central):** The initial reviewer-access blocker below was resolved; the original review and the independent review of four remediation categories are complete. See the [current remediation review handoff](2026-11-30-keyless-report-review-remediation.md) for verified results and remaining remote CI and hosted acceptance gates. Historical verification notes below are preserved for provenance.

**NO-GO for deployment or cutover.** Owner approved the isolated Google-side
pull design and temporary authenticated staging endpoint, not production,
DNS, merge, retirement, incident lifecycle execution, or notifications.

Base for this work: `63a85f32d91ba3ba3b81885fd86bf46dea398eb5` on draft
PR #294. Previous implementation review was at `ddc78dce88ff25032090fde1879a7a27de99903e`;
it does not cover these changes. Production remains v0.6.3. See the earlier
[handoff](2026-11-30-keyless-edge-monitoring.md) for scoped live acceptance.

## Implementation

Ported the existing native Analytics SQL adapter and managed metric mapper
and transport; synthetic fixtures only. Added staging-specific Google JWT
verification, five-minute durable report slot, bounded HTTP report client,
scoped Google Logging view reader, collector orchestration, canonical metric
timestamps and Cloud Run request handler. No arbitrary SQL, static API token,
service-account key, production metric write path or public gateway changes.
See [transport design and limits](../../../experimental/cloudflare-edge/REPORT-TRANSPORT.md).

## Verification and blocker

- Node suite: 91 tests passed. CI now discovers all edge test files.
- Full Python regression: 1,340 tests, 4 skipped, one public hygiene failure
  caused by two literal synthetic service-account email fixtures. Changed
  these to runtime-assembled synthetic values, following the existing
  hygiene test convention; did not alter or exempt the scanner.
- After correction: all six targeted public hygiene tests, all 91 Node tests,
  Python compilation, status sync, and staged diff whitespace check passed.
  The full suite must be rerun or verified in fresh GitHub CI.
- Independent Codex review could not start because the configured model and
  a second model were unavailable for the account. Claude review likewise
  failed due to expired OAuth. No independent verdict; no review acceptance
  claimed. Restore an authorized independent reviewer and review the exact
  final candidate, resolve any findings, and rerun relevant checks before
  provisioning.
- No new cloud resources, credentials, schedules, alerts, DNS or deployment
  created. The transport is locally tested only, not hosted or accepted.
  Native incident opening/recovery and heartbeat absence are still unverified
  and the previous execution safeguard was not bypassed.

## Next gate

Independent review of the candidate, followed by bounded temporary staging
with exact service identities, authenticated report endpoint, dedicated
SQLite Durable Object, scoped Logging view, and isolated metrics only.
Confirm actual cross-cloud authentication, rejection/replay, metric delivery,
resource cleanup and cost. Separate approval boundaries remain in effect.
