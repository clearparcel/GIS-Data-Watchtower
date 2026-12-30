# GIS Data Watchtower v0.7.1 — coordinated deployment

Deployed December 30, 2026 with explicit owner authorization. The source of both production images is the merged [PR #317](https://github.com/clearparcel/GIS-Data-Watchtower/pull/317) commit `2fe877094782828220861c295314824402896cd6`. The application is a backward-compatible security maintenance patch release. The previous v0.7.0 revisions and immutable images are retained for rollback. The [v0.7.1 GitHub Release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.7.1) is published on the exact deployed source commit.

## Scope

This patch release addresses runtime container CVEs, updates constrained Python and CI dependencies, and reconciles the v0.7.0 deployment documentation:

- **Application container (`Dockerfile`):** enforce patched Debian `libc-bin` and `libc6` (`>= 2.41-12+deb13u6`, addressing `CVE-2026-136270`) and `login.defs` and `passwd` (`>= 1:4.17.5-0+deb13u1`, addressing `CVE-2026-150246`) while retaining the digest-pinned `python:3.13-slim` base, existing `libzstd1` and OpenSSL package floors, and non-root runtime (`USER 65532:65532`).
- **County attachment scanner (`Dockerfile.county-scanner`):** update pinned ClamAV base image from `1.5.4` to `1.5.5` (incorporating Dependabot PR #300) while retaining all Alpine library floors and unprivileged runtime.
- **Python constraints and optional dependencies (`pyproject.toml`, `constraints.txt`):**
  - Upgrade `pypdf` from `7.0.0` to `7.2.0` (resolving Dependabot alert #1 / `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312`, incorporating PR #316).
  - Incorporate pending Dependabot runtime updates: `google-cloud-storage` `3.17.3` (#301), `google-auth` `2.63.3` (#303), `googleapis-common-protos` `1.76.0` (#237), `certifi` `2026.11.20` (#299), and `reportlab` `5.1.3` (#302).
- **CI workflow (`.github/workflows/watchtower-ci.yml`):**
  - Update pinned `github/codeql-action` init/analyze actions (incorporating PR #298).
  - Scope `pip-audit` `ignore-vulns` strictly to `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`, Moderate), which has no upstream fix beyond PyPI's latest `Pillow 13.0.0` as of December 30, 2026 and affects only `PIL.ImageMath` on crafted mode-`I` TIFFs (neither invoked nor decoded by Watchtower). Remove once a patched Pillow release ships.
- **Documentation reconciliation:** incorporated the December 8 v0.7.0 deployment record (superseding PR #315) and refreshed public README and user-guide screenshots from v0.5.4 to v0.7.1 (archiving November 18, 2026 captures under `docs/images/archive/2026-11-18/`).

No provider polling schedules, source registries, monitoring approvals, or public-output schemas changed in this release.

## Deployment and acceptance evidence

- The read-only version preflight (`python scripts/check_release_version.py`) passed: `v0.7.0 -> v0.7.1`. All eight [PR #317 checks](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/52759000560) and all seven [merged-main CI jobs](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/52759622578) passed across Windows and Ubuntu (Python 3.12–3.14), `pip-audit`, CodeQL, and both Trivy container scans. Dependabot alert #1 (`pypdf`) is resolved.
- Immutable production application and county-scanner images passed build identity, OS package-floor (`libc-bin`, `libc6`, `login.defs`, `passwd`, `libzstd1`, OpenSSL), non-root, and offline container smoke checks. Registry vulnerability scans completed (`FINISHED_SUCCESS`) with zero fixable vulnerabilities across both images (zero findings total on the ClamAV 1.5.5 scanner image; only upstream unfixed Debian OS advisories and the documented unfixed `Pillow 13.0.0` Moderate advisory on the application image).
- All four production services (public dashboard, authenticated private dashboard, county editor, and multi-container attachment scanner) were promoted to 100% traffic on the vetted v0.7.1 revisions while preserving v0.7.0 revisions for rollback. Legacy traffic tags were pruned across tagged services, default-URL disabling on the private dashboard was re-applied and verified (HTTP 404 on direct default hostnames), and an orphaned unmounted configuration volume was removed from the private dashboard. Anonymous access to the attachment scanner returned HTTP 403.
- Live post-rollout checks verified public footer `v0.7.1`, `/healthz`, `/counties`, `/county?slug=aitkin`, three-page county profile PDF (`/county-profile.pdf?slug=aitkin`), `/snapshot.json`, and `/snapshot.xlsx` (all HTTP 200). Authenticated browser checks confirmed the private dashboard rendered `v0.7.1` (build `2fe8770`) with zero console or network errors and the county editor loaded all 87 counties cleanly; no production editor writes were made.
- All three scheduled job definitions (regular cloud worker, public publisher, and weekly digest) now reference the same immutable v0.7.1 production application image. All schedules, service and job IAM policies, and source enrollment were preserved, and no manual GIS provider check was triggered.
- The first ordinary scheduled public publisher execution on v0.7.1 succeeded on December 30, 2026 at 13:43 UTC (`public_published_at` 13:43:27 UTC), and live `/healthz` reported `ok`. Private rollback snapshots and immutable image receipts were retained outside this public repository.
