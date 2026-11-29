# Experimental Cloudflare public edge — not production ready

The existing public Cloud Run application remains the source of truth. This experiment preserves the dynamic public routes, snapshot exports, CSP and freshness behavior rather than duplicating the dashboard in JavaScript or writing hundreds of R2 files on every publication.

## Trust model

- A dedicated service account receives only Cloud Run Invoker on the isolated public canary; never on the private dashboard or other services. No service account key or broad project role.
- A dedicated Cloud Scheduler job obtains a Google-signed short-lived ID token and sends it over HTTPS to the experimental Worker's refresh path. The audience is the exact isolated Cloud Run origin, not a general Google Cloud access token.
- The Worker verifies the Google signature, fixed issuer, exact audience and immutable subject, optional email, and strict time bounds using Google's fixed JWKS endpoint. No claim values or tokens appear in logs. The Durable Object stores only the current short-lived origin identity with an expiry alarm; it has no Internet-accessible read route. A stale credential cannot be used after expiry; do not treat the alarm alone as a revocation control.
- The public edge accepts only GET/HEAD for the explicit public route set, forwards no caller credentials or cookies, follows no redirects, and preserves approved response headers. It never accesses private GIS data, never performs provider polling, never modifies snapshots, and never accepts arbitrary upstream URLs.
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
