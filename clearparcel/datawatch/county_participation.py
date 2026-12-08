"""MnGeo opt-in observations, independent of published parcel coverage."""
from __future__ import annotations

import datetime as dt
import html
import json
from collections import Counter
from pathlib import Path

SOURCE_ID = "mn-county-data-participation"
SOURCE_URL = "https://services.arcgis.com/9OIuDHbyhmH91RfZ/arcgis/rest/services/county_opendata_ExportFeatures/FeatureServer/0"
APPLICATION_URL = "https://experience.arcgis.com/experience/edab1eeaa70b42cfb188530579c20fa9/"
CATEGORIES = {
    "Parcels": "Parcel_Opt_In", "Address points": "ADP_Opt_In",
    "Road centerlines": "RCL_Opt_In", "Emergency service zones": "ESZ_Opt_In",
}
AVAILABILITY_FIELDS = ("ParcelData", "StatewideADP_Dataset", "StatewideRCL_Dataset",
                       "StatewideESZ_Dataset", "StatewideSupplierDataset", "Enterprise_db_Status")
FLAGS = tuple(CATEGORIES.values()) + AVAILABILITY_FIELDS
# Fixed bounded projection; no geometries, notes, URLs or provider OBJECTIDs.
OUT_FIELDS = ("FIPS", "County_FIPS", "County_Name") + FLAGS
ALLOWED = {field: frozenset({"Yes", "No", "On Hold"}) for field in CATEGORIES.values()}
ALLOWED.update({field: frozenset({"Yes", "No"}) for field in AVAILABILITY_FIELDS})
ALLOWED["Enterprise_db_Status"] = frozenset({"Yes", "No", "MESB"})

def identities():
    rows = json.loads(Path(__file__).with_name("minnesota_county_boundaries.json").read_text(encoding="utf-8"))["counties"]
    return {row["name"]: row["fips"] for row in rows}

def parse_rows(features):
    """Reject any incomplete, duplicate, mismatched or unknown county/flag."""
    from .gac_standards import canonical_minnesota_county
    expected = identities()
    if not isinstance(features, list) or len(features) != len(expected) or len(expected) != 87:
        raise ValueError("Participation inventory must contain exactly 87 county rows")
    result = {}
    for feature in features:
        attrs = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attrs, dict):
            raise ValueError("Participation row has no attributes")
        name = canonical_minnesota_county(attrs.get("County_Name"))
        if name not in expected or name in result:
            raise ValueError("Participation inventory has unknown or duplicate county")
        fips = expected[name]
        if attrs.get("FIPS") != fips:
            raise ValueError("Participation primary FIPS does not match canonical county")
        secondary = attrs.get("County_FIPS")
        if type(secondary) is not int or not 1 <= secondary <= 999:
            raise ValueError("Participation secondary FIPS is malformed")
        # Secondary numeric codes can disagree with the primary FIPS/name pair.
        # Retain the source value as evidence; never join on it.
        if any(not isinstance(attrs.get(field), str) or attrs[field] not in ALLOWED[field] for field in FLAGS):
            raise ValueError("Participation inventory has missing or unexpected flag")
        result[name] = {"FIPS": fips, "County_FIPS": secondary, "County_Name": name,
                        **{field: attrs[field] for field in FLAGS}}
    if set(result) != set(expected):
        raise ValueError("Participation inventory is incomplete")
    return result

def public_records(records):
    """Revalidate and allowlist at the public boundary; never pass free text."""
    if not isinstance(records, dict):
        return None
    try:
        clean = parse_rows([{"attributes": v} for v in records.values()])
        return clean if set(clean) == set(records) and all(records[k].get("County_Name") == k for k in clean) else None
    except (ValueError, TypeError, KeyError):
        return None

def secondary_fips_mismatches(records):
    return [{"county": name, "primary_fips": row["FIPS"], "secondary_fips": f'{row["County_FIPS"]:03d}'}
            for name, row in sorted(records.items()) if row["County_FIPS"] != int(row["FIPS"])]


def observation_time(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return value if stamp.tzinfo is not None and stamp <= dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5) else None
    except ValueError:
        return None


