# December 7 application container OpenSSL follow-up

Development candidate only, independently based on main (0686a08), not on the county research stack. The previous security-only release candidate remains a separate release decision.

## Evidence

The completed CI runs for PRs #304, #305 and #306 failed at the enforcing application container vulnerability scan; other application matrix jobs and the separate security job passed. The December 7 run for #306 (https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/47739542930) reports CVE-2026-107494 and CVE-2026-124709 as HIGH with fixes available, in each of Debian openssl, libssl3t64 and openssl-provider-legacy. Installed version: 3.5.7-1~deb13u3; scanner-reported fixed version: 3.5.10-1~deb13u1. This is dated scanner evidence, not an independent claim about a public advisory or live production package versions.

## Remediation

Explicitly request all three affected packages from the existing signed Debian APT repositories during the image build, and enforce a minimum version on each with dpkg --compare-versions. No downgrade, unverified repository, base digest change, vulnerability exception, scan threshold change, package removal or runtime privilege change. Retain the existing zstd guard. The minimum is a floor, not a pin to an older version; a later patched version can satisfy it. If the configured repositories cannot supply the floor, the build must fail closed.

The county attachment scanner uses a distinct Alpine image; no new finding for it was established by the application scan. The scanner scan step was not reached in the failing run. Retain its existing package controls and require its independent enforcing scan to pass.

## Acceptance

- Offline source validation, supply-chain guard regression and documentation sync.
- CI image build and smoke checks; inspect installed OS inventory, both enforcing vulnerability scans and supply-chain artifacts for the exact candidate.
- Docker Desktop Linux engine was unavailable on the designated workstation; no local image build or scan is claimed.
- Separate owner-authorized release/staging/production validation and preserved rollback targets. Do not merge or deploy based on source tests alone.
- Once the standalone security patch is accepted, integrate it into the county PR stack using normal branch/PR review and verify exact resulting CI. Do not treat any previous failing CI as resolved automatically.

No GIS provider request, registry, cadence, production deployment, credential or other operational change is included.
