# Keyless report transport review remediation - November 30, 2026

**Latest checkpoint:** See the [hosted acceptance and HTTP framing correction record](2026-11-30-keyless-report-hosted-acceptance.md). The evidence below is historical where superseded.

**NO-GO for hosted acceptance, merge, deployment, DNS cutover or retirement.**
The supported production release remains v0.6.3. PR #294 remains draft and unmerged. The independent remediation review is complete; remote CI and hosted acceptance are separate gates.

## Scope and authority

The 30 planned micro-packet reviews of the original transport candidate were
completed at base commit f82e14ff8e0897b963d31c7b104a5abefe0b70b0.
The remediation commit (prepared on fix/keyless-monitor-review-hardening) implements the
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

## Independent remediation review completed November 30, 2026 (Central)

Reviewed implementation: `b225d56d8a4817482488dd5e8f82ecc0df1abfd7` against `f82e14ff8e0897b963d31c7b104a5abefe0b70b0`.
The qualified, restricted independent reviewer was Grok 4.7 Build Fast in WSL, using subscription OAuth, a five-minute per-packet deadline and no tools, MCP, skills, web or subagents. All 17 packet receipts, prompt and answer hashes, runtime isolation and postflight checks were verified. Fifteen returned NO BLOCKER; two reported defects were refuted by direct local execution of the pinned code, not by a second independent model verdict. No confirmed blocking finding remains in these remediation scopes.

The two adjudications concern trailing line terminators in the non-multiline JavaScript service-email regex (rejected by Node 24), and the disabled collector path (returns before credential retrieval). The additional tests exercised calendar boundaries, configuration and credential gates, scoped log queries, health validation, report targets, deadlines, metric transport, sparse evidence, findings completeness, incident transitions and monitor limits. Tests used synthetic data and mocked I/O. The permanent regression suite remains six remediation tests; supplemental cases are local verification evidence, not additional committed tests.

The review did not verify hosted IAM, live transport, native incidents or actual cost. Some packet excerpts omit caller or callee context; conclusions were reconciled against the pinned complete source and synthetic tests. The public record contains only sanitized conclusions; private receipts are retained off-repository. The review applies to the exact implementation commit above; a subsequent documentation-only commit does not change the reviewed runtime code. Fresh remote CI is required on the published PR head.

## Remaining gates

Repository validation on the corrected local candidate: all 97 Node tests
passed; Python 3.14.6 with WATCHTOWER_REQUIRE_NODE=1 ran 1,340 tests
(1,336 passed, four skipped, no failures). Python compilation, generated
status synchronization and staged whitespace checks passed.

Publication-preparation validation: a fresh full Python run executed 1,340 tests, with 1,335 passed, four skipped and one error in the unchanged county scanner HTTP loopback test (WinError 10053, connection aborted by host software). The complete county-hosted test module then passed all 11 tests; public-repository hygiene passed 6/6, edge Node passed 97/97, and compilation, status synchronization and diff checks passed. The exact root cause of the transient-looking error is unverified. No runtime code, test or security control was changed to suppress it. Require fresh remote CI; do not report this full rerun as passing.

Independent review of the corrected implementation is complete. Remote CI on the updated draft PR head remains required before hosted acceptance.
Verify actual hosted IAM isolation, bounded authenticated report exchange,
native threshold incident opening and recovery, heartbeat absence timing and
cleanup, private dashboard acceptance, and replacement cost observation.
The staging flag alone does not prove deployment isolation. Separate owner
approval is required for operational changes, release, production, DNS,
scheduling, notifications and retirement. Keep private operational evidence
outside the public repository.
