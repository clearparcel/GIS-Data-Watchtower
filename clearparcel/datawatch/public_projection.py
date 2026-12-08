from __future__ import annotations

import datetime as dt
import math

from clearparcel.datawatch.watch import _EXECUTION_PROFILES as _PUBLIC_WORKERS
from clearparcel.datawatch.direct_gac_schema import observed_standard_field_names, load_direct_schema_assessments
from clearparcel.datawatch.parcel_access import CountyPermission, load_parcel_access
from clearparcel.datawatch.source_identity import endpoint_match
from clearparcel.datawatch.gac_standards import road_attribution_basis
from clearparcel.datawatch.parcel_name_metrics import normalized_direct_profiles
from clearparcel.datawatch.public_values import safe_public_url, sanitize_item_metadata, sanitize_source_metadata, _metadata_text, _display_text


def _public_count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _public_number(value: object) -> int | float | None:
    return value if (type(value) is int and value >= 0) or (type(value) is float and math.isfinite(value) and value >= 0) else None


def _public_percent(value: object) -> int | float | None:
    number = _public_number(value)
    return number if number is not None and number <= 100 else None


def _public_status(value: object) -> str | None:
    return value if isinstance(value, str) and value in {'ok', 'warn', 'error', 'unknown', 'unsupported'} else None


def _observation_status(value: object) -> str | None:
    return value if isinstance(value, str) and value in {'complete', 'partial', 'none', 'error', 'unsupported', 'unknown'} else None


def _public_date(value: object) -> str | None:
    if not isinstance(value, str) or not _metadata_text(value, 80):
        return None
    try:
        dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return value


def _catalog_date(value: object) -> int | str | None:
    return value if type(value) is int and 0 <= value <= 253402300799999 else _public_date(value)


def _approval(value: object) -> str | bool | None:
    # The same tri-state reading as public_values.catalog_approval: padded
    # " YES " is yes, not unknown (follow-up review F11).
    if type(value) is bool:
        return value
    if isinstance(value, str) and value.strip().lower() in {'true', 'false', 'yes', 'no'}:
        return value.strip()
    return None


def _project(record: object, schema: dict) -> dict:
    """Project known leaves through their types; never copy arbitrary objects."""
    if not isinstance(record, dict):
        return {}
    return {key: value for key, validate in schema.items()
            if (value := validate(record.get(key))) is not None}


def _worker_name(value: object) -> str | None:
    """Only known execution profiles reach the public state; other names may be hostnames."""
    return value if isinstance(value, str) and value in _PUBLIC_WORKERS else None


def _monitoring_review(value: object) -> dict | None:
    if (not isinstance(value, dict) or value.get("status") != "approved"
            or value.get("scope") != "details-and-count"
            or not isinstance(value.get("mode"), str)
            or value["mode"] not in {"file-update-metadata", "service-details-and-count"}):
        return None
    return {"status": "approved", "scope": "details-and-count", "mode": value["mode"]}


def _records(value: object) -> dict:
    return value if isinstance(value, dict) else {}


_SOURCE_SCHEMA = {
    **{key: _metadata_text for key in ('id', 'county_slug')},
    'worker': _worker_name,
    **{key: _display_text for key in ('name', 'provider', 'category')},
    **{key: _public_date for key in ('checked_at', 'last_success_at', 'last_available_at', 'last_report_at')},
    **{key: _public_count for key in ('feature_count', 'field_count', 'parcel_id_null_count',
        'duplicate_id_extra_rows', 'null_geometry_count')},
    **{key: _public_number for key in ('geometry_sample_multipart_percent', 'geometry_sample_avg_vertices', 'elapsed_ms')},
    'status': _public_status,
    'monitoring_review': _monitoring_review,
    'gac_check_status': _public_status,
    'catalog_observed_at': _public_date,
    **{key: lambda value: value if type(value) is bool else None
       for key in ('catalog_retained', 'catalog_time_inferred')},
    # Private deferral details (reason, timing, host) reduce to a flag publicly.
    'deferred': lambda value: True if value else None,
    'check_withheld': lambda value: True if value is True else None,
    'worker_unverified': lambda value: True if value is True else None,
}
_WORKER_SCHEMA = {**{key: _public_date for key in ('checked_at', 'last_success_at', 'last_report_at')},
                  'overall': _public_status, 'source_count': _public_count}
