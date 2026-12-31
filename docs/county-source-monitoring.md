# County editor sources in regular Watchtower checks

Available in v0.5.0. The production cloud worker is connected to the enrollment
registry with verified read access to that exact object. Future production
configuration or scheduling changes still require approval.

The county editor can enroll a direct GIS service or data file in the existing
regular worker run. Public access links remain useful without enrollment. A new
check requires an explicit **Include this source in regular checks** selection,
open data access, reviewed use restrictions, a dated review of available policy
information, and confirmation that no restriction is known for the bounded
check. The public terms link is optional. A county's affirmative permission is
not required for a public ArcGIS REST layer when the policy is silent; a specific
county policy or employee stop request and any cease-and-desist are recorded as
a hold. Existing fee, license, request and other explicit terms conflicts remain
held. Direct file-update checks continue to require affirmative county permission.
Its response date is optional; a private reference is required when permission
is recorded. A public permission link is optional.

Supported service links identify a numbered ArcGIS FeatureServer or MapServer
layer. Browser `f=json` and `f=pjson` parameters are removed from the polling
endpoint; filters and other query parameters are rejected. The worker reads
layer metadata and one record count. It does not query feature attributes or
geometry. Direct file links must end in `.zip`, `.gpkg`, `.geojson`, `.json`, or
`.csv`; their check uses HEAD for update headers without downloading the file.
Viewer pages, generic portals, service roots, credential-bearing URLs and
nonpublic URLs cannot be enrolled through this path.

### Public destination checks (v0.5.1)

Deployed in v0.5.1. The worker resolves enrolled URLs within the existing request
deadline and rejects the entire address set if any IPv4/IPv6 answer is private,
loopback, link-local, multicast, reserved or otherwise nonpublic. Connections
use the validated addresses while preserving the hostname and TLS checks.
Legacy 6to4 IPv6 addresses are rejected consistently across supported runtimes.
Derived count URLs and redirects have the same boundary; the redirect allowlist
cannot relax it. Curl fallback reuses the validated address snapshot. Effective
proxies fail closed because they cannot enforce destination binding. Existing
operator-configured sources retain their separate network configuration.
Editor save and status requests still perform no DNS or provider requests.

## Save and check flow

1. The authenticated editor validates its draft and revision, then removes
   disabled or changed checks from the private registry before accepting the
   private save. A failed removal write prevents that save from being accepted.
2. The server synchronizes that county's sources into the separate private
   object `county-directory/v1/monitoring/sources.json`. Each county entry carries
   its saved private revision and a bounded source list. Conditional writes
   preserve concurrent changes to other counties. Empty entries retain removals;
   an older request cannot restore a source after a newer save disables it.
   Additions become active only after the private save succeeds. If a private
   write fails after a prepared removal, that removal remains conservative until
   a saved revision reconciles it; retry the save to finish.
3. The assigned `cloud` or `local` worker reads and validates that object before
   claiming its normal run slot and includes its sources alongside the deployment
   registry. The validated snapshot is carried through that run.
   Existing profile assignments, dispatch spacing, terms holds, county stop and
   decline decisions, and provider 429 backoff still apply. A source enrollment
   cannot lift a packaged `hold-for-terms` or `not-appropriate` decision. A
   missing county reply or `scope: none` does not itself block an editor-enrolled
   public ArcGIS REST layer; explicit `declined`, `stop`, or `stop_requested`
   remains a hold. Direct file-update checks retain the affirmative permission
   gate. Road/address enrollments retain their separate source permissions.
4. The worker publishes observations through the existing aggregate merge. The
   public publisher includes source health, check dates, counts or file update
   details, and a fixed limited-check label. Parcel sources also join the county
   monitoring profile. Road and address sources appear in the public source list;
   they do not increase parcel monitoring coverage.