def summarize(state, published=None, *, published_observed_at=None, published_retained_or_overdue=False):
    source = (state.get("sources") or {}).get(SOURCE_ID) or {}
    records = public_records(source.get("county_records"))
    observed = observation_time(source.get("catalog_observed_at"))
    published_observed_at = observation_time(published_observed_at)
    if not observed:
        records = None
    # The published county list is a separate observation, not another opt-in flag.
    expected = set(identities())
    published_names = set(published) if isinstance(published, (set, list, tuple)) else None
    if published_names is not None and (not published_names or not published_names <= expected or not published_observed_at):
        published_names = None
    opted = {name for name, row in records.items() if row["Parcel_Opt_In"] == "Yes"} if records is not None else None
    return {
        "source": APPLICATION_URL,
        "observed_at": observed if records is not None else None,
        "latest_attempt_at": observation_time(source.get("checked_at")),
        "status": source.get("status", "unknown"),
        "retained_or_overdue": bool(source.get("catalog_retained") or source.get("deferred") or source.get("stale") or source.get("worker_stale") or source.get("check_withheld") or source.get("worker_unverified") or source.get("status") not in {"ok", "warn"}),
        "counts": {label: {status: counts.get(status, 0) for status in ("Yes", "No", "On Hold")}
                   for label, field in CATEGORIES.items()
                   for counts in [Counter(row[field] for row in records.values())]} if records is not None else None,
        "counties": records,
        "secondary_fips_mismatches": secondary_fips_mismatches(records) if records is not None else None,
        "published_parcel_count": len(published_names) if published_names is not None else None,
        "published_observed_at": published_observed_at if published_names is not None else None,
        "published_retained_or_overdue": bool(published_retained_or_overdue) if published_names is not None else None,
        "opted_in_not_observed": sorted(opted - published_names) if opted is not None and published_names is not None else None,
        "published_not_opted_in": sorted(published_names - opted) if opted is not None and published_names is not None else None,
    }

def render_summary(summary):
    esc = lambda x: html.escape(str(x))
    if summary["counts"] is None:
        return '<div class="card"><h2>MnGeo open-data participation</h2><p>Participation observation unavailable. Published statewide coverage is tracked separately.</p></div>'
    rows = "".join(f'<tr><th scope="row">{esc(label)}</th><td>{values["Yes"]}</td><td>{values["No"]}</td><td>{values["On Hold"]}</td></tr>'
                   for label, values in summary["counts"].items())
    published = summary["published_parcel_count"]
    missing = summary["opted_in_not_observed"]
    unexpected = summary["published_not_opted_in"]
    note = ("Last saved observation; latest check failed, was deferred or is overdue. " if summary["retained_or_overdue"] else "")
    publication_note = ("Saved publication result; latest check failed or is overdue. " if summary["published_retained_or_overdue"] else "")
    comparison = (f'<p>{publication_note}Published parcel counties observed: <strong>{published}</strong> (observation {esc(summary["published_observed_at"])}). '
                  f'Opted in but not observed in the published snapshot: {esc(", ".join(missing) or "None")}. '
                  f'Published but not opted in in the saved participation observation: {esc(", ".join(unexpected) or "None")}.</p>'
                  if missing is not None else '<p>Published parcel comparison unavailable.</p>')
    return ('<div class="card"><h2>MnGeo open-data participation</h2>'
            f'<p>{note}Participation observation: {esc(summary["observed_at"])}. Latest attempt: {esc(summary["latest_attempt_at"] or "Unavailable")}.</p>'
            '<table><caption>Participation by data type (87 counties)</caption><thead><tr><th>Data type</th><th>Opted in</th><th>Not opted in</th><th>On hold</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>{comparison}'
                + (f'<p>Source quality warning: {len(summary["secondary_fips_mismatches"])} secondary county FIPS codes disagree with the primary FIPS/name pair. '
                   + esc(", ".join(item["county"] for item in summary["secondary_fips_mismatches"]))
                   + '. The secondary codes are not used for matching.</p>' if summary["secondary_fips_mismatches"] else "")
                +
            f'<p>Opt-in is not proof of publication, county-direct access or permission to redistribute. <a href="{APPLICATION_URL}">MnGeo participation source</a>.</p></div>')