_COMPLETENESS_SCHEMA = {'field': _metadata_text, 'missing': _public_count, 'populated': _public_count,
                        'complete_percent': _public_percent, 'status': _public_status}


def _sanitize_completeness(value: object) -> dict:
    return {key: _project(record, _COMPLETENESS_SCHEMA)
            for key, record in normalized_direct_profiles(value).items()
            if key in ('parcel_id', 'owner', 'taxpayer', 'site_address', 'mailing_address') and isinstance(record, dict)}


def _sanitize_catalog_records(records: object) -> dict:
    schema = {'gac_open_approval': _approval, 'acqdate': _catalog_date, 'rundate': _catalog_date,
              'data_url': safe_public_url, 'viewer_url': safe_public_url,
              'item_metadata': sanitize_item_metadata}
    return {county: _project(record, schema) for county, record in _records(records).items()
            if _metadata_text(county) and isinstance(record, dict)}


def _sanitize_mngac(data: dict | None) -> dict | None:
    if not isinstance(data, dict):
        return None
    field_schema = {
        **{key: _display_text for key in ('label', 'section_name')},
        **{key: _metadata_text for key in ('inclusion', 'data_type')},
        'section': _public_count,
        'present_in_source_schema': lambda value: value if type(value) is bool else None,
        'population_scanned': lambda value: value if type(value) is bool else None,
        **{key: _public_count for key in (
            'populated', 'record_count', 'counties_with_values', 'counties_covered',
        )},
        'observation_status': _public_status,
        'observed_at': _public_date,
        **{key: _public_percent for key in ('percent', 'county_median_percent')},
    }
    county_schema = {
        **{key: _public_count for key in (
            'record_count', 'fields_with_values', 'field_count', 'scanned_field_count',
            'scanned_fields_with_values', 'mandatory_fields_full', 'mandatory_field_count',
            'left_association_count', 'right_association_count', 'both_association_count',
        )},
        'population_scope': _metadata_text,
        **{key: _public_percent for key in ('field_population_percent', 'mandatory_population_percent')},
    }
    metadata_schema = {
        **{key: _metadata_text for key in ('county_name', 'county_code', 'county_fips')},
        'gac_open': lambda value: value if type(value) is bool else None,
        'ng911_upload': lambda value: value if type(value) is bool else None,
        'submitted_at': _public_date,
    }

    def fields(records):
        result = {}
        for name, record in _records(records).items():
            if not _metadata_text(name, 128) or not isinstance(record, dict):
                continue
            projected = _project(record, field_schema)
            # Explicit unknown is distinct from an absent flag: presentation
            # must not replace it with the shared layer's true/false value.
            for key in ("present_in_source_schema", "population_scanned"):
                if key in record and record[key] is None:
                    projected[key] = None
            result[name] = projected
        return result

    public = _project(data, {
        'method': _display_text,
        'observed_at': _public_date,
        'observation_status': _observation_status,
        'standard_key': _metadata_text,
        'population_scope': _metadata_text,
        'text_population_mode': _metadata_text,
        **{key: _public_count for key in (
            'record_count', 'field_count', 'scanned_field_count', 'covered_counties',
            'mandatory_field_count', 'excluded_county_groups',
            'source_feature_count', 'ungrouped_record_count', 'county_association_count', 'unrepresented_group_record_count',
        )},
        **{key: _public_percent for key in ('field_population_percent', 'mandatory_population_percent')},
    })
    standard = data.get('standard')
    public['standard'] = _project(
        standard,
        {'key': _metadata_text, 'name': _display_text, 'short_name': _display_text,
         'version': _metadata_text, 'published': _public_date, 'published_at': _public_date},
    )
    basis = road_attribution_basis(data)
    if basis:
        public['road_attribution_basis'] = basis
    link = safe_public_url(standard.get('source_url')) if isinstance(standard, dict) else None
    if link:
        public['standard']['source_url'] = link
    public['fields'] = fields(data.get('fields'))
    public['counties'] = {}
    counties = data.get('counties')
    for county, record in (counties if isinstance(counties, dict) else {}).items():
        if _metadata_text(county) and isinstance(record, dict):
            public['counties'][county] = {**_project(record, county_schema), 'fields': fields(record.get('fields'))}
    metadata = data.get('county_metadata')
    if isinstance(metadata, dict):
        public['county_metadata'] = {
            county: _project(record, metadata_schema)
            for county, record in metadata.items()
            if _metadata_text(county) and isinstance(record, dict)
        }
    metadata_summary = data.get('metadata_summary')
    if isinstance(metadata_summary, dict):
        public['metadata_summary'] = _project(
            metadata_summary,
            {key: _public_count for key in (
                'metadata_counties', 'ng911_participants', 'gac_open_counties',
                'represented_without_gac_open', 'gac_open_without_representation',
                'associated_non_opt_in_counties', 'associated_unknown_opt_in_counties',
            )},
        )
    missing = data.get('source_schema_missing_fields')
    if isinstance(missing, list):
        public['source_schema_missing_fields'] = [name for name in missing if _metadata_text(name, 128)]
    return public if public.get("fields") and public.get("counties") else None


