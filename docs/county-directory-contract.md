# County directory contract, version 1

The local preview provides a GIS Contacts editor, versioned private saves,
publication with readback, private attachment quarantine, and a public profile
with HTML, JSON, CSV, XLSX, and PDF output. See the
[hosted staging checklist](county-directory-staging.md) for service
bindings, verified migration, and rollout acceptance.

The prepared **County information editor** UI adds section navigation, public
and private change review, field validation hints, protected discard/undo and
clear save/publication recovery. See the [editor guide](county-editor-guide.md).
The save, authentication, publication and file-check contracts below still apply.

## County identity and public content

Resolve five-digit county FIPS, slug, and name from the existing county profile
identity. Only FIPS is carried in an editable record. The server supplies the
identity to `project_public_county` and checks that the record matches it. List
all 87 counties alphabetically even when they have no contacts.

| Section | Editable input | Public projection |
| --- | --- | --- |
| Contacts | Stable opaque `id`, `removed`, name, role, department, phone, email, website, source URL and verification date | Active contact fields only. An active contact needs a name or department. |
| Access | Independent `parcel_polygons`, `road_centerlines`, and `address_points` objects | Each has `classification`, `methods`, `restrictions`, and an optional `county_direct_note`. |
| Policy | `text`, optional official `url`, optional private attachment ID | Only the manually reviewed public text and URL. |
| Correspondence and history | Stable event and contact IDs, historical recipient, subject, sent and optional reply timestamps, notes, attachment IDs, read-only CRM reference, and editor audit history | Excluded. |

Each access classification is `open`, `fee`, or `unknown`. Open requires at
least one unique method from `mngeo_open`, `direct_rest`, `direct_download`,
and `other`. A method carries an evidence URL, date, and scope, plus an optional
`update_frequency` description for direct data. Other also requires a description.
Non-open selections publish an empty methods list.
Restrictions use `unreviewed`, `reviewed_none`, or `restricted`. Restricted
requires public details and supports a source URL. Reviewed states can carry a
review date. Render reviewed-none as “No use restrictions recorded; confirm
provider terms.” Unreviewed carries no finding.

The editable road and address sections start Unknown with no methods and
unreviewed restrictions. Retain their existing published observations, counts,
standards, and evidence in the monitoring/research snapshot. Parcel migration
must preserve the evidence basis and county-direct scope, including cases
where a county fee and a separate open MnGeo product coexist. Record uncertain
items in an import exceptions report. The editor owns its directory fields.
Packaged research retains its terms holds and county stop decisions. The private
editor can separately enroll eligible direct methods in regular checks.
Enrollment requires an explicit operator selection, open data, reviewed
restrictions, and a dated review of policy information. A public ArcGIS REST
layer does not require affirmative county permission when policy is silent;
explicit county stop requests and actual terms conflicts remain holds. Direct
file-update checks retain the affirmative permission requirement, with an
optional response date. Terms links are optional. Monitoring settings and
permission evidence are excluded from the public directory. The optional update
frequency is public descriptive metadata and does not set Watchtower's polling
cadence; worker provenance retains its existing ownership.
See [county source monitoring](county-source-monitoring.md) for the enrollment
registry, save revisions, bounded adapters and worker access contract.

## Save and publication

- `CountyDirectoryStore.save` takes a complete private draft, server-resolved
  identity, expected private revision, and opaque request ID scoped to the
  county. A missing record starts at revision 0. Each successful new save
  advances the private revision. The last 128 receipts per county support
  identical replay after newer saves and reject reuse with a different
  expected revision or draft. The editor must use a fresh ID for a new action.
- The save validates the public projection before the conditional private
  write. The same object holds the draft, receipt, and durable desired public
  revision and fingerprint. A private-only change advances only the private
  revision and preserves any pending public intent. The editor returns
  `saved_private` with a separate `publication_status` so an earlier pending
  target stays visible even if reading the public object fails.
- The editor supplies a `before_save` hook after validation, replay and revision
  checks, before the private compare-and-swap. This hook prepares only monitoring
  removals; failure prevents the new private revision. Additions synchronize
  after the durable save. Retried receipts skip the hook and reconcile the latest
  saved draft instead. A conflicting save can conservatively pause a changed
  check until the winning saved revision reconciles the registry.
  Preparations for the same pending revision can only reduce the retained
  set. When a prior enrollment could still arrive, even an empty set must
  carry the proposed revision to block older writes. A pending revision
  ahead of the private record reports `save_required`. Only finishing or
  resubmitting the intended save can resolve it.
