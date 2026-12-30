# GIS Data Watchtower v0.7.2 — UI, private directory parity, and CI hardening candidate

Source candidate only; not yet deployed, tagged, or published as a GitHub Release. The recorded deployed version is **v0.7.1** (deployed December 30, 2026); verify live identity before promotion.

## Scope

This backward-compatible patch release closes the Phase 2 audit items across private/public data parity, all three web UIs, and GitHub CI hardening:

- **Private dashboard live county directory sync (`private_dashboard.py`):** add optional `WATCHTOWER_COUNTY_PUBLIC_BUCKET` read-only syncing (`DirectorySync`) so County Editor publications appear on the internal dashboard as well as the public site without blocking startup if the directory bucket is temporarily unreachable.
- **Public & shared dashboard fixes (`dashboard_templates.py`, `county_profile_panel.py`, `public_dashboard.py`, `dashboard_counties.py`, `dashboard_gac_counties.py`, `dashboard_gac.py`, `minnesota_county_parcel_access.json`):**
  - Align `.hero-panel` / `.overview-county-explorer` to `align-items: start` with a sticky desktop `#overview-map-pane` so expanding county technical details no longer pushes the Minnesota map down.
  - Reconcile `"Needs attention (warnings & failures)"` filtering across Overview and `/counties` with the KPI counts, and label passing checks in the `/counties` bar chart `"Checks passing"` to match the filter option.
  - Tune narrow mobile (`<=430px`) public navigation spacing so all four plain tab labels fit cleanly alongside `Export` without clipping.
  - Fix Address Points / Road Centerlines unrepresented county headings (`Not in statewide open Address Points` / `Road Centerlines` instead of `Statewide results unavailable` when statewide data exists).
  - Remove the self-referential `Open county dashboard →` link on `/county?slug=...`, fix literal `?` mojibake in Roseau County packaged research names, and improve footer logo contrast and separator spacing.
  - Theme `.gac-navigation` with light/dark CSS variables and fall back to `generated_at` on private `/mngac` pages so `Dashboard updated` renders accurately internally.
- **Private dashboard fixes (`dashboard_templates.py`, `dashboard_source.py`, `dashboard.py`, `dashboard_views.py`):**
  - Fix shifted mobile `#counties` CSS column labels to match the current 4-column table.
  - Fall back to the latest retained record count (and its verified observation timestamp) on `/source` when the latest check failed, and style `Last change detected` with `.metric`.
  - Format integer record counts and bar-chart values with thousands separators (`16,011`, `33,321 ms`), ensure empty bar charts keep their heading, and switch `Parcel-source quality` to a responsive `.quality-grid` without empty untitled cards or mid-word title breaks.
- **County Information Editor improvements (`county_admin.html`, `county_admin.css`, `county_admin.js`, `county_admin.py`):**
  - Replace the cramped `100dvh` double-scroll layout with natural page scrolling, sticky county list, and a compact sticky bottom action bar (keeping `Changes to review` scrollable only when opened).
  - Enforce single-line `<select>` control styling, disable `Save changes`, `Discard unsaved changes`, and `Clear search` when clean/empty, show `"Published (no unsaved changes)."` on initial load of a published county instead of a fresh save message, and attach each access-method field's helper text directly under its own control.
  - Make `← Back to Watchtower` configurable via `WATCHTOWER_PRIVATE_DASHBOARD_URL` (defaulting to the public site), align the search placeholder, and render the application version/build footer.
- **CI hardening (`.github/workflows/watchtower-ci.yml`):**
  - Add a weekly Monday scheduled CI/security run (`17 11 * * 1` UTC) so new CVEs fail proactively.
  - Expand CodeQL analysis from `python` only to `python, javascript-typescript`.

No provider polling schedules, source registries, monitoring approvals, or public-output schemas change in this release.
