# Keyless report transport review remediation - November 30, 2026

**NO-GO for hosted acceptance, merge, deployment, DNS cutover or retirement.**
The supported production release remains v0.6.3. Draft PR #294 is unchanged.

## Scope and authority

The 30 planned micro-packet reviews of the original transport candidate were
completed at base commit f82e14ff8e0897b963d31c7b104a5abefe0b70b0.
This local feature branch, fix/keyless-monitor-review-hardening, implements the
four consolidated corrections without editing the original checkout, changing
provider access, or making cloud requests. The implementer is ChatGPT.
The approved CCE record gis-data-watchtower was not accessible in this
session; its published revision and document hashes were not verified. Current
repository instructions and the pinned source take precedence over assumptions.
No CCE publication or new operational permissions are claimed.

## Corrections and verification

- Calendar validation: reject normalized impossible UTC dates without removing
  supported fractional-second timestamps.
- Configuration: reuse pure report-target, independent-collection scope and
  budget validators at startup and before credential retrieval. Keep inactive
  behavior and explicit write confirmation.
- Deadlines: validate slot and deadline before duplicate classification, and
  compute one positive request budget at metric dispatch. Keep state-before-
  heartbeat ordering and no retries.
- Dense arrays: reject holes in findings, query rows and Scheduler observations
  before evaluating or mapping; preserve explicit healthy-only recovery.

Permanent synthetic regressions are in
experimental/cloudflare-edge/review-hardening.test.mjs. All six tests failed
on the unmodified modules, then passed on the corrected modules; the complete
edge Node suite passed all 97 tests. The baseline failures also independently
reproduced the startup and metric-budget findings which had previously been
limited to transcribed-source tests. The earlier blocked inspection was not
retried. No actual cloud or provider requests were made by these regressions.

## Remaining gates

Repository validation on the corrected local candidate: all 97 Node tests
passed; Python 3.14.6 with WATCHTOWER_REQUIRE_NODE=1 ran 1,340 tests
(1,336 passed, four skipped, no failures). Python compilation, generated
status synchronization and staged whitespace checks passed.

The corrected diff requires its own independent review and remote CI before
acceptance; earlier review results do not cover the changes.
Verify actual hosted IAM isolation, bounded authenticated report exchange,
native threshold incident opening and recovery, heartbeat absence timing and
cleanup, private dashboard acceptance, and replacement cost observation.
The staging flag alone does not prove deployment isolation. Separate owner
approval is required for operational changes, release, production, DNS,
scheduling, notifications and retirement. Keep private operational evidence
outside the public repository.