- Store each private county record separately. The sanitized public directory
  uses a separate object from both private storage and the routine monitoring
  aggregate. Each public county entry adds a public revision and publication
  time to the allowlisted content. The injected storage backends must use
  separate namespaces. Deployment must restrict public readers to the
  public object and reserve public writes for the county publisher.
- `publish` reconstructs the allowlisted content from the saved draft and
  verifies the fingerprint before writing. On a directory write conflict,
  reread and merge only the target county if its public revision is still
  older. Confirm only a readback with the desired public revision and the
  expected content. `read_public_directory` needs only the public backend.
- The authenticated Apply handler calls `save` and then requests `publish`.
  It handles validation failure, revision conflict, private-only
  save, pending publication, and confirmed publication. Use the receipt's
  public revision to distinguish a confirmed save from a superseded one.
  A publisher or operator can call `publish` again after an interrupted save
  or readback. The store retains the desired revision and derives pending
  status from the public object. The editor offers an explicit authenticated
  retry for pending publication or enrollment. A status GET compares both
  against one private revision. If it changes during the read, the server
  reads again once and returns 503 on continued contention. It never writes.
  The offline store has no background worker.
- Compose the public profile and PDF with one confirmed directory revision
  and one identified public monitoring/research snapshot. Key PDF caching
  by county, public revision, snapshot identity, freshness bucket when used,
  and template version. Escape editable text for the output format. Apply,
  status reads, and PDF downloads have no provider polling dependency.

## Attachments and private endpoints

The hosted trusted-frontend dashboard requires read-only mode. The separate
local editor binds to `127.0.0.1`, requires Basic authentication, and enforces
the bound Host, same-origin mutations, a CSRF token, and bounded request bodies.
All county reads and writes use the server's county identities.

Each private PDF has a 20 MB limit, an opaque ID, a county and record
association, a content checksum, and durable quarantine metadata. A download
requires both an authenticated request for a saved reference and a clean verdict
from an injected trusted scanner. The preview has no live scanner, so uploaded
files stay pending. Structural signature checks are the intake filter. A
production scanner and an attachment retention policy remain release
requirements. Correspondence times are validated in America/Chicago and
stored with their UTC offset. Recording an event never sends mail.

## Shared storage

Before the first save in a **new, empty environment**, provision
`county-directory/v1/directory.json` in the public directory root and
`county-directory/v1/monitoring/sources.json` in the private root. Each
starts with `{"schema_version":1,"counties":{}}`. Use create-only writes
(`ifGenerationMatch=0` in cloud storage). Existing installations need no
migration when both objects are valid.

If either object disappears from an established environment, stop edits and
recover the complete object from a verified version. Reconcile later changes,
including disabled checks and pending removals, before resuming worker access
or retrying saved updates. Never seed an empty replacement to clear an error.

## Local synthetic preview

Install the optional PDF renderer and prepare a new local fixture directory.
Use synthetic edits and test PDFs for the preview.

```powershell
python -m pip install --constraint constraints.txt -e '.[pdf]'
python scripts/prepare_cloud_development.py --output datawatch/county-preview/fixture
@'
from pathlib import Path
root = Path("datawatch/county-preview")
for folder in ("private", "directory"):
    (root / folder).mkdir()
for key in ("private/county-directory/v1/monitoring/sources.json", "directory/county-directory/v1/directory.json"):
    path = root / key
    path.parent.mkdir(parents=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write('{"schema_version":1,"counties":{}}')
'@ | python -
```

Set `CLEARPARCEL_WATCHTOWER_DASHBOARD_PASSWORD` for the editor process and
optionally set `CLEARPARCEL_WATCHTOWER_DASHBOARD_USER`. Then start the editor.

```powershell
python -m clearparcel.datawatch.cli county-admin --private-root datawatch/county-preview/private --public-root datawatch/county-preview/directory
```

