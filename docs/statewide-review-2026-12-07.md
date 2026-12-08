# Statewide Watchtower currency screening ? December 7, 2026

Published snapshot: https://gis-watchtower.clear-parcel.com/snapshot.json; snapshot created 2026-12-07T13:22:46.901979+00:00; parcel observation 2026-12-07T11:02:05.809808+00:00. MnGeo November 17 publication: https://www.arcgis.com/sharing/rest/content/items/69148d3959194a05a23964cc60f6517b/info/metadata/metadata.xml?format=default&output=html

All 87 counties compared with candidate research registry. 60 statewide parcel counties; 2,714,537 polygons. Registry, observed membership and public approval mismatches: 0. This is a parcel coverage/currency screening, not an independent provider review or a claim that county acquisition terms are current. Earlier October reviews do not exclude a county from this 66-county screening.

## September corrections

| County | Standard field | Populated | Records | Percent |
| --- | --- | ---: | ---: | ---: |
| St. Louis | STATE_PIN | 186,323 | 186,323 | 100.00% |
| Murray | OWNER_NAME | 10,212 | 10,214 | 99.98% |

Murray TAX_NAME is a measured zero (0 of 10,214); do not substitute OWNER_NAME. Murray EXP_DATE is unpopulated; use dated acquisition metadata, not snapshot date. Field population is not proof of identifier uniqueness, name semantics or boundary accuracy. No source feature records retrieved.

## Follow-up queue

14 of 66 remaining counties lack a parcel monitoring path: Beltrami, Blue Earth, Faribault, Goodhue, Kandiyohi, Le Sueur, Lincoln, Martin, Nicollet, Nobles, Redwood, Rock, Swift, Watonwan. This does not establish that county data are unavailable. Existing holds, refusals and opt-in distinctions remain authoritative.

7 of 66 have a statewide acquisition date older than 120 days (triage threshold, not an SLA or an automatic failure):

| County | Acquisition date | Age days |
| --- | --- | ---: |
| Red Lake | 2025-10-22 | 411 |
| Lac qui Parle | 2025-12-10 | 362 |
| Fillmore | 2026-07-09 | 151 |
| Jackson | 2026-07-09 | 151 |
| Carlton | 2026-07-16 | 144 |
| Mower | 2026-08-06 | 123 |
| Pipestone | 2026-08-06 | 123 |

First investigate Red Lake and Lac qui Parle acquisition lag, then other older county vintages and coverage gaps. Investigate each no-path county through official policy, publication and correspondence evidence; do not activate held sources. Direct-only counties require separate source-vintage checks; a responding check is not a currency certification. Roseau is the only reported source error in the snapshot; keep open and preserve backoff.

## First targeted currency follow-ups (metadata only)