_sanitize_gac = _sanitize_mngac


class InvalidSnapshotError(ValueError):
    """A snapshot that cannot be trusted as a whole; keep the last accepted one."""


def validate_snapshot_structure(state: object) -> None:
    """Reject documents that would sanitize into a misleading empty fleet.

    Sanitizing leaves is not validation: an object holding only a fresh
    ``public_published_at`` would otherwise become zero sources and pass
    publication health. A valid empty fleet still declares its containers.
    """
    if not isinstance(state, dict):
        raise InvalidSnapshotError("snapshot is not an object")
    if _public_count(state.get("schema_version")) in (None, 0):
        raise InvalidSnapshotError("snapshot schema_version is missing or invalid")
    if _public_date(state.get("generated_at")) is None:
        raise InvalidSnapshotError("snapshot generated_at is missing or invalid")
    for key in ("counts", "sources", "workers"):
        if not isinstance(state.get(key), dict):
            raise InvalidSnapshotError(f"snapshot {key} is missing or not an object")
    for key in ("sources", "workers"):
        if not all(isinstance(record, dict) for record in state[key].values()):
            raise InvalidSnapshotError(f"snapshot {key} contains a malformed record")
    for key in ("ok", "warn", "error"):
        if key in state["counts"] and _public_count(state["counts"][key]) is None:
            raise InvalidSnapshotError(f"snapshot count {key} is invalid")
    validate_snapshot_totals(state)


def validate_snapshot_totals(state: dict) -> None:
    """Reject totals or overall status that disagree with the snapshot's own sources.

    Totals are a tally of the source set (see aggregate.merge_states), so an
    all-clear can never sit beside an error source. Absent totals stay absent.
    """
    sources = state.get("sources") if isinstance(state.get("sources"), dict) else {}
    counts = state.get("counts") if isinstance(state.get("counts"), dict) else {}
    derived = _status_counts(sources)
    for key in ("ok", "warn", "error"):
        if key in counts and counts[key] != derived[key]:
            raise InvalidSnapshotError(
                f"snapshot count {key}={counts[key]} disagrees with {derived[key]} {key} sources")
    if state.get("overall") is not None and state["overall"] != _overall(derived):
        raise InvalidSnapshotError(
            f"snapshot overall={state['overall']!r} disagrees with its sources ({_overall(derived)!r})")


def _status_counts(sources: dict) -> dict[str, int]:
    return {key: sum(1 for record in sources.values() if isinstance(record, dict) and record.get("status") == key)
            for key in ("ok", "warn", "error")}


def _overall(counts: dict[str, int]) -> str:
    return "error" if counts["error"] else "warn" if counts["warn"] else "ok"