Open `http://127.0.0.1:8766`. The initial values come from the packaged
contact and parcel research. Apply saves the selected county and requests
publication. The public reader needs only the directory root and the
synthetic monitoring objects. In a separate shell run the following.

```powershell
$env:WATCHTOWER_STORAGE = 'local'
$env:WATCHTOWER_STORAGE_ROOT = 'datawatch/county-preview/fixture/objects'
$env:WATCHTOWER_AGGREGATE_OBJECT = 'aggregate-state.json'
$env:WATCHTOWER_PUBLIC_WORKDIR = 'datawatch/county-preview/cache'
python -m clearparcel.datawatch.cli public-dashboard --host 127.0.0.1 --county-directory-root datawatch/county-preview/directory
```

Visit a county profile at `http://127.0.0.1:8080/county?slug=fillmore`.
The optional directory reader includes confirmed content in county
snapshots, invalidates the export caches on directory changes, and uses the
existing browser refresh controls with a 10-second check on county pages.
PDF generation is bounded and keyed by the public snapshot and template.

## Synthetic checks

`tests/test_county_directory.py` exercises all 87 identities, empty contacts,
an inactive contact, a direct fee alongside a statewide open product, missing
classifications, long policy text, and private markers at multiple nesting
levels. `tests/test_county_directory_store.py` exercises durable replay,
interleaved editors and publishers, restarts, ambiguous writes, and the
public JSON boundary with local storage. The local acceptance suite also
exercises authenticated attachment reads, public HTML and exports, long
policy pagination, clickable links, and searchable standards tables.
Production storage and scanner permissions, rollout, and acceptance remain
separate.

## Public access display precedence

Confirmed directory settings lead the county page and supply the county list
and map/overview profile. A county without a published directory retains the
packaged research fallback. The parcel summary names the selected methods, so
MnGeo-only availability is never presented as county-direct REST access.

The old parcel-access card is retained under a collapsed Packaged parcel-access
research section when a directory exists. Inventory findings and monitoring
permissions remain research/observation data, with a separate heading and
explanation. Public notes are labeled Administrator note and preserved verbatim.

JSON keeps the existing research fields for compatibility and adds
`access_field_basis` to identify them. CSV and Excel summaries add published
parcel, road, and address access plus the confirmed directory revision; existing
classification columns are identified as packaged research. PDF sections
likewise distinguish published access from packaged research. None of these
presentation changes writes a county record or enables monitoring.

## County PDF summary

The county PDF is a fixed three-page summary with the Watchtower logo/name.
Page one shows up to three contacts, selected access methods, and a link to all
contacts and evidence. Page two summarizes policy, restrictions, public notes,
and monitoring. Page three summarizes statewide MN GAC observations, scan scope,
and selected mandatory-field gaps. Long content is visibly shortened and linked
to the full profile. Private records and detailed field tables are excluded.
JSON, CSV and Excel remain available for full public detail.

The footer labels the PDF creation time separately from observations. Page two
shows the county's monitoring status (for example Check overdue). Each MN GAC
standard on page three shows its own observation date and marks a result kept
from an earlier check after a failed attempt. When storage refresh fails and a
cached snapshot is served, every page repeats that warning. The county JSON
export carries the same `observed_at`, `latest_attempt_at` and `retained`
values on each `gac` standard.

## Save audit records and cache behavior (v0.5.1)

Each private county save atomically appends an `audit_events` entry in the same
compare-and-swap document as the edit. It records the verified IAP subject (or
authenticated local username), server UTC time, county FIPS, request ID, prior
and new revision, and operation. It contains no tokens, draft text or attachments
and is excluded from public projection. Replaying a saved request creates no
additional event. Direct trusted storage callers are identified as
`operator:direct-storage` unless they supply an operator identity.

Authorized operators retrieve events from the private county record; public
endpoints never expose them. Saves retain the previous 365 days of events and
fail closed above 10,000 retained events until an operator archives them under
the private retention policy. Existing pre-v0.5.1 saves have no retroactive actor
attribution. Storage object retention remains a separate deployment setting.

The editor caches list summaries for 30 seconds, invalidates its cache after a
successful save, and rereads authoritative records for edits and CAS checks.
Other instances converge within 30 seconds. Attachment status and association
checks read at most 2,052 bytes bound to one storage generation; downloads and
scans still verify the complete bytes and their content hash.
