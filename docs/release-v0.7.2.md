# GIS Data Watchtower v0.7.2 — coordinated deployment

Deployed December 30, 2026 with explicit owner authorization. The source of the updated production application image is the merged [PR #319](https://github.com/clearparcel/GIS-Data-Watchtower/pull/319) commit `b9f45d9db450f6d3fe755e1f8bc9ec4e33208406`. The application is a backward-compatible patch release delivering UI fixes across all three Watchtower surfaces, live County Editor directory parity on the internal dashboard, and CI hardening. The previous v0.7.1 revisions and immutable images (including the unchanged ClamAV 1.5.5 attachment scanner container) are retained for rollback. The [v0.7.2 GitHub Release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.7.2) is published on the exact deployed source commit.

## Scope

- **Private dashboard live county directory sync (`private_dashboard.py`):** add optional `WATCHTOWER_COUNTY_PUBLIC_BUCKET` read-only syncing (`DirectorySync`) so County Editor publications appear on the internal dashboard as well as the public site without blocking startup if the directory bucket is temporarily unreachable.
- **Public and shared dashboard fixes (`dashboard_templates.py`, `county_profile_panel.py`, `public_dashboard.py`, `dashboard_counties.py`, `dashboard_gac_counties.py`, `dashboard_gac.py`, `minnesota_county_parcel_access.json`):**
  - Align `.hero-panel` / `.overview-county-explorer` to `align-items: start` with a sticky desktop `#overview-map-pane` so expanding county technical details no longer pushes the Minnesota map down.
  - Reconcile `"Needs attention (warnings & failures)"` filtering across Overview and `/counties` with the KPI counts, and label passing checks in the `/counties` bar chart `"Checks passing"` to match the filter option.
  - Tune narrow mobile (`<=430px`) public navigation spacing so all four plain tab labels fit cleanly alongside `Export` without severe clipping.
  - Fix Address Points and Road Centerlines unrepresented county headings (`Not in statewide open Address Points` / `Road Centerlines` instead of `Statewide results unavailable` when statewide data exists).
  - Remove the self-referential `Open county dashboard →` link on `/county?slug=...`, fix literal `?` mojibake in Roseau County packaged research names, and improve dark-footer logo contrast and separator spacing.
  - Theme `.gac-navigation` with light/dark CSS variables and fall back to `generated_at` on private `/mngac` pages so `Dashboard updated` renders accurately internally.
- **Private dashboard fixes (`dashboard_templates.py`, `dashboard_source.py`, `dashboard.py`, `dashboard_views.py`):**
  - Update mobile `#counties` CSS column labels to match the current 4-column table.
  - Fall back to the latest retained record count (and its verified observation timestamp) on `/source` when the latest check failed, and style `Last change detected` with `.metric`.
  - Format integer record counts and bar-chart values with thousands separators (`16,011`, `33,321 ms`), ensure empty bar charts keep their heading, and switch `Parcel-source quality` to a responsive `.quality-grid` without empty untitled cards.
- **County Information Editor improvements (`county_admin.html`, `county_admin.css`, `county_admin.js`, `county_admin.py`):**
  - Replace the cramped `100dvh` double-scroll layout with natural page scrolling, a sticky county list, and a compact sticky bottom action bar.
  - Disable `Save changes`, `Discard unsaved changes`, and `Clear search` when clean/empty, show `"Published (no unsaved changes)."` on initial load of a published county instead of a fresh save message, and attach each access-method field's helper text directly under its own control.
  - Make `← Back to Watchtower` configurable via `WATCHTOWER_PRIVATE_DASHBOARD_URL` (HTTPS allowlisted, defaulting to the public site), align the search placeholder, and render the application version/build footer.
- **CI hardening (`.github/workflows/watchtower-ci.yml`):**
  - Add a weekly Monday scheduled CI/security run (`17 11 * * 1` UTC) so new CVEs fail proactively.
  - Expand CodeQL analysis from `python` only to `python, javascript-typescript`, and require `CodeQL` in `main` branch protection.

No provider polling schedules, source registries, monitoring approvals, or public-output schemas changed in this release.

## Deployment and acceptance evidence

- Read-only version preflight (`python scripts/check_release_version.py`) confirmed `v0.7.1 -> v0.7.2`. Local suite ran `1,384` tests (`-W error::ResourceWarning`, Node 24 JS checks enabled) with zero failures. All eight [PR #319 checks](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/52767585423) and all seven [merged-main CI jobs](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/52768340932) (including `python, javascript-typescript` CodeQL and both Trivy scans) passed. `CodeQL` was added to `main` branch protection required checks.
- The immutable production application image passed build identity, OS package-floor, non-root (`65532:65532`), and offline smoke checks. Registry vulnerability scanning completed (`FINISHED_SUCCESS`) with zero fixable vulnerabilities.
- All four production services (public dashboard, authenticated private dashboard, county editor, and multi-container attachment scanner) were promoted to 100% traffic on the vetted v0.7.2 revisions while retaining v0.7.1 revisions for rollback. The private dashboard was granted least-privilege read-only access to the single published county directory object and configured with `WATCHTOWER_COUNTY_PUBLIC_BUCKET`, while keeping default-URL disabling enforced (HTTP 404 on direct default hostnames). The county editor was configured with `WATCHTOWER_PRIVATE_DASHBOARD_URL`. Anonymous access to the attachment scanner returned HTTP 403.
- Live browser and HTTP checks confirmed zero console or network errors across all three surfaces:
  - Public dashboard: footer `v0.7.2` with light high-contrast logo badge, sticky top-aligned Overview map on expanded Olmsted details, `Needs attention (warnings & failures)` returning Roseau on Overview and `/counties`, `/counties` chart showing `Checks passing: 66` and `Check failed: 1`, Roseau profile em-dashes with zero `?` mojibake and no self-referential dashboard link, and Address Points heading `Not in statewide open Address Points`.
  - Private dashboard: footer `v0.7.2 · Build b9f45d9`, live County Editor published directory content visible on `/county?slug=aitkin`, Roseau `/source` displaying retained `16,011` count (`Dec 21, 2026`), light-mode `/mngac` navigation with valid `Dashboard updated` timestamp, and comma-formatted diagnostics with `.quality-grid`.
  - County editor (read-only): `← Back to Watchtower` pointing to the internal dashboard, `v0.7.2 · Build b9f45d9` footer, natural page scrolling, steady-state `Published (no unsaved changes).` status, disabled Save/Discard/Clear buttons when clean/empty, and per-field helper text. *(Known minor follow-up: Chromium native `<select>` controls wrap their dropdown caret when styled with `display: block`; tracked for a small follow-up CSS tweak.)*
- All three scheduled job definitions (regular cloud worker, public publisher, and weekly digest) were updated to the same immutable v0.7.2 image without modifying schedules, IAM policies, or triggering manual GIS provider checks. The first ordinary scheduled public publisher execution on v0.7.2 succeeded on December 30, 2026 at 14:33 UTC.
