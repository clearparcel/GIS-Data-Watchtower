# GIS Data Watchtower v0.6.3

Deployed November 29, 2026, from source commit `0686a08491452f5d648cd8569d0dd6dbfed52492`. [GitHub Release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.6.3).

This security-only patch refreshes operating-system libraries in the existing digest-pinned containers:

- Application container: Debian libzstd1 at least 1.5.7+dfsg-1+deb13u1.
- County attachment scanner: Alpine libxml2 at least 2.13.9-r5 and OpenSSL libraries at least 3.5.9-r1; the OpenSSL CLI is updated if present.
- The build allowlist includes the required scanner inputs; Linux configuration files retain LF line endings. The pinned bases and non-root runtimes remain intact.

See [PR #295](https://github.com/clearparcel/GIS-Data-Watchtower/pull/295) and [PR #296](https://github.com/clearparcel/GIS-Data-Watchtower/pull/296).

## Verification and promotion

- Candidate CI, including the enforcing image scans and CodeQL, passed. The [merged-source CI run](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/46272930662) passed. The bounded independent Codex diff review found no blocking defect. Claude could not authenticate; the historical shared-memory record was overdue for review.
- Preview and production builds verified installed security package versions, application identity, ClamAV startup/version and non-root users. Both actual production images passed independent vulnerability scans with zero fixable high or critical findings at verification. This does not assert absence of all vulnerabilities.
- The staging scanner accepted a clean synthetic PDF, rejected the standard harmless EICAR fixture and rejected an unsupported media type. Both authenticated staging dashboards loaded. No real county records or attachments were modified, and the full live editing/storage-write workflow was not re-exercised.
- Release version preflight verified the deployed v0.6.2 and the candidate v0.6.3. Four production service revisions passed zero-traffic readiness and configuration comparison before promotion. Three existing job image references were updated. Previous revisions/images remain rollback targets in the private deployment record.
- The public dashboard reports v0.6.3; health and ten sampled public routes passed, including county detail and CSV, XLSX and PDF downloads. All 87 counties remain represented in the summary. The production scanner accepted a clean synthetic PDF and rejected an unsupported media type; anonymous scanner and private-dashboard access remained protected.
- The first ordinary scheduled publisher execution using the new image succeeded; the public snapshot was fresh afterward. All three schedule configurations remained unchanged. Daily provider and weekly digest job configurations were verified; their next scheduled executions were not manually triggered.

No changes were made to production IAM, DNS, load balancer, Cloud Armor, provider cadence, or private storage configuration. The experimental Cloudflare public edge in PR #294 is outside this release. The strict editor URL handling of tracking parameters is a separate known issue.
