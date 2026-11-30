# GIS Data Watchtower v0.6.4 - edge migration release candidate

Status: proposed, not merged, tagged, or deployed. The current supported and deployed release remains v0.6.3. This candidate prepares backward-compatible hosting changes in [PR #294](https://github.com/clearparcel/GIS-Data-Watchtower/pull/294); the experimental gateway is not authorized as the production route.

## Intended changes

- Add the equivalent read-only /api/health route for direct-host compatibility; retain /healthz.
- Preserve existing public page, download and publication behavior behind the optional authenticated-origin gateway.
- Keep public storage read-only and isolated from private operational routes, provider polling and scheduling.
- Preserve current authentication checks, public indexing policy, and bounded global admission controls.
- Update release records to match the already-published v0.6.3 security release.
- Add optional fixed-label admission and public response monitoring, with sampled pre-admission denials and corrected concurrent duplicate-rotation classification. Add a local read-only evaluator and synthetic notification rehearsal. Add a bounded read-only collection preview and separate durable SQLite test outbox. Live collector credential scope, production delivery integration and actual notification acceptance remain open.

## Candidate acceptance and release gates

The earlier isolated gateway source passed credential renewal, bounded admission, public route and browser checks, and a small paired latency sample. These checks are scoped to the earlier reviewed source and environment; they are not approval of a production build, sustained load, cost savings, or private authenticated navigation.

- [ ] Review the exact versioned candidate diff and run its full CI matrix.
- [ ] Recheck live semantic version and verify the version preflight before the coordinated rollout.
- [ ] Build immutable images from clean committed source with explicit build identity; enforce applicable vulnerability and staging checks.
- [ ] Verify production-specific origin isolation, signed refresh, monitoring, public and private route acceptance, and rollback readiness.
- [ ] Obtain explicit cutover approval; observe performance, availability and incremental costs. Preserve existing networking for rollback.
- [ ] Record actual deployed source, verification scope and date; tag and publish per the release policy. Separately approve any later retirement.

No provider or publisher schedule changes, data writes, IAM changes or infrastructure retirement are authorized by these candidate notes.