Save and status requests make no GIS provider requests. Enrollment takes effect
on the next assigned worker run; public results follow its next snapshot
publication. The saved private record owns enrollment even when publishing the
public directory needs a retry, so disabling a check does not depend on public
publication succeeding. A failed registry sync is shown separately and can be
retried with **Retry updates**. Reopening a county only checks the last
saved revision and sources. See [ADR 0002](adr/0002-explicit-county-recovery.md).

Concurrent saves can temporarily pause checks. During preparation, retain only
sources allowed by all competing drafts for the same revision. The winning
saved draft determines which checks can resume. A removal prepared ahead of
the last saved revision requires [save recovery](county-editor-guide.md).
An older synchronization cannot add back a stopped source.

Terms review and permission evidence remain private in both the draft and the
enrollment object. They are excluded from the public directory, worker results,
public snapshots and public exports. The optional county GIS update frequency
is descriptive public access metadata and does not change provider polling.
Ordinary source configuration cannot supply the private enrollment approval.

A missing, unreadable, invalid or older enrollment registry never proves that an
administrator removed a source. Once local worker state includes enrolled
observations, a missing or older county entry stops the run before polling or
publication. The prior aggregate remains available and can become overdue.
Disable sources in the editor and publish the resulting worker retirement before
intentionally disconnecting registry access. Do not delete empty county entries.

## Deployment wiring

The hosted county editor writes the object in its existing private county bucket.
Provider workers opt in with **one** of these settings:

| Setting | Use |
| --- | --- |
| `WATCHTOWER_COUNTY_MONITORING_BUCKET` | The editor's private GCS bucket; only the exact enrollment object is read. |
| `WATCHTOWER_COUNTY_MONITORING_ROOT` | A local storage root, normally the synthetic or local editor's private root. |

Initialize [both shared objects](county-directory-contract.md#shared-storage)
before the first save or worker preflight. Recover a missing registry with
its removal history intact. The object key is fixed. Neither
setting changes the normal worker's state, history or aggregate storage.
The hosted editor defaults to the cloud worker, matching the current regular
schedule. Set `WATCHTOWER_COUNTY_MONITORING_PROFILES=cloud,local` on the editor only
after an approved local worker is actually configured to read this registry.
Unavailable profiles are rejected on save. The local preview supports both
profiles. A local worker using GCS needs the optional `gcs` dependency and its
approved existing identity. Keep worker registry settings off public dashboards and the
sanitized publisher, which read observations and do not need enrollment evidence.

Production IAM must grant the worker only `storage.objects.get` for this object.
Use a bucket IAM condition equivalent to:

```text
resource.name == 'projects/_/buckets/PRIVATE_COUNTY_BUCKET/objects/county-directory/v1/monitoring/sources.json'
```

Scope an object viewer role with this condition, or a custom role containing only
`storage.objects.get`. Do not grant unconditional access to the private county
bucket: it also contains contact drafts, correspondence and private attachments.
The worker needs no list or write permission on that bucket. The existing editor
identity continues to own conditional writes. Preserve its authentication,
scanner and public-directory permissions.

During approved rollout, verify that the worker identity can read this exact
object and is denied a private county record and an attachment object. The
offline suite verifies that the worker reader requests only the fixed enrollment
key; it cannot prove live IAM. Do not activate a worker with broad bucket access.

Rollout must deploy the editor and worker code, grant this object read, set the
worker registry location, and deploy the public publisher/dashboard code that
recognizes the limited-check label. These are approval-gated operational steps.
They do not require changing the existing provider schedule or running a provider
job immediately. After rollout, verify the next authorized regular run and public
publication, including worker provenance and the enrolled source's result.

## Offline validation

`tests/test_county_monitoring.py` runs the authenticated editor save, private
registry, real bounded adapter with mocked transport, aggregate publisher, public
publisher, source page and county profile entirely in temporary local storage.
It also covers permission/terms failures, worker assignment, CAS conflicts,
revision replay, retirement, malformed registries and privacy. No test contacts a
GIS provider. The admin and Node suites cover pending saves, removal retries and
the regular-check controls.
