# ClearParcel GIS Data Watchtower

**Find Minnesota public GIS data, see when sources were checked, and explore data completeness.**

[![CI](https://github.com/clearparcel/GIS-Data-Watchtower/actions/workflows/watchtower-ci.yml/badge.svg)](https://github.com/clearparcel/GIS-Data-Watchtower/actions/workflows/watchtower-ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/clearparcel/GIS-Data-Watchtower)](https://github.com/clearparcel/GIS-Data-Watchtower/releases)

**[Explore the live public dashboard](https://gis-watchtower.clear-parcel.com/)** · **[User guide](docs/user-guide.md)** · **[Documentation index](docs/README.md)**

**Source version: v0.7.2.** UI, private county-directory parity, and CI hardening candidate, not yet deployed. See the [v0.7.2 candidate notes](docs/release-v0.7.2.md).

The public dashboard, internal dashboard, county editor, attachment scanner, regular cloud worker,
public publisher and weekly digest run **v0.7.1**, deployed December 30, 2026. See the
[v0.7.1 release record](docs/release-v0.7.1.md).
The release includes [public destination validation](docs/county-source-monitoring.md#public-destination-checks-v051)
for editor-enrolled source checks and the [repository review corrections](docs/review-remediation-v0.5.1.md).
The [internal UI guide](docs/internal-dashboard-ui.md) describes attention lists, saved changes, reading-safe updates, terms filters and scoped downloads.
The release includes the review fixes for paused refresh and record-count
observation dates. See [STATUS.md](STATUS.md) for each surface’s release state.
Starting with v0.3.10, each deployed version is tagged and published as a
GitHub Release; v0.3.0 through v0.3.9 are recorded but not tagged (see the
[release policy](docs/release-policy.md#source-downloadable-release-and-deployment-are-different-things)). Alert
delivery to the operator email channel is enabled; the five-cycle observation
is in progress.

Operators can use the [offline triage runbook](docs/operations-triage.md) to
review saved provider-run evidence without triggering new checks or notifications.
The [alert-routing rehearsal](docs/alert-routing.md) prepares private failure,
overdue-check and recovery message previews, plus a durable delivery ledger
whose transport stays disabled by default.
The [authority reconciliation runbook](docs/monitoring-authority-reconciliation.md)
checks supplied monitoring-approval evidence without activating sources.
The [isolated restore rehearsal](docs/isolated-restore-rehearsal.md) exercises
synthetic aggregate recovery and concurrent publishing in temporary local storage.
The [county directory contract](docs/county-directory-contract.md) describes
GIS contact editing, public publication, private attachment quarantine, and
county profile PDFs. The [v0.4.0 release record](docs/release-v0.4.0.md) covers
the public dashboard and the protected production editor.
The [county editor guide](docs/county-editor-guide.md) describes the
section navigation, change review, save recovery and private-file workflow.
The [county source enrollment](docs/county-source-monitoring.md) connects
reviewed direct links to bounded regular checks and their public results.

![Live Watchtower overview with source health, county coverage, and a Minnesota county map](docs/images/watchtower-overview.png)

*Actual public dashboard (v0.7.1), captured December 30, 2026. Counts, check times, and field-population percentages change as new observations arrive.*

## Current participation versus publication

The live public dashboard displays **v0.7.1** following the December 30, 2026
security maintenance rollout (building on the December 8, 2026 v0.7.0 release).
The MnGeo participation adapter is deployed but dormant: it has not been
enrolled, and the public participation observation remains unavailable.
See [STATUS.md](STATUS.md) for live acceptance and scheduled execution evidence.

The dated October 6 research inventory is historical; current published coverage
comes from the live snapshot. On December 8, 2026, the MnGeo participation layer
reported 61 parcel opt-ins, while the published compilation and Watchtower
observations showed 60. Meeker was opted in but not observed in the compilation.
These are dated observations, not hard-coded live coverage counts. See
[county participation monitoring](docs/county-participation.md) for source evidence
and the proposed enrollment gate.

## What is Watchtower?

**ClearParcel GIS Data Watchtower** is an open-source Python monitoring and reporting application. Its public website helps county staff, GIS professionals, researchers, and residents understand where Minnesota public geospatial data is available and what the latest recorded checks show.

It monitors selected public ArcGIS, WMS/WFS, and other supported GIS services, records changes and data-quality signals, and publishes a **sanitized, read-only** dashboard. It is **not** a property-ownership search, a complete inventory of every GIS service, an official source-data repository, or a certification of a county's compliance with a data standard.

### What you can explore

| Public view | What it helps answer |
| --- | --- |
| **Overview** | Which sources need attention? Which counties have parcel observations? When were sources checked and the dashboard updated? |
| **Counties** | What access, statewide availability, county contacts, and monitoring evidence are recorded for a county? |
| **Data completeness** | How often do standard parcel, address, and road fields contain values in available statewide data? |
| **Data Sources** | Which public GIS sources are checked, and what were their latest recorded statuses and observation times? |
| **Exports** | How can I reuse published summary evidence as JSON, CSV, or Excel without downloading private operational data or raw parcel-owner records? |

**Four distinctions matter:**

- **Field population is not a compliance grade.** A blank Conditional, If Available, or Optional field can be valid. Mandatory-field and all-field statistics answer different questions.
- **No data does not mean zero.** A county absent from a particular statewide open layer is not automatically missing data at the county level or failing a standard.
- **County scan labels use the saved observation.** Shared source-schema metadata accompanies county-specific measurements; a measured zero remains scanned, while an unscanned or unavailable result is not assigned a population percentage. See [county field interpretation](docs/mngac-completeness.md#county-schema-and-scan-labels).
- **Access, monitoring, and publication are different.** A county may publish data directly, appear in MnGeo's opt-in statewide compilation, be observed through either or both paths, or await access-policy clarification.

See the [illustrated public user guide](docs/user-guide.md) for step-by-step instructions and examples.

## Explore a county

1. Open the **[public dashboard](https://gis-watchtower.clear-parcel.com/)**.
2. On **Overview**, select a county on the map or with **Find a county**. The adjacent panel provides recorded monitoring and field-population details.
3. Select **Open county profile** for source, contact, and access evidence, or **Explore county data completeness** for field-by-field results.
4. Use **Data completeness** to switch between **Parcels**, **Address Points**, and **Road Centerlines** and compare counties.
5. Use **Export** or page-specific export controls to obtain a dated, reusable summary.

![Live public dashboard with Olmsted County selected and separate monitoring and field-population evidence](docs/images/watchtower-county.png)

*County selection on the public dashboard (v0.7.1), captured December 30, 2026. Direct-feed observations are not county-wide compliance findings.*

## Data, freshness, and responsible use

- Watchtower separates **source health**, **provider check freshness**, and **public snapshot publication freshness**. A recently published page does not necessarily mean an external provider was just checked.
- The approved cloud provider checks run **daily at 5:00 a.m. America/Chicago**. A separate sanitized public publisher runs every **10 minutes**. Always consult observation timestamps.
- The public site exposes derived counts, field population, statuses, and attribution—not parcel-owner records, private credentials, operational provider endpoints, or diagnostic fingerprints.
- The system uses bounded, respectful requests. It does not scrape human-facing property-search websites or bypass provider access restrictions. Public reachability does not grant redistribution rights.

Read the [MN GAC methodology](docs/gac-standards.md), [county access methodology](docs/county-parcel-data-access-audit.md), [provider-use guidance](docs/data-watchtower-provider-compliance.md), and [public/private design](docs/public-dashboard-hosting.md).

## Install and run your own monitor

Requires **Python 3.12 or later**:

~~~bash
python -m venv .venv
# Activate .venv for your platform, then:
python -m pip install -e .
~~~

For optional Google Cloud Storage support:

~~~bash
python -m pip install -e ".[gcs]"
~~~

The included **config/example_sources.json** is intentionally provider-neutral. Configure only services you are authorized to monitor. See the [configuration reference](docs/configuration.md) for sources, storage, request limits, authentication, and environment variables.

~~~bash
watchtower --config config/example_sources.json check
watchtower --config config/example_sources.json status
watchtower --config config/example_sources.json dashboard --host 127.0.0.1 --port 8765
~~~

A local dashboard defaults to private/loopback access; Internet-facing deployments require appropriate authentication and TLS controls. The hosted public view is a separate read-only presentation of sanitized data, not the private operational dashboard.

Developers can use the [documentation index](docs/README.md), [contribution guidelines](CONTRIBUTING.md), and [cloud/offline development guide](docs/codex-cloud-development.md). CI covers Windows and Ubuntu, Python 3.12–3.14, container smoke tests, dependency auditing, CodeQL, and image scanning.

## Releases and project status

The opening release summary and [release policy](docs/release-policy.md) identify
current deployment and downloadable release state. The footer displays only the
version number; build provenance stays in release records.

- **[Validated operational status](STATUS.md)** — monitoring and remaining gates
- **[GitHub releases](https://github.com/clearparcel/GIS-Data-Watchtower/releases)** — downloadable versions and release summaries
- **[Documentation index](docs/README.md)** — current guidance and dated history

Historical notes below describe their dated releases, not current traffic.

Earlier merged PR #69 static-output/provider retry corrections also ship in
the v0.2.2 application image. The coordinated v0.2.2 release updated both
dashboard services and the existing provider/publisher job images without
changing source registries, security settings, or schedules.

Historical: the v0.3.0 rollout (October 14) updated both dashboard services and the provider and public-publisher job images. Monitoring schedules, source registries and security boundaries were preserved. The v0.2.3 rollout had updated only the dashboard services, so v0.2.2 was then the job rollback baseline.

This is a **pre-1.0** project. Open issues may represent documented
provider-policy, privacy, and observation gates rather than defects.

## Contribute, ask questions, and report problems

Contributions and corrections are welcome. Use [GitHub Issues](https://github.com/clearparcel/GIS-Data-Watchtower/issues/new/choose) for reproducible bugs, public-data corrections, and enhancements, and follow [CONTRIBUTING.md](CONTRIBUTING.md).

**Do not report vulnerabilities in public issues.** Follow the private reporting process in [SECURITY.md](SECURITY.md).

ClearParcel GIS Data Watchtower is licensed under the **[MIT License](LICENSE)**. Source agencies remain authoritative for their own datasets, definitions, release policies, and attribution requirements.
