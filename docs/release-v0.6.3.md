# GIS Data Watchtower v0.6.3 — security maintenance release

Deployed November 29, 2026 from source 0686a08491452f5d648cd8569d0dd6dbfed52492. The [published GitHub release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.6.3) is the authoritative deployment summary.

This patch refreshes operating-system libraries in the existing digest-pinned containers:

- Application container: Debian libzstd1 at least 1.5.7+dfsg-1+deb13u1 (CVE-2026-124851).
- County attachment scanner: Alpine libxml2 at least 2.13.9-r5 (seven fixable high-severity findings identified by Trivy).
- County attachment scanner: Alpine OpenSSL libraries at least 3.5.9-r1 (four additional fixable high-severity findings from the independent Google Artifact Analysis scan). Upgrade the OpenSSL CLI as well if present.
- Build packaging explicitly allows the two scanner inputs and preserves LF line endings for the ClamAV configuration.

See [PR #295](https://github.com/clearparcel/GIS-Data-Watchtower/pull/295). Both enforcing image scans and the source CI matrix passed after the remediation. The scanner remains unprivileged at runtime. There are no intended changes to GIS provider behavior, public output, private data, storage schemas, authentication, DNS, schedules, or networking architecture.

## Published release evidence

The published release records passing merged-source CI, independent image vulnerability scans with zero fixable high/critical findings at verification, scoped staging and production smoke checks including scanner behavior, public health, county coverage and downloads, preserved application settings and schedules, and retained rollback targets. Exact private operational evidence stays in the private deployment record. No additional historical test results are inferred.

The experimental Cloudflare public edge in PR #294 was outside this release. No networking retirement was authorized by the security release.
