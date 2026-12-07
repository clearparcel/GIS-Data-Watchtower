# December 6 county research implementation ledger

Status: initial development tranche; not deployed. Owner accepted research recommendations for 20 counties and directed that Roseau remain open. The research approvals do not constitute acceptance of implementation or production release. This document is a public, sanitized summary, not the private correspondence or complete owner decision register.

## Scope of this tranche

Research registry: eight records updated. No private deployment registry, enabled source, provider cadence, runtime configuration, production publication or credentials changed. All counts are dated observations, not runtime overrides. Classification-level `research_complete` and four-category inventory completeness are distinct; the former must not erase a verified access classification solely because another inventory category is unresolved. For Cottonwood, Kittson and Roseau the access conclusion itself is unresolved, so both the classification and its completion flag are reopened.

| County | Initial implementation | Remaining work |
| --- | --- | --- |
| Brown | BR-01?BR-05 in part, BR-10?BR-14 in part: preserve parcel hold, record dated refusal, withdraw obsolete authoritative link, distinguish GIS and real estate fees | Full disclosure text, 2027 fees, precise source-specific stop representation, remaining approved requirements |
| Cottonwood | CW-01?CW-09 in part: reopen classification, record two historical county ArcGIS products and internal-use restriction | Complete fee/contact/other-source verification and remaining requirements |
| Kittson | KI-01?KI-08 in part: historical state open/no-policy status (2014), actual acquisition unresolved, preserve existing extraction safeguard | Current policy and fees, all remaining source and contact updates |
| Winona | WI-01?WI-03, WI-08?WI-12 in part: retain county fee classification, separate statewide free route, record limited-license terms | County source inventory, contacts, exact rates, remaining requirements |
| Douglas | DG-01?DG-05, DG-11?DG-14 in part: parent service public-domain statement, dated count/update, state-reported 2017 policy | Runtime endpoint identity, permission display, native schema and all remaining requirements |
| Mille Lacs | ML-01?ML-02, ML-07?ML-10, ML-18?ML-19 in part: five public geodatabase items, request-form evidence, owner vs taxpayer distinction | Verify internal geodatabase contents, road/address inventory, other requirements |
| Koochiching | KO-01?KO-03, KO-15?KO-20 in part: state-reported 2021 availability, separate county-operated and hosted products | Current runtime identity, fee evidence, geometry and freshness, other requirements |
| Roseau | Owner-directed open research: reopen unsupported access classification; retain existing failure evidence and monitoring controls | R-01?R-56 remain open/proposed; existing failure report, GIS Committee records, replacement validation. No approval inferred |

Brown's 2026-10-23 refusal relates to a specified parcel endpoint. Existing hold-for-terms already blocks county-direct parcel checks on any host. Recording reply=declined and scope=none preserves this behavior and makes the refusal explicit. Do not apply the county-wide stop flag to unrelated nonparcel services without evidence. The old endpoint stays in historical evidence, not the approved acquisition inventory. Historical runtime observations may be retained without an approved acquisition link. Never publish raw correspondence or private attachment contents.

## Approved county backlog

The following additional approved county reviews still require exact requirement-level recovery and implementation. Do not mark any as complete merely because a classification exists or the county appears in this ledger.

| County | Approval / implementation status |
| --- | --- |
| Freeborn | Approved research; requirement mapping and update pending |
| Kanabec | Approved research; requirement mapping and update pending |
| Aitkin | Approved research; requirement mapping and update pending |
| Stearns | Approved research; requirement mapping and update pending |
| Norman | Approved research; requirement mapping and update pending |
| Lake of the Woods | Approved research; requirement mapping and update pending |
| Dodge | Approved research; requirement mapping and update pending |
| Big Stone | 22 approved requirements; mapping and update pending |
| Olmsted | 22 approved requirements; mapping and update pending |
| Ramsey | 23 approved requirements; mapping and update pending |
| Rice | 20 revised approved requirements; mapping and update pending |
| Murray | MU-01?MU-30 approved; implementation pending |
| Pine | PI-01?PI-30 approved; implementation pending |

The seven approved counties touched in this tranche plus these thirteen counties account for all twenty approved reviews. Roseau is separate. Recover exact older approval records before closing any requirement; this ledger is intentionally not a substitute for them.

## Statewide PI-20 follow-on: road attribution

