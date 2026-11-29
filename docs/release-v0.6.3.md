# GIS Data Watchtower v0.6.3 — security release candidate

Release preparation is in progress. The coordinated production deployment remains v0.6.2 until the staged checks and rollout are complete.

This patch refreshes operating-system libraries in the existing digest-pinned containers:

- Application container: Debian libzstd1 at least 1.5.7+dfsg-1+deb13u1 (CVE-2026-124851).
- County attachment scanner: Alpine libxml2 at least 2.13.9-r5 (seven fixable high-severity findings identified by Trivy).
- County attachment scanner: Alpine OpenSSL libraries at least 3.5.9-r1 (four additional fixable high-severity findings from the independent Google Artifact Analysis scan). Upgrade the OpenSSL CLI as well if present.
- Build packaging explicitly allows the two scanner inputs and preserves LF line endings for the ClamAV configuration.

See [PR #295](https://github.com/clearparcel/GIS-Data-Watchtower/pull/295). Both enforcing image scans and the source CI matrix passed after the remediation. The scanner remains unprivileged at runtime. There are no intended changes to GIS provider behavior, public output, private data, storage schemas, authentication, DNS, schedules, or networking architecture.

## Release gates

- [x] Standalone security patch merged; merged-source CI passed.
- [ ] Versioned candidate CI and immutable image build.
- [ ] Verify installed package versions and vulnerability scan results for the actual candidate images.
- [ ] Applicable isolated staging validation and version preflight.
- [ ] Preserve existing runtime configuration and rollback targets; promote only accepted images.
- [ ] Verify all affected service/job configurations, public health, protected private surfaces, attachment scanner, and normal scheduled publication.
- [ ] Record actual deployment source, completed checks and release date; tag and publish release according to the release policy.

The experimental Cloudflare public edge in PR #294 is explicitly outside this release. Do not remove any load-balancer, Cloud Armor, DNS, or IAP resources as part of this patch. No live deployment is claimed by this candidate record.