- Red Lake: the [official county site](https://redlakecounty.gov/) links its ArcGIS organization. The county-owned [Tax Parcel Viewer web map](https://www.arcgis.com/home/item.html?id=4bbf601a67f044acaeceeaf0c4585d36) identifies `https://gismap.redlakecounty.gov/arcgis/rest/services/RedLake/RLC_TaxParcelViewer/MapServer`. This is a viewer source lead, not approval for automated extraction or evidence of underlying data currency. No feature query, county server request or permission change was performed. An older separately indexed internal-named service was not queried or accepted as a public product.
- Lac qui Parle: the [county services page](https://www.lqpcomn.gov/35/Services) explicitly links a public view/download [GIS Hub](https://opendata-lqpgis.hub.arcgis.com/). Its [county-associated Hub item](https://www.arcgis.com/home/item.html?id=1dee069511294d97b11e46e3aece9fff) contains an as-is/no-warranty disclaimer, including not using linework as a survey substitute. Exact parcel product, source export date and acquisition terms remain to verify. Do not equate Hub item modification with parcel data currency.
- A targeted Hostinger correspondence search (Inbox, Terms, Sent) returned no matches for either county name. This is not evidence of consent or refusal. Both detailed investigations remain open.

## Remaining 66 county screening records

Address and road columns show public opt-in / NG911 contribution, separately from observed features; ? means metadata unavailable. Research complete is the published profile flag, not this review completion. Catalog refresh date is November 9 for the screened county rows. Counts and dates are dated evidence, not static replacements for live values.

| County | Status | Monitoring path | Parcel opt-in | MnGeo acquisition | Age days | State parcel records | Address opt-in / NG911 | Road opt-in / NG911 | Published research complete |
| --- | --- | --- | --- | --- | ---: | ---: | --- | --- | --- |
| Anoka | ok | mngeo-open | yes | 2026-11-02 | 35 | 140221 | yes/yes | yes/yes | yes |
| Becker | ok | mngeo-open | yes | 2026-10-21 | 47 | 35759 | yes/yes | yes/yes | no |
| Beltrami | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Benton | ok | mngeo-open | yes | 2026-09-15 | 83 | 20313 | yes/yes | yes/yes | no |
| Blue Earth | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Carlton | ok | mngeo-open | yes | 2026-07-16 | 144 | 34068 | yes/yes | yes/yes | no |
| Carver | ok | mngeo-open | yes | 2026-11-02 | 35 | 47886 | yes/yes | yes/yes | yes |
| Cass | ok | mngeo-open | yes | 2026-09-15 | 83 | 51689 | yes/yes | yes/yes | no |
| Chippewa | ok | mngeo-open | yes | 2026-08-18 | 111 | 11964 | yes/yes | yes/yes | no |
| Chisago | ok | mngeo-open | yes | 2026-11-09 | 28 | 30069 | yes/yes | yes/yes | no |
| Clay | ok | mngeo-open | yes | 2026-11-09 | 28 | 31478 | yes/yes | yes/yes | no |
| Clearwater | ok | mngeo-open | yes | 2026-08-31 | 98 | 9791 | yes/yes | yes/yes | no |
| Cook | ok | mngeo-open | yes | 2026-10-09 | 59 | 12699 | yes/yes | yes/yes | no |
| Crow Wing | ok | mngeo-open | yes | 2026-10-15 | 53 | 75417 | yes/yes | yes/yes | no |
| Dakota | ok | mngeo-open | yes | 2026-11-02 | 35 | 154315 | yes/yes | yes/yes | yes |
| Faribault | needs-source | none | no | — | - | - | yes/yes | yes/yes | no |
| Fillmore | ok | mngeo-open | yes | 2026-07-09 | 151 | 20917 | yes/yes | yes/yes | yes |
| Goodhue | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Grant | ok | mngeo-open | yes | 2026-08-11 | 118 | 7723 | yes/yes | yes/yes | no |
| Hennepin | ok | mngeo-open | yes | 2026-11-02 | 35 | 447044 | yes/yes | yes/yes | yes |
| Houston | ok | mngeo-open | yes | 2026-10-28 | 40 | 16748 | yes/yes | yes/yes | yes |
| Hubbard | ok | county-direct | no | — | - | - | no/yes | no/yes | no |
| Isanti | ok | mngeo-open | yes | 2026-09-15 | 83 | 23889 | yes/yes | yes/yes | no |
| Itasca | ok | mngeo-open | yes | 2026-09-28 | 70 | 80693 | yes/yes | yes/yes | yes |
| Jackson | ok | mngeo-open | yes | 2026-07-09 | 151 | 11035 | yes/yes | yes/yes | no |
| Kandiyohi | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Lac qui Parle | ok | mngeo-open | yes | 2025-12-10 | 362 | 8876 | yes/yes | yes/yes | no |
| Lake | ok | mngeo-open | yes | 2026-10-16 | 52 | 47147 | yes/yes | yes/yes | yes |
| Le Sueur | needs-source | none | no | — | - | - | yes/yes | yes/yes | no |
| Lincoln | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Lyon | ok | mngeo-open | yes | 2026-09-16 | 82 | 16403 | yes/yes | yes/yes | no |
| Mahnomen | ok | county-direct | no | — | - | - | no/yes | no/yes | no |
| Marshall | ok | mngeo-open | yes | 2026-08-31 | 98 | 15484 | yes/yes | yes/yes | no |
| Martin | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| McLeod | ok | mngeo-open | yes | 2026-09-15 | 83 | 20477 | yes/yes | yes/yes | no |
| Meeker | ok | county-direct | no | — | - | - | yes/yes | yes/yes | no |
| Morrison | ok | county-direct, mngeo-open | yes | 2026-11-02 | 35 | 30113 | yes/yes | yes/yes | yes |
| Mower | ok | mngeo-open | yes | 2026-08-06 | 123 | 22956 | yes/yes | yes/yes | no |
| Nicollet | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Nobles | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Otter Tail | ok | mngeo-open | yes | 2026-11-04 | 33 | 67309 | yes/yes | yes/yes | no |
| Pennington | ok | mngeo-open | yes | 2026-10-13 | 55 | 10487 | no/yes | no/yes | no |
| Pipestone | ok | mngeo-open | yes | 2026-08-06 | 123 | 8359 | yes/yes | yes/yes | no |
| Polk | ok | mngeo-open | yes | 2026-09-01 | 97 | 28901 | yes/yes | yes/yes | no |
| Pope | ok | mngeo-open | yes | 2026-11-02 | 35 | 14032 | yes/yes | yes/yes | no |
| Red Lake | ok | mngeo-open | yes | 2025-10-22 | 411 | 4200 | no/yes | no/yes | no |
| Redwood | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Renville | ok | mngeo-open | yes | 2026-11-02 | 35 | 16175 | yes/yes | yes/yes | no |
| Rock | needs-source | none | no | — | - | - | yes/yes | yes/yes | no |
| Scott | ok | county-direct, mngeo-open | yes | 2026-11-02 | 35 | 61696 | yes/yes | yes/yes | yes |
| Sherburne | ok | mngeo-open | yes | 2026-09-08 | 90 | 44761 | yes/yes | yes/yes | no |
| Sibley | ok | county-direct | no | — | - | - | no/yes | no/yes | no |
| St. Louis | ok | mngeo-open | yes | 2026-11-04 | 33 | 186323 | yes/yes | yes/yes | no |
| Steele | ok | mngeo-open | yes | 2026-11-02 | 35 | 20217 | yes/yes | yes/yes | yes |
| Stevens | ok | mngeo-open | yes | 2026-08-12 | 117 | 8158 | yes/yes | yes/yes | no |
| Swift | needs-source | none | no | — | - | - | no/yes | no/yes | no |
| Todd | ok | county-direct | no | — | - | - | no/yes | no/yes | no |
| Traverse | ok | mngeo-open | yes | 2026-11-04 | 33 | 6248 | no/yes | no/yes | no |
| Wabasha | ok | county-direct, mngeo-open | yes | 2026-11-04 | 33 | 17323 | yes/yes | yes/yes | yes |
| Wadena | ok | county-direct | no | — | - | - | no/yes | no/yes | no |
| Waseca | ok | mngeo-open | yes | 2026-09-17 | 81 | 12345 | yes/yes | yes/yes | yes |
| Washington | ok | mngeo-open | yes | 2026-11-02 | 35 | 119096 | yes/yes | yes/yes | yes |
| Watonwan | needs-source | none | no | — | - | - | yes/yes | yes/yes | no |
| Wilkin | ok | mngeo-open | yes | 2026-08-11 | 118 | 8571 | no/yes | no/yes | no |
| Wright | ok | mngeo-open | yes | 2026-09-22 | 76 | 75988 | yes/yes | yes/yes | yes |
| Yellow Medicine | ok | mngeo-open | yes | 2026-11-03 | 34 | 10780 | yes/yes | yes/yes | no |

## Implementation boundary

Candidate owner/taxpayer reporting distinguishes explicit standardized fields and direct source field-name candidates. A direct check retains its existing one-name-query budget, preferring an explicit owner candidate and otherwise taxpayer; it does not infer owner from a taxpayer or ambiguous owner ID/address. No production changes, no new county-provider calls, and no claims of legal ownership. Full detailed review and validation of unreviewed county-native policies, REST identities, fees, contacts, and supplemental products remain outstanding.
