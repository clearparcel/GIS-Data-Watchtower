# Versioning and release policy

The public and internal dashboards, county editor, attachment scanner, regular cloud worker,
public publisher and weekly digest run **v0.7.3**, deployed December 30, 2026. See the
[release record](release-v0.7.3.md) for scope and validation. Rollback targets
are recorded in the private deployment record. Older release records are in the
[archive](README.md#historical-engineering-and-release-records). Daily cloud
provider polling was separately approved and activated on October 10;
application publication does not reschedule it. Future runtime changes
require CI and applicable staging validation, or a separately documented
owner-authorized exception, followed by merge and deployment.

## Versioning

The project follows Semantic Versioning intent:

- **patch**: backward-compatible fixes and documentation/security maintenance;
- **minor**: backward-compatible capabilities or supported adapters;
- **major**: incompatible configuration, storage-schema, CLI, or public-output contract changes.

Before 1.0, minor releases may include carefully documented breaking changes
when necessary. Patch releases contain backward-compatible fixes and
maintenance; major releases signal incompatible configuration, storage-schema,
CLI, or public-output changes.

## Main branch

`main` is the current development and supported security branch. Changes should arrive through reviewed pull requests with passing CI unless an emergency repository-owner fix requires otherwise.

CI covers supported Windows and Ubuntu runners on Python 3.12, 3.13, and 3.14 plus a Linux container smoke test.

## Release criteria

A tagged release should:

1. pass the full CI matrix;
2. have current README/status/configuration documentation;
3. contain no deployment secrets or private provider registry;
4. document material configuration or public-output changes;
5. retain provider-compliance boundaries;
6. pass any required private staging validation for changes that affect storage, cloud execution, aggregation, or provider I/O.

Tags use `vMAJOR.MINOR.PATCH`. GitHub release notes should summarize user-visible changes and known limitations.

### What a public release record may contain

This repository is public. A `docs/release-vX.Y.Z.md` record, a GitHub
Release and a PR comment name only what a reader needs to identify the
release: version, source commit, CI result, and public behavior changes.
They must not name Secret Manager secrets or their versions, registry
digests or entry counts, cloud project IDs or numbers, service hostnames,
service-account addresses, bucket names, build IDs or workstation paths.
Keep that evidence in the private deployment record and say only that the
check passed (for example, "the private registry check passed"). Older
records that predate this rule are accepted as public as written
(owner decision 2026-10-31) and are not rewritten.

### Source, downloadable release and deployment are different things

- **Supported source** is `main`; its version is `[project].version` in `pyproject.toml`.
- **Latest downloadable release** is the newest GitHub Release. [v0.7.3](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.7.3) was published on December 30, 2026 from `e23aee9665d611432e92502298a00de459a2fd7e`. v0.7.2 (source `b9f45d9db450f6d3fe755e1f8bc9ec4e33208406`) was tagged and published on December 30, 2026; v0.7.1 (source `2fe877094782828220861c295314824402896cd6`) was tagged and published on December 30, 2026; v0.7.0 (source `9fda2a2d4a2a3a295294fa328a7779f68b0fa967`) was tagged and published on December 8, 2026; v0.6.3 (source `0686a08491452f5d648cd8569d0dd6dbfed52492`) was tagged at deployment; v0.6.2 (source
  `f66846cdbd158d6cd66562ef7d8d41a69d0859f7`) is tagged at deployment; v0.6.1
  (source `908b80fc5575b8814e3301d0a3d4d81bf1ec280a`) precedes it. The v0.4.0 and v0.5.2 tags and
  the v0.3.13, v0.4.0 and v0.5.2 GitHub Releases were published on November 12,
  2026, each on its recorded source commit.
  Versions v0.3.0 through v0.3.9 were recorded and deployed from `main` without
  a Git tag or GitHub Release, so they do not appear on the Releases page.
- **Operational deployment** is what the dated `docs/release-vX.Y.Z.md` records
  name, including the exact source commit each surface was built from.

Starting with v0.3.10, each deployed version is tagged and published as a
GitHub Release at deployment time (owner decision 2026-10-31). Versions
v0.3.0 through v0.3.9 are not backfilled; use their release records, not the
Releases page, to identify what was deployed.

## Visible application identity

Public page footers display **only the semantic application version** (for example, `v0.2.1`), with no build SHA or environment tag. The About section of ClearParcel GIS Data Watchtower explains the mission, links to GitHub, and includes a brief disclaimer. The canonical version is the `[project].version` field in `pyproject.toml`; source checkouts prefer it over stale installed metadata, while installed wheels use distribution metadata.

**Every coordinated production deployment containing updated application code must use a new, strictly higher semantic version than the version currently visible on the deployed public site.** The operator must bump `pyproject.toml` in the release candidate before building, run `python scripts/check_release_version.py` against the live public version, retain the preflight evidence, deploy the vetted immutable image, and then verify the publicly displayed version and release record. The script fails closed if the live version cannot be verified, the candidate is not a valid semantic version, or the candidate is not strictly newer. Run this preflight once per coordinated release (before any public/private service rollout), not independently for each service in that release. Preview builds are not production releases.

The source commit and build environment **remain inside immutable `build_info.json` and release/provenance records**, and may continue to inform optional analytics. They are intentionally not shown in the public footer. Container builds still require `WATCHTOWER_BUILD_REVISION` (full commit SHA) and `WATCHTOWER_BUILD_ENVIRONMENT` (`preview` or `production`). The production source package and visible version must agree. Build only from a clean, committed checkout; do not infer revision identity from the runtime Git state.

**The coordinated application surfaces use v0.7.3 as of December 30, 2026.** The next
application-code release must advance beyond v0.7.3. The
[v0.7.3 release record](release-v0.7.3.md) identifies the deployed source and
verification limits. Always recheck live identity before promotion.

## Security fixes

Until the first stable release, supported security fixes are applied to current `main`. See `SECURITY.md` for private reporting.
