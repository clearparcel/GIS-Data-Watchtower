# v0.7.3 maintenance release

Deployed December 30, 2026. [PR #322](https://github.com/clearparcel/GIS-Data-Watchtower/pull/322)
merged as `e23aee9665d611432e92502298a00de459a2fd7e`.
The [GitHub release](https://github.com/clearparcel/GIS-Data-Watchtower/releases/tag/v0.7.3)
uses that commit and supersedes [v0.7.2](release-v0.7.2.md).

## County Editor

Opening a county and reading publication status leave storage unchanged.
The editor compares the saved revision and eligible sources with enrollment.
Use **Retry updates** or **Retry publication** to apply pending work from
the saved record. See the [editor guide](county-editor-guide.md) and
[ADR 0002](adr/0002-explicit-county-recovery.md).

Status checks use one saved revision and report continued contention as
unavailable. Private-only saves preserve earlier publication retries.
Competing edits can only narrow the set of checks until a winning save is
applied. Stops block delayed enrollment even when the county has no registry
entry yet. An interrupted save now prompts the editor to recover that save
before retrying regular checks.

When a manual retry returns a different revision, the editor warns that
the displayed form is stale. It preserves unsaved edits and offers a comparison
with the latest saved record.
See the synthetic retry message [before](images/v073-revision-before.png)
and [after](images/v073-revision-after.png) this change.

Compare the editor [before](images/v073-retry-before.png) and
[after](images/v073-retry-after.png) the fix for a pending publication
followed by a private-only save. Both views use synthetic data.

## Directory health and recovery

When a configured directory refresh fails, the private dashboard warns
whether it is showing packaged research or the last synchronized copy.
Its health endpoint reports directory status separately and returns 503
if either the aggregate or directory refresh failed. A successful refresh
clears the corresponding warning.

Compare the synthetic dashboard [before](images/v073-before.png) and
[after](images/v073-after.png) a failed initial directory read.

Neither a county publication nor an enrollment update can rebuild a missing
shared object. Verify [shared storage](county-directory-contract.md#shared-storage)
before rollout. A missing registry can block a save before the private write.
If publication fails after a private save, recover the complete directory
and retry the saved update. No schema, provider cadence or schedule change
is required.

## Deployment verification

[Main CI](https://github.com/clearparcel/GIS-Data-Watchtower/actions/runs/52870414056)
passed. The version preflight confirmed the change from v0.7.2 to v0.7.3.
All 80 isolated county and dashboard tests passed inside the production image.
The shared storage check passed.

All four services received 100% of traffic on their new revisions. The public
dashboard reported an available directory. The signed-in private dashboard
and editor displayed the expected build. Aitkin showed a published record
with Save and Discard disabled. These checks left saved data unchanged.

The three scheduled job definitions use the same application image. No job
was started manually. The first scheduled publisher run on v0.7.3 succeeded
and the public dashboard refreshed. The Roseau provider check failure predates
this release. The daily worker and weekly digest await their regular runs.

## Container security review (December 30, 2026)

The production image scan reported two Critical and nine High advisories
for operating system packages. All 11 also appeared in the v0.7.2 scan.

An independent review confirmed that both Critical advisories affected
the same Perl module, which was absent from the deployed image. Other findings
involved absent components, features outside Watchtower's normal use,
or libraries that require continued monitoring. The static review found
no confirmed exploitable path through Watchtower. It did not include
runtime exploit testing.

At the time of review, the scanner listed no fixes for these 11 findings
in the image's supported Debian release. Watchtower retained the packages
needed for compatibility. Routine maintenance will include checking for
supported updates and reassessing findings as fixes become available or
application usage changes.
