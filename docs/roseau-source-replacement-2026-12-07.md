# Roseau parcel-source incident and replacement candidate ? December 7, 2026

Owner approved R-57 through R-67. Development candidate only. The old scheduled source remains unchanged until separately approved production retirement/replacement. Roseau's full county research remains open.

## Verified evidence

- Original source `mn-roseau-parcels-direct`: `https://gis.co.roseau.mn.us/arcgis/rest/services/TaxParcels/FeatureServer/0`. November 30 11:02:06 UTC success, HTTP 200, 16,011 polygons, ArcGIS 11.5, WKID 103774. Seven daily scheduled reports December 1?7 record `PermanentProviderError: ArcGIS provider refused request (code 404)` (application error, not a proven HTTP status). December 7 attempt 1, elapsed 210 ms. No extra request to former endpoint.
- [Public services directory](https://gis.co.roseau.mn.us/arcgis/rest/services?f=pjson): HTTP 200, currentVersion 11.5; root services County_Ditches, Ditches_Old, DNR_Layers (FeatureServer and MapServer), ExportWebMap, Internal_Data_Layers, ParcelPolygons, Public_Data_Layers, RoseauCountyHillshade, Utility_Data. Folders Atlas, Elevation, EmergencyManagement, SoilsTools, Utilities. No request to internal-named service. Former TaxParcels service absent from root listing; absence does not establish county intent or physical server migration.
- Official [Online Atlas](https://gis.co.roseau.mn.us/portal/apps/webappviewer/index.html?id=30edc8d9ad244176a9c48643e1ee4276) application item created 2023-03-14, modified 2023-12-20; [web map configuration](https://gis.co.roseau.mn.us/portal/sharing/rest/content/items/03f3f4b313be4821920ad8ce9e472f0d/data?f=json) references Public_Data_Layers MapServer and layer 0 for Parcel Snapping. Web map item modified 2026-02-13. Public Data Layers item created 2023-03-05, modified 2024-01-03 (UTC). ParcelPolygons item created/modified 2024-06-04. These are item dates, not data-edit dates.
- Preferred layer `https://gis.co.roseau.mn.us/arcgis/rest/services/Public_Data_Layers/MapServer/0`: HTTP 200 metadata, TaxParcels polygon, Query/Map/Data, statistics and distinct supported, WKID 103774. Extent exactly matches November 30: (438455.88637284935, 98595.73659579456, 755962.8215805441, 267188.84715281427). One owner-approved count-only query 2026-12-07 13:40:21 UTC returned HTTP 200, count 16,011, 15-byte response, no features. Same count and extent do not prove record-level identity.
- Secondary layer `https://gis.co.roseau.mn.us/arcgis/rest/services/ParcelPolygons/MapServer/0`: HTTP 200 metadata, same substantive field names, polygon WKID 103774. No current count requested. Not the retrieved Atlas parcel reference. Both expose PIN, DotPIN, TaxName, tax address components, physical address, acreage, legal and PLSS fields; TaxName is a taxpayer candidate, not proof of legal ownership. No separately named owner field or data-edit timestamp verified.
- [Official request policy and fee schedule](https://www.roseaucountymn.gov/how_do_i/downloads.php) dated October 7, 2026 visually verified. Formal requests in writing; inspection free, most requested copies at actual cost, no fixed parcel-specific fee found. Public item licenseInfo blank. No explicit prohibition of the already-published count-only route located, but unrestricted bulk acquisition/reuse and applicability of formal request policy to recurring REST monitoring unresolved. No provider assent or refusal inferred. No new emails.

## Proposed replacement (disabled design, not a deployed registry)

| Setting | Proposed value |
| --- | --- |
| County / category | Roseau / Parcels |
| Source name | Roseau County TaxParcels - Public Atlas |
| Public layer | https://gis.co.roseau.mn.us/arcgis/rest/services/Public_Data_Layers/MapServer/0 |
| Source identity | New unique enrollment ID assigned by supported county editor; never reuse `mn-roseau-parcels-direct` |
| Adapter | Numbered ArcGIS layer |
| Scope | Layer metadata and one record count only |
| Enabled | No, pending explicit operator enrollment and production authorization |
| Profile / cadence | Existing approved cloud daily cadence if review supports cloud access; no new schedule |
| Expected geometry | esriGeometryPolygon |
| Historical 16,011 | Comparison context only, not seeded runtime baseline or new provider timestamp |
| Secondary | ParcelPolygons/MapServer/0, no activation |

Use documented `docs/county-source-monitoring.md` enrollment path; operator selection, dated policy review and no known conflicting restrictions are prerequisites. County affirmative permission is not universally required for editor-enrolled public REST metadata and count checks where policy is silent, but the actual October request-policy scope must be assessed explicitly. Do not manufacture approval, change terms holds or bypass backoff. If formal policy applicability remains uncertain, keep enrollment disabled and seek county clarification. No separate broad query or bulk download. Confirm current authorized operator configuration and archive old source history before retirement; remove/disable the old source only via separately approved deployment-registry change. Preserve ordering/retirement safeguards; no inventory-shrink override. Verify the old source cannot be resurrected by late reports. New observation must not inherit old source schema, count, success time or alert recovery identity. Retire old incident as superseded only with evidence; report new source success separately. Normal publication must demonstrate fresh metadata and count, correct source ID, no duplicate active paths, and no false implication of statewide coverage. Rollback is restoration of the approved prior configuration, not bypassing provider denial; do not resume failed polling merely to force green status.

## Approval disposition

R-57?R-65 recorded in registry and this ledger. R-66 count-only validation completed. R-67 proposed configuration prepared; operational cutover not authorized or performed. Historical alternate counts are unverified leads, not current measurements. Existing county monitoring object is unchanged in this candidate; both new inventory rows are not-assessed with no monitored source ID. Other 86 county records unchanged. Exact source equivalence, native data vintage, policy interpretation, direct bulk distribution, GIS Committee records, and production acceptance remain open.