Observed 2026-12-06 MnGeo road counts, grouped by county-name fields rather than geographic intersection. These are independent count-only observations; no raw features retained.

| County | Left | Right | Both | Either | Right only |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pine | 19 | 13 | 0 | 32 | 13 |
| Cottonwood | 63 | 19 | 0 | 82 | 19 |
| Kittson | 0 | 0 | 0 | 0 | 0 |
| Winona | 5193 | 5192 | 5186 | 5199 | 6 |
| Brown | 28 | 0 | 0 | 28 | 0 |
| Douglas | 8057 | 8084 | 7989 | 8152 | 95 |
| Mille Lacs | 3543 | 3523 | 3488 | 3578 | 35 |
| Koochiching | 4119 | 4099 | 4088 | 4130 | 11 |
| Roseau | 77 | 5 | 0 | 82 | 5 |

Source: https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mngeo/trans_road_centerlines_open/FeatureServer/0

PI-20 development tranche: the GAC engine aggregates raw left/right county-name pairs, normalizes both names, attributes each pair's sufficient statistics once to each distinct recognized county, and recomputes county and statewide unique denominators. Explicit non-opt-in and unknown flags remain separate. County results, statewide views, JSON, CSV, workbook and PDF identify the observation basis and warn against interpreting road associations as countywide coverage. Legacy left-only observations are not recalculated or relabeled as corrected. Synthetic tests exercise shared and same-county segments, aliases, null/unrecognized sides, truncated responses, missing/duplicate groups, inconsistent batches and layer-count reconciliation. The existing fail-closed transfer-limit policy is retained rather than adding pagination requests. No live corrected MnGeo observation, production deployment, or public acceptance is claimed; verify during separately authorized release validation.

## Monitoring permission and endpoint reconciliation ? development tranche

DG-09/DG-10/DG-11 and KO-15?KO-20 are partially implemented. Douglas has a verified open parcel layer and a parent-service public-domain statement, but neither equal counts nor a historical schema audit identifies the current deployed endpoint. Koochiching has three distinct REST parcel products (the county-operated MapServer and two separately catalogued ArcGIS Online hosted services). The historical v0.3.9 release record describes hosted-source monitoring; it does not prove the current configuration. A current authorized production registry or original worker observation receipt has not been obtained in this tranche. No endpoint activation, replacement or provider request is performed.

The public projection previously removed private URLs before presentation logic evaluated hosting-based permission distinctions. This could cause an observed county-operated source to be counted as an eligible direct path in the public view when the same raw source would be held. The development fix derives only a bounded hosting category from the raw URL, preserves it on repeated sanitization, and uses it in presentation only. Raw URLs and credentials are not exported. Explicit parcel holds and provider stops remain authoritative. Legacy observations without endpoint evidence are labeled unverified, not affirmative permission. Mixed active and held sources are described separately. Worker dispatch and provider request rules are unchanged; projection flags are not accepted as runtime authorization.

For Douglas and Koochiching, a live observation attaches to a reviewed REST inventory product only when its exact layer endpoint matches a unique reviewed product. Matching ignores only the ArcGIS JSON response-format query, not service name, layer, host, scheme, credentials or other parameters. A changed retained observation provenance or rate-limit carry-forward cannot establish identity. Historical audit records with a known incompatible endpoint are not reported as current source schema measurements; for these two disputed counties an unknown endpoint also prevents the old schema from being assigned to the observed source. Other legacy inventories and unknown historical schema joins require a separate review before generalized migration. Do not infer equivalence with downloads or transfer current counts to another layer. The public projection exposes only allowlisted inventory IDs and a typed audit-match result, not the observed endpoint or a private URL hash.

Acceptance still requires authorized read-only comparison against the actual configured endpoints and current worker observations, review of older inventory joins for other counties, and independent post-release validation of public profiles, source pages and exports. No production configuration change is claimed. Roseau remains open.

## Acceptance boundaries

- Verify all 87 research records offline. Run the repository-required unit suite, compileall, status synchronization check and diff check. Review changed files and stage only intended files.
- No production merge, deployment, configuration, provider check, or schedule change in this tranche. Do not trigger additional Roseau provider checks; recover original failure report through authorized internal access. Preserve provider backoff.
- Separate exact endpoint mapping from similar count/schema evidence; do not attach live observations merely because product names or counts match.
- Confirm independently rendered public profiles and exports after separately authorized release; do not claim public corrections are live before that evidence exists.
