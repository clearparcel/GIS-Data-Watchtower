# County participation monitoring

Merged dormant source functionality (PR #312); deployed in v0.7.0 on December 8, 2026, but not enrolled. The production registry and public unavailable state were verified after rollout. The public experience
[Data Availability and Opt-In Status for Minnesota Counties](https://experience.arcgis.com/experience/edab1eeaa70b42cfb188530579c20fa9/)
uses [feature layer 0](https://services.arcgis.com/9OIuDHbyhmH91RfZ/arcgis/rest/services/county_opendata_ExportFeatures/FeatureServer/0)
(ArcGIS item 64feaa6c8a98486695d5fbb64c6c56e3).

## Dated reconciliation

On 2026-12-08 a public attribute-only query returned 87 counties:
parcels 61 Yes/26 No, address points 60 Yes/27 No, roads 59 Yes/27 No/1 On Hold,
emergency service zones 60 Yes/27 No. Enterprise database status returned
76 Yes, 10 MESB, 1 No; preserve MESB verbatim until its semantics are reviewed.
These are observations, not constants. The statewide parcel compilation item
69148d3959194a05a23964cc60f6517b listed 60 counties and a count-only Meeker
polygon query returned zero. The metadata layer had a November 9 run date,
Meeker approval false and no acquisition date. The public Watchtower snapshot
reported 60. The Meeker opt-in date is unknown; opt-in is not publication.

The October 6 committed parcel-access inventory records the then-published
59 counties. Keep dated evidence; do not overwrite county-direct policies,
monitoring permissions or publication flags from participation alone.
December county research changes from PRs #304-307 and #309-311 were integrated through merged PR #313 and the v0.7.0 application was deployed on December 8. Research entries and participation opt-ins do not imply new source enrollment or fresh provider observations.

## Enrollment gate

Public queryability and the feature item's empty license text do not by
themselves settle permission to monitor and republish derived statuses.
The public item XML metadata also returned empty resource-constraint and
use-limitation elements on December 8. The related Commons county open-data
status dataset has its own CC0 metadata; that does not establish a license
for this distinct participation layer. The layer reported a data edit time
of 2026-11-24 15:35 UTC; that is not an opt-in decision date.
On December 8, 2026, the ClearParcel owner confirmed that MnGeo granted
permission verbally during that morning's meeting. This is an owner-reported
authorization, not a written license or an independently inspected meeting
record. Apply it only to the discussed participation-layer monitoring and
attributed derived-status reporting: one bounded daily attribute-only query,
no geometry or parcel records, with the existing backoff and source attribution.
The exact wording of the verbal authorization is not independently available.
Do not infer blanket commercial rights, permission for other services, or
authority to change production configuration from this record.
The source-specific permission gate is satisfied on that basis; release
acceptance and explicit operator enrollment remain separate. Example
private-registry entry (disabled; do not enable yet):

```json
{
  "id": "mn-county-data-participation",
  "name": "MnGeo County Data Availability and Opt-In Status",
  "provider": "MnGeo",
  "category": "Reference",
  "kind": "arcgis_county_catalog",
  "url": "https://services.arcgis.com/9OIuDHbyhmH91RfZ/arcgis/rest/services/county_opendata_ExportFeatures/FeatureServer/0",
  "enabled": false,
  "execution_profiles": ["cloud"]
}
```

After separate enrollment approval, use the existing daily provider run.
The adapter uses the existing bounded transport/backoff mechanism, fixed
URL and attribute allowlist. Exactly 87 canonical names and matching primary text FIPS
are required, with no duplicates or unrecognized flag values. A separate
numeric County_FIPS is evidence only: a mismatch produces a quality warning,
not a join-key substitution. A live check on December 8 found Lake of the
Woods (077 versus 081), Le Sueur (079 versus 077), and Lincoln (081 versus
079). The canonical names and primary text FIPS agree for those counties. Incomplete
or truncated data fails; last valid records and observation time are
retained. County/field changes enter the existing tracked-value history.
The public projection revalidates the complete set and allows only canonical
names, FIPS and status flags. No geometry, free-text notes, raw links or
private data are republished. A separate Counties card and snapshot JSON
show opt-ins and discrepancies against the independently observed parcel
county list, with both timestamps. No observation means unavailable, not zero.

## Repository currency review (2026-12-08)

On December 8 the live public dashboard footer reported v0.6.3, while
main's release documentation still reported v0.6.2. This discrepancy was
reconciled on the existing release-record branch (PR #297), preserving
the November 29 release evidence and newer security and dormant feature
records. The public footer does not independently verify the versions of
private services or workers.

The current security patch #308 is on main but production acceptance is not
established by source merge. Preserve release history as history. The October
59-county research counts and date-stamped example are historical; separate
from the current 60 published and 61 opt-in observations. Remove stale
duplicated hold lists from operational instructions and continue deriving
counts from validated state. The November 18 user guide screenshots are
dated, not current UI proof; refresh after the next validated deployment.
The December county research PRs overlapped the committed inventory and
were subsequently reconciled through PR #313. Preserve that review history. Main at
a818829522c4e002ba8d3537be02cccac402d86e has 85 review dates on October 5-6,
one on October 14 and one on November 5. The December 8 public snapshot
retains the same legacy county-direct classifications, but also contains
six published county-directory records. Legacy research-complete flags
(83 records) and stricter composed profile completeness (15) describe
different scopes and must not be conflated. Do not treat an unmerged
December research PR as published evidence.

## Candidate validation and handoff

Base: a818829522c4e002ba8d3537be02cccac402d86e. Isolated feature branch:
feature/mngeo-participation-20261208. Implementer: ChatGPT; independent
Claude Sonnet CLI review approved the original [PR #312](https://github.com/clearparcel/GIS-Data-Watchtower/pull/312)
head [baf0ea2366a6ba8135b13496b58a2b4a57237a31](https://github.com/clearparcel/GIS-Data-Watchtower/pull/312/commits/baf0ea2366a6ba8135b13496b58a2b4a57237a31)
with three nonblocking P3 notes; [review receipt](https://github.com/clearparcel/GIS-Data-Watchtower/pull/312#issuecomment-7524016908).
The PR was subsequently squash-merged as
[c9d4a116ce6becfa544de4c7a894fe8df56ec22f](https://github.com/clearparcel/GIS-Data-Watchtower/commit/c9d4a116ce6becfa544de4c7a894fe8df56ec22f).
GitHub PR metadata confirms both identities; the original reviewed head is
not an ancestor of main merely by virtue of a squash merge. This receipt
does not constitute independent approval of the later integrated PR #313. The approved CCE memory revision
was not available through the connected tools; repository instructions,
live public sources and owner-directed scope were used, without treating
historical context as current deployment authority.

The first live adapter validation rejected real data because it assumed
enterprise status was binary and both FIPS fields agreed. The final
read-only live adapter validation accepted 87 records and 61 parcel
opt-ins, correctly warning on the three secondary FIPS conflicts.
The initial full test suite exposed compatibility and repeated GAC
projection regressions, which were corrected. Final local Windows
unittest suite with Node 24 required: 1,349 tests run, zero failures/errors,
four skipped. Nine new participation tests passed, including truncation,
duplicate/invalid identity, unexpected status, secondary FIPS conflict,
bounded request, failure retention/recovery, change detection, sanitized
public projection and refusal to use a direct feed as statewide coverage.
Compilation, documentation synchronization and git diff checks passed.
No registry enrollment, production write, deployment, or workflow
dispatch was performed.

## Remaining gates

Preserve the owner-confirmed verbal permission and bounded attribution scope.
Verify all availability flag semantics and actual live release version.
PR #313's integrated exact-head CI and independent follow-up review passed;
its merge preserved the original county-stack commits. Review and test the
versioned release candidate, then separately approve registry enrollment,
production deployment and acceptance. Expand policy years, source links,
notes, CSV/XLSX, county detail, and road/address/ESZ publication reconciliation
only after validating their meanings, safety and reuse terms. Do not start
new county deployments on the basis of participation.
