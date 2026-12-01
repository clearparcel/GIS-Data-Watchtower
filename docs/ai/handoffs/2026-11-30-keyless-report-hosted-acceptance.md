# Keyless report hosted acceptance checkpoint - November 30, 2026

**NO-GO for production cutover.** v0.6.3 remains deployed. PR #294 is draft.
This checkpoint supersedes the earlier review-remediation and staging readiness statements; prior scoped results remain valid.

## Verified source and acceptance evidence

- Earlier published head `a7976cdd517dd04d0dab1ed90dd158c057cf6e08` passed all seven CI jobs. The independent review of the previous remediation candidate remains complete.
- Bounded isolated staging verified Wrangler deployment and Google OIDC token issuance for both temporary report identities. Allowing IAM propagation (observed 131 seconds) and using numeric service-account IDs resolved the observed minting failure; the causal contribution of each change is unverified.
- All 11 hosted report requests on the earlier source returned HTTP 404. Exact local bundled Workerd reproduction established that an empty HTTP POST is a non-null stream with Content-Length 0. The old body-null guard rejected valid wire requests before authentication.
- Corrected runtime commit `6f86a6d8ef3d4c4613e36d1d12fbe2565b820428` is restricted to the body guard and regression tests. It requires unambiguous framing, verifies EOF within 250 milliseconds, and rejects nonempty or stalled bodies. No change to identity, replay, analytics or metric controls.
- On the corrected runtime: all 99 edge Node tests, all six targeted tests, Wrangler dry-run and actual local bundled Workerd HTTP regression passed. Full Python regression: 1,340 tests executed, 1,336 passed, four skipped. Compilation, status synchronization and whitespace checks passed. The historical local connection-abort run remains a failed run.
- Supplemental offline tests: seven of seven malformed/locked/stalled stream cases returned 404 without rate-limit, token, replay or analytics calls. Stalled requests with rejected or never-settling cancellation completed in about 262 ms. Supplemental scripts remain outside the public repository.

## Independent review

The initial combined packet timed out at 300 seconds without a final verdict. Two distinct, narrower packets independently reviewed the framing decisions and bounded stream deadline/cleanup against exact source excerpts from the corrected runtime commit. Both returned NO BLOCKER with the qualified restricted WSL reviewer, runtime isolation and postflight checks passing. The review does not replace hosted acceptance. Private receipts stay off-repository. Actual incremental review charges remain unverified.

## Remaining acceptance

- Obtain fresh CI on the published updated draft head before any hosted report retest.
- The conservative cumulative hosted request cap is 20; 11 requests used, nine remain. The retest harness stops on unexpected results and uses only the remaining nine requests. Temporary identities and grants, deployment and cleanup remain bounded by the approved staging scope. Do not assume a successful isolated token mint establishes runtime collector IAM isolation.
- Previously created temporary Workers and service accounts verified absent, scoped grants removed; Durable Object namespace absence and actual incremental billing remain unverified.
- Dedicated Logging view, effective identity isolation, live report exchange/replay, hosted metrics, native incident lifecycle and 15-minute absence behavior, private dashboard navigation/downloads, rollback and actual replacement costs remain open. Metric write IAM is project-scoped; do not grant broad production metric permissions to an isolated collector.
- No merge, direct main push, production deployment, DNS, schedules, notifications, production IAM, networking, retirement, new credentials or paid upgrades are authorized.

CCE record retrieval was historical/needs-review; the current owner-approved published revision remains unverified. No private operational identifiers or raw evidence are included.

PR discussion: [hosted framing finding](https://github.com/clearparcel/GIS-Data-Watchtower/pull/294#issuecomment-7297739751) and [full regression checkpoint](https://github.com/clearparcel/GIS-Data-Watchtower/pull/294#issuecomment-7297991991).
