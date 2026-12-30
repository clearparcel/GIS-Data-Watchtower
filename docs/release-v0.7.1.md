# GIS Data Watchtower v0.7.1 — security maintenance release candidate

Source candidate only; not yet deployed, tagged, or published as a GitHub Release. The recorded deployed version is **v0.7.0** (deployed December 8, 2026); verify live identity before promotion.

## Scope

This backward-compatible patch release addresses runtime container CVEs, updates constrained Python and CI dependencies, and reconciles the v0.7.0 deployment documentation:

- **Application container (`Dockerfile`):** enforce patched Debian `libc-bin` and `libc6` (`>= 2.41-12+deb13u6`, addressing `CVE-2026-136270`) and `login.defs` and `passwd` (`>= 1:4.17.5-0+deb13u1`, addressing `CVE-2026-150246`) while retaining the digest-pinned `python:3.13-slim` base, existing `libzstd1` and OpenSSL package floors, and non-root runtime (`USER 65532:65532`).
- **County attachment scanner (`Dockerfile.county-scanner`):** update pinned ClamAV base image from `1.5.4` to `1.5.5` (incorporating Dependabot PR #300) while retaining all Alpine library floors and unprivileged runtime.
- **Python constraints & optional dependencies (`pyproject.toml`, `constraints.txt`):**
  - Upgrade `pypdf` from `7.0.0` to `7.2.0` (resolving Dependabot alert #1 / `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312`, incorporating PR #316).
  - Incorporate pending Dependabot runtime bumps: `google-cloud-storage` `3.17.3` (#301), `google-auth` `2.63.3` (#303), `googleapis-common-protos` `1.76.0` (#237), `certifi` `2026.11.20` (#299), and `reportlab` `5.1.3` (#302).
- **CI workflow (`.github/workflows/watchtower-ci.yml`):**
  - Update pinned `github/codeql-action` init/analyze actions (incorporating PR #298).
  - Scope `pip-audit` `ignore-vulns` strictly to `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`, Moderate), which has no upstream fix beyond PyPI's latest `Pillow 13.0.0` as of December 30, 2026 and affects only `PIL.ImageMath` on crafted mode-`I` TIFFs (neither invoked nor decoded by Watchtower). Remove once a patched Pillow release ships.
- **Documentation reconciliation:** incorporate the December 8 v0.7.0 deployment record (from PR #315) across `README.md`, `STATUS.md`, `docs/current-status.md`, `docs/README.md`, `docs/release-policy.md`, `docs/county-participation.md`, and `docs/release-v0.7.0.md`.

No provider polling schedules, source registries, monitoring approvals, or public-output schemas change in this release.

## Acceptance checklist (pending deployment)

- [ ] Full GitHub Actions CI matrix (Ubuntu/Windows, Python 3.12–3.14), `pip-audit`, CodeQL, and both Trivy container scans pass on the exact release commit.
- [ ] Read-only version preflight (`python scripts/check_release_version.py`) confirms `deployed v0.7.0 -> candidate v0.7.1`.
- [ ] Immutable production application and county-scanner images pass identity, OS package-floor, non-root, and smoke checks.
- [ ] All four production services and three job definitions are updated to the vetted v0.7.1 digests while preserving existing schedules, IAM, and rollback targets (and without manually triggering extra GIS provider runs).
- [ ] Post-rollout checks confirm live footer `v0.7.1`, `/healthz`, county profiles/exports, authenticated private dashboard, and ordinary scheduled public publication.
- [ ] Tag `v0.7.1`, publish the GitHub Release, and record deployment evidence.