def sanitize_public_render_state(state: dict) -> dict:
    """Reduce aggregate state to facts intentionally safe for anonymous display."""
    public = {key: validate(state.get(key)) for key, validate in {
        'schema_version': _public_count, 'generated_at': _public_date,
        'public_published_at': _public_date, 'overall': _public_status}.items()}
    public.update(counts=_project(state.get('counts'), {key: _public_count for key in ('ok', 'warn', 'error')}),
                  workers={}, sources={}, retired_sources={}, retired_workers={})
    for name, worker in _records(state.get('retired_workers')).items():
        if _worker_name(name) and isinstance(worker, dict):
            public['retired_workers'][name] = _project(worker, {**_WORKER_SCHEMA, 'retired_at': _public_date})
    for source_id, record in _records(state.get('retired_sources')).items():
        if _metadata_text(source_id) and isinstance(record, dict):
            public['retired_sources'][source_id] = _project(
                record, {'worker': _worker_name, 'retired_at': _public_date}
            )

    for worker_name, worker in _records(state.get('workers')).items():
        if _worker_name(worker_name) and isinstance(worker, dict):
            public['workers'][worker_name] = _project(worker, _WORKER_SCHEMA)

    # Only public inventory identifiers, never private endpoint URLs or hashes.
    research = None
    for source_id, source in _records(state.get('sources')).items():
        if not _metadata_text(source_id) or not isinstance(source, dict):
            continue
        summary = _project(source, _SOURCE_SCHEMA)
        if source.get("worker") is not None and "worker" not in summary:
            summary["worker_unverified"] = True
        if source.get("checked_at") is not None and "checked_at" not in summary:
            summary["check_withheld"] = True
        summary['id'] = summary.get('id') or source_id
        summary['status'] = summary.get('status') or 'unknown'
        changes = source.get('changes')
        # No change data is "unknown", not zero changes.
        summary['change_count'] = len(changes) if isinstance(changes, list) else _public_count(source.get('change_count'))
        if isinstance(source.get('completeness_profiles'), dict):
            summary['completeness_profiles'] = _sanitize_completeness(source['completeness_profiles'])
        metadata = sanitize_source_metadata(source)
        if metadata:
            summary['public_metadata'] = metadata
            if metadata.get('adapter'):
                summary['adapter'] = metadata['adapter']
        if source.get('county_slug'):
            host_class = CountyPermission.endpoint_host_class(source, presentation=True)
            summary['public_endpoint_host_class'] = host_class
        if source.get('category') == 'Parcels' and source.get('county_slug'):
            audit = load_direct_schema_assessments().get(source_id)
            if audit:
                match = endpoint_match(source, [audit['url']])
                if match is None and 'url' not in source and type(source.get('public_audit_endpoint_match')) is bool:
                    match = source['public_audit_endpoint_match']
                if match is not None:
                    summary['public_audit_endpoint_match'] = match
            if source['county_slug'] in ('douglas', 'koochiching', 'roseau'):
                if research is None:
                    research = load_parcel_access()
                record = research[{'douglas': 'Douglas', 'koochiching': 'Koochiching', 'roseau': 'Roseau'}[source['county_slug']]]
                items = record['source_inventory']['county_arcgis_rest']['sources']
                if 'url' in source:
                    summary['public_inventory_matches'] = sorted(item['inventory_id'] for item in items if endpoint_match(source, [link['href'] for link in item['approved_public_links']]) is True)
                elif isinstance(source.get('public_inventory_matches'), list):
                    allowed = {item['inventory_id'] for item in items}
                    summary['public_inventory_matches'] = sorted(x for x in allowed if x in source['public_inventory_matches'])

        # Only public standard vocabulary: which MN GAC parcel names the feed
        # uses, so schema drift is visible without publishing its schema.
        standard_names = observed_standard_field_names(source) if source.get("category") == "Parcels" else None
        if standard_names is not None:
            summary["gac_standard_field_names"] = standard_names

        if source_id == "mn-parcel-county-catalog":
            summary["county_records"] = _sanitize_catalog_records(source.get("county_records"))
        elif source_id == "mn-county-data-participation":
            from .county_participation import public_records
            records = public_records(source.get("county_records"))
            if records is not None:
                summary["county_records"] = records

        gac = _sanitize_gac(source.get("gac_completeness"))
        if gac:
            summary["gac_completeness"] = gac
        mngac = _sanitize_mngac(source.get("mngac_completeness"))
        if mngac:
            summary["mngac_completeness"] = mngac

        public["sources"][str(source_id)] = summary

    return public
