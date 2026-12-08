# GIS Data Watchtower v0.7.0 - coordinated release candidate

Source candidate only; not deployed, tagged or published as a GitHub Release. The owner approved the minor version for backward-compatible capabilities. The last recorded deployment is v0.6.3 (November 29, 2026); verify actual live identity before promotion.

## Scope and evidence

- [#308](https://github.com/clearparcel/GIS-Data-Watchtower/pull/308): enforce patched Debian OpenSSL and Alpine BusyBox packages in existing pinned images, without weakening scans or privileges.
- [#312](https://github.com/clearparcel/GIS-Data-Watchtower/pull/312): separate MnGeo county opt-in observation from statewide publication, direct access and monitoring authority; 87 canonical county identities, bounded attribute-only query, validated public status projection and retained observation history. On December 8 the owner confirmed verbal permission for the discussed bounded monitoring and attributed reporting; see [scope and separate enrollment gate](county-participation.md). No enrollment is included in this candidate.
- [#313](https://github.com/clearparcel/GIS-Data-Watchtower/pull/313): integrated December county research and reporting changes from #304-307 and #309-311, preserving all seven original heads in main ancestry. 24 county records changed, 21 received December review dates; existing monitoring decision labels unchanged. Either-side road associations with unique statewide denominators, separate owner/taxpayer field population, source identity and permission display reconciliation, Roseau replacement evidence and Lac qui Parle/Red Lake currency comparisons. See [implementation ledger](county-research-update-2026-12-06.md), [statewide screening](statewide-review-2026-12-07.md) and [Roseau follow-up](lqp-red-lake-currency-2026-12-07.md). Historical observations are not fresh production acceptance.
- [#297](https://github.com/clearparcel/GIS-Data-Watchtower/pull/297): reconcile the v0.6.3 deployment record without claiming deployment of newer source changes.

Integrated application source at `1786f446bf26f786c01b5f28700660d0631df8fe` has the same tree as the corrected #313 review head `b6f957e52161452eee89422fee2bae20e8c46665`. [Exact-head CI](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/48118883901) passed all seven jobs. The original integrated local suite ran 1,371 tests, no errors or failures, four skipped; the subsequent delta was documentation only. [Independent follow-up review](https://github.com/clearparcel/GIS-Data-Watchtower/pull/313#issuecomment-7525306494) approved the corrected head. Three nonblocking limitations remain: corroborate Dodge publication directly, extend scoped endpoint-identity reconciliation only with appropriate evidence, and verify county research claims against their external sources. Full county research, exact approval mapping and live Roseau recovery are not declared complete.

## Preliminary version check

On December 8, the read-only version preflight passed: deployed v0.6.3, candidate v0.7.0. This is preliminary evidence, not production rollout authorization or final preflight.

## Acceptance checklist (all release gates remain pending until recorded)

- [ ] Exact versioned source CI and independent review of the release delta; verify clean source and build provenance.
- [ ] Verify public version with `python scripts/check_release_version.py` before coordinated rollout; repeat at promotion if evidence is no longer current.
- [ ] Build immutable preview and production candidates only under the approved release procedure; check package version, nonroot processes, installed OS package floors, both enforcing image scans and supply-chain evidence.
- [ ] Isolated staging only: load synthetic or authorized test state and verify public/authorized private surfaces, scanner clean/unsupported/EICAR fixtures, storage isolation and rollback rehearsal. Verify all 87 county profiles, CSV/XLSX/PDF and statewide JSON, road unique totals versus county associations, legacy attribution labels, zero versus unknown, and endpoint evidence gates.
- [ ] Validate MnGeo participation with a synthetic fixture, including 87 identities, 61/60 dated discrepancy scenario, secondary FIPS warnings, stale/retained behavior, invalid response rejection and absence of parcel records, free-text notes or raw private links. Verify source attribution and all displayed status semantics; preserve unconfirmed labels rather than infer meaning.
- [ ] Separately authorize and validate the private enrollment plan for the participation layer: fixed URL/fields, no geometry, existing daily cadence and cloud execution profile, provider backoff, no other source or schedule changes. Keep disabled until operational approval. Do not treat verbal source permission as production approval. Verify current production registry/worker receipts where unresolved; do not infer enrollment or Roseau recovery from research.
- [ ] Record private rollback targets, configuration comparisons and service/job acceptance criteria; verify all affected surfaces and immutable identities. Keep private operational details out of the public repository.
- [ ] Obtain explicit owner production approval; promote vetted images and approved configuration only, preserve existing schedules, verify live footer, health, access boundaries, ordinary scheduled publication and provider observation. If a gate fails, stop and follow the approved rollback procedure.
- [ ] Record actual deployment evidence and publish tag/GitHub Release only after successful acceptance, per [release policy](release-policy.md).

No production access, write, deployment, provider polling, staging rollout, source enrollment, new cadence or security exception is authorized by this document.
