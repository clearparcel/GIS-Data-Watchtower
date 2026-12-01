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

## Subsequent hosted retest and Workerd fetch compatibility

- CI run 1115 passed all seven jobs on published head `4ea59326fa6b723abab4813bcbe52e3fb4083fd7`.
- Scoped isolated hosted retest: token issuance and Worker deployment passed. Six negative cases returned expected 401 or 404 responses, confirming the HTTP-framing correction in the hosted runtime. Both legitimate concurrent requests returned 401. The harness stopped after eight requests, before replay; no successful report or analytics exchange is claimed.
- The cumulative hosted request count is now 19/20, independently reconciled against the local dispatch journal and test receipt. One remains. Preserve it; a complete retest requires separately authorized additional request capacity.
- Both temporary identities, both scoped OpenID grants and the temporary Worker were removed; identity and Worker absence verified, no project IAM references to the identities. Four baseline services remain present and all three baseline schedules match. Durable Object namespace absence and incremental billing are not independently verified.
- Local Workerd reproduced another concrete incompatibility: native fetch rejects redirect mode "error" before contacting the public Google signing-key endpoint. The narrow correction at `b78be4bc7f7e130fd783e7277ff3df1bd8a5bde2` uses "manual" and preserves the non-200 rejection gate, with no redirect following. The exact corrected module retrieved and imported both returned public signing keys inside local Workerd; synthetic signature verification passed. Hosted legitimate authentication remains unverified; this reproduction supports, but does not alone prove, the cause of the actual 401s.
- Targeted regression: 16/16 passed. Full edge Node suite: 101/101 passed. Full Python regression: 1,340 executed, 1,336 passed, four skipped; compilation, status sync, public hygiene 6/6 and diff checks passed. Redirect tests cover signing-key, token mint, report and runtime metadata calls.
- Focused independent review of the exact manual-redirect delta returned NO BLOCKER, with qualified WSL subscription reviewer isolation and postflight checks passing. Actual incremental inference charge is unverified.

## Live authentication, replay and receiver clock diagnostic

- CI run 1116 passed seven jobs on published `f7343fb96d999228b1013ec734a9eadf48b11b2a`. Bounded immediate post-deployment retest returned two 404s; a later test stopped before deployment because the new identity was not resolvable by the key-list API. Settled identity/route tests then returned 401 for anonymous readiness, 200 for legitimate authentication and 409 for concurrent duplicate admission. Strict report validation rejected query read time. Route/identity propagation is a supported hypothesis, not a confirmed cause of the earlier failures.
- The focused timestamp diagnostic on the same CI-passed head returned 401, 200, 409 for readiness, authenticated report and exact sequential replay. The report start/slot and internal query chronology passed; query completion timestamps exceeded receiver time by 191–429 milliseconds. All four native queries reported success and matching row counts, but strict report/row-level acceptance remained blocked. Independent workstation NTP measurements were consistent with approximately 450 ms receiver clock lag; actual Cloud Run collector alignment is unverified. No clock settings were changed.
- Cumulative hosted dispatches 27/28, one remains. Temporary Workers and service accounts verified absent, scoped grants revoked, zero residual project IAM references to test identities; four baseline services and three baseline schedules match. Durable Object namespace removal and incremental billing are not independently verified.
- Local correction `696e709dbc2738eff8a551005b78b220e6403c78` preserves strict future-time rejection and all schema, age, slot and query-window checks. After full structural and chronology validation, it permits one fixed 1,000 ms receive-time hold only if the latest report timestamp is at most 1,000 ms ahead. It rejects insufficient deadline/slot budget, backward clock motion, or exhausted monotonic budget, and revalidates against actual receiver time. No timestamp offset/tolerance, request retry, new network calls or replay allowance. Larger discrepancies and invalid data still fail closed.
- Local tests: 11/11 targeted, 107/107 edge Node, full Python regression 1,340 executed (1,336 passed, four skipped), compilation/status/diff checks passed. Real-timer and mock cases cover measured skew, future bounds, malformed data, stale reports, frozen/backward clocks, deadline/slot rollover, and no repeat network requests. Focused independent review returned NO BLOCKER with qualified restricted WSL reviewer and postflight checks passing; actual incremental inference charge unverified.

## Final hosted report acceptance

- Exact head `d6b805f697867618b2874d105b5a177d8f39619f` passed CI 1117 (7/7). Single final authorized request: HTTP 200, strict envelope and all four query validations passed, same slot and deadline confirmed; 1,003 ms receiver validation hold, 2,209 ms total. Earlier hosted denial/replay evidence remains scoped to prior attempts. See [PR acceptance receipt](https://github.com/clearparcel/GIS-Data-Watchtower/pull/294#issuecomment-7299828931).
- Cumulative cap 28/28 exhausted; no new hosted report/collector dispatch authorized. Immediate identity absence check was inconclusive; fresh inventory confirmed absence and no residual project IAM reference. Four baseline services and three schedules verified. DO namespace removal and actual incremental billing remain unverified.
- Next gate: [isolated collector acceptance plan](2026-11-30-cloud-run-collector-acceptance-plan.md). Local exact-source packaging and 12 synthetic HTTP checks passed; image build, scan and hosted IAM/collector acceptance pending.

## Remaining acceptance

- CI 1117 and strict hosted report acceptance completed on the exact runtime head above. Any subsequent runtime change requires new review and CI.
- The cumulative hosted request cap is 28; all 28 used. Additional capacity requires explicit authorization. Stop on unexpected results; no automatic retries. Temporary identities and grants, deployment and cleanup remain bounded by the approved staging scope. Do not assume a successful isolated token mint establishes runtime collector IAM isolation.
- Previously created temporary Workers and service accounts verified absent, scoped grants removed; Durable Object namespace absence and actual incremental billing remain unverified.
- Dedicated Logging view, effective collector identity isolation, hosted collector and metrics, native incident lifecycle and 15-minute absence behavior, private dashboard navigation/downloads, rollback and actual replacement costs remain open. Metric write IAM is project-scoped; do not grant broad production metric permissions to an isolated collector.
- No merge, direct main push, production deployment, DNS, schedules, notifications, production IAM, networking, retirement, new credentials or paid upgrades are authorized.

CCE record retrieval was historical/needs-review; the current owner-approved published revision remains unverified. No private operational identifiers or raw evidence are included.

PR discussion: [hosted framing finding](https://github.com/clearparcel/GIS-Data-Watchtower/pull/294#issuecomment-7297739751) and [full regression checkpoint](https://github.com/clearparcel/GIS-Data-Watchtower/pull/294#issuecomment-7297991991).
