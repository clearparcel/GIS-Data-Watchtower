# v0.7.3 maintenance candidate

Prepared December 30, 2026. [v0.7.2](release-v0.7.2.md) remains deployed.
This candidate requires separate merge and deployment approval.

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
