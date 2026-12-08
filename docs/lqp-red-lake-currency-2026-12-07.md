# Lac qui Parle and Red Lake currency follow-up ? December 7, 2026

Dated evidence, not completion of comprehensive county review. Existing statewide membership and provider safeguards unchanged. No individual features or owner/taxpayer values retrieved; the three live aggregate requests returned only counts. Source counts are feature counts, not distinct parcel IDs. Current observations are not proof of publisher update dates.

| Product | Exact layer | Count | Observation UTC | Data currency |
| --- | --- | ---: | --- | --- |
| Lac qui Parle MnGeo | Plan Parcels Open | 8,876 | 11:02:05 | Acquisition Dec 10 2025 |
| Lac qui Parle native | [FeatureServer/0](https://arcweb.lqpco.com/server/rest/services/Assessor/Tax_Parcels/FeatureServer/0) | 9,038 | 14:58:42 | Unknown |
| Lac qui Parle hosted | [FeatureServer/0](https://services5.arcgis.com/D5NH3zpCRhpMEHEy/arcgis/rest/services/Tax_Parcels/FeatureServer/0) | 7,103 | 14:58:44 | Reported data edit June 3 2020 |
| Red Lake MnGeo | Plan Parcels Open | 4,200 | 11:02:05 | Acquisition Oct 22 2025 |
| Red Lake viewer | [MapServer/0](https://gismap.redlakecounty.gov/arcgis/rest/services/RedLake/RLC_TaxParcelViewer/MapServer/0) | 4,215 | 14:59:46 | Unknown |

## Lac qui Parle

County [Services](https://www.lqpcomn.gov/35/Services) advertises the public GIS Hub and public view/download. [2026 fee schedule](https://www.lqpcomn.gov/DocumentCenter/View/758/2026-Fee-Schedule), page 3 visually verified, charges $50 for non-parcel GIS requests; enhanced requests actual cost. General system queries and land record products are distinct. Indexed text of [June 2 administrator memo, page 46](https://www.lqpcomn.gov/DocumentCenter/View/899/Full-Agenda-Packet-6226#page=46) reports 2023 modernization authorization, early-2026 completion, former Lyon-hosted GeoMoose and $58,772.04 project cost. Original PDF could not be opened for screenshot, and final board decision is unverified. County [Highway page](https://www.lqpcomn.gov/192/Highway) lists Chris Pauly as Assistant Engineer; memo identifies GIS Coordinator appointment, current role should be confirmed before updating contacts.

Native FeatureServer 29 fields, native MapServer 30, both WKID 103744 with exact extent; native item created Nov 9 2026, no data-edit timestamp. Hosted 88 fields and item modified Nov 9 2026, but dataLastEditDate June 3 2020. Owner/taxpayer schema differs; state population 8,628 owner and 8,628 taxpayer out of 8,876; not evidence those names are identical. The [public web map](https://www.arcgis.com/sharing/rest/content/items/cb178fd8fbbb48038ea375e7bd450e1d/data?f=json) references native MapServer/0 while carrying the hosted item ID. Do not apply hosted date/count to native MapServer or assume exact equivalence of native Map/Feature endpoints. Public hosted item terms contain as-is/no warranty and geographic liability-exclusion qualification. Preserve existing free published classification for now; investigate actual native vintage, dataset scope, distinct PINs, board decision, acquisition terms and update frequency before enrollment or a comprehensive closure.

## Red Lake

Official viewer [web map](https://www.arcgis.com/home/item.html?id=4bbf601a67f044acaeceeaf0c4585d36) identifies RLC_TaxParcelViewer/MapServer; public viewer layer 0 metadata: 34 fields, ArcGIS 10.9.1. State population: 267 owner (6.36%) and 3,873 taxpayer (92.21%) of 4,200. Native joined field names separately identify owner, taxpayer and tax year; no population counts or tax-year values queried. Do not send arbitrary qualified identifiers through the existing safe SQL identifier helper; design and test source-specific support if additional authorization and need are established. The viewer disclaimer is as-is/no warranty with geographic qualification; public viewer and query capability do not establish free bulk distribution. Earlier Public/MapServer/26 remains historical inventory, not revalidated. Full fee schedule, native vintage, authoritative product scope, unique PINs and policy review remain open. No change to current classification or monitoring decisions in this draft.

## Roseau follow-up

Owner-authorized R-69 cutover configuration completed December 7. Public county directory revision 2 displays the new Atlas REST link and retains explicit unresolved bulk/reuse terms. Obsolete source disabled; new limited metadata/count source enrolled through county editor. Separate source identity and historical evidence preserved. First normal scheduled cloud observation and retirement/public aggregate readback are pending. No manual extra check requested. [Public profile](https://gis-watchtower.clear-parcel.com/county-snapshot.json?slug=roseau). Previous preflight notes describe historical state, not current configuration. No production credential or deployment details included here.

## Proposed next steps

1. Prefer Lac qui Parle native product for further currency research, keeping hosted publication available with explicit age qualification; confirm actual data vintage, PIN counts and source-specific rights before regular enrollment.
2. Preserve Red Lake native viewer identity and owner/taxpayer distinction; obtain tax-year/currency evidence and resolve fees and bulk-use terms; no automatic source enrollment.
3. Verify Roseau next regular run and publicly observed source retirement; do not restart old service to force rollback.
4. Continue remaining older vintages and no-path counties. All county records and eligibility rules outside these two inventory updates remain unchanged; earlier pending research evidence still requires primary-source reconciliation before merge acceptance.
