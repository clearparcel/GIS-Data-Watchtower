# 0002. Require an explicit action to reconcile a saved county

- Status: Accepted for the v0.7.3 candidate
- Date: 2026-12-30
- Supersedes [ADR 0001](0001-status-read-reconciles-county-enrollment.md)

## Decision

Opening a county must be safe for a read-only inspection. Its status request
compares the saved revision and eligible sources with the validated registry.
It never applies enrollment changes. The browser does not schedule a retry.
Only a save or explicit authenticated retry can reconcile a saved record.

## Consequences

A pending update can persist until an operator acts. Keep the retry control
visible for pending updates and distinguish unavailable storage from success.
Preserve revision checks and the pre-save removal safeguard. A single record
cannot reconstruct other counties or their removal history. Require explicit
[initialization or recovery](../county-directory-contract.md#shared-storage) if shared data is missing.
