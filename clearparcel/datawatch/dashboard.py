from __future__ import annotations

import base64
import datetime as dt
import hmac
import ipaddress
import json
import math
import os
import secrets
import sys
import threading
import urllib.parse
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from clearparcel.datawatch.dashboard_templates import (
    _esc,
    _layout,
    _public_layout_v2,
)
from clearparcel.datawatch.product import PRODUCT_NAME, page_title

from clearparcel.datawatch.watch import _safe_diagnostic, check_sources, load_history, load_history_index, load_state
from clearparcel.datawatch.transport import RequestDeadline
from clearparcel.datawatch.aggregate import with_freshness
from clearparcel.datawatch.parcel_access import CountyPermission, access_label, load_parcel_access, statewide_access_label
from clearparcel.datawatch.public_values import safe_public_url
from clearparcel.datawatch.csp import secure_html, strip_markers
from clearparcel.datawatch.brand_assets import dispatch_brand_asset
from clearparcel.datawatch.county_profile_panel import render_county_profile_body, percentage_patterns, research_summary
from clearparcel.datawatch.county_profile_exports import county_profiles_csv, parcel_sources_csv
from clearparcel.datawatch.county_profiles import FreshnessPolicy, compose_county_profiles, county_profile_counts
from clearparcel.datawatch.gac_standards import gac_payload, load_gac_standard, normalize_standard_key, standard_keys
from clearparcel.datawatch.gac_projection import project_gac
from clearparcel.datawatch.public_values import catalog_approval, catalog_date, county_metadata_dates
from clearparcel.datawatch.public_projection import sanitize_public_render_state, validate_snapshot_totals
from clearparcel.datawatch import strict_json

COUNTIES_FILE = Path(__file__).with_name("minnesota_counties.json")
COUNTY_CONTACTS_FILE = Path(__file__).with_name("minnesota_county_contacts.json")
COUNTY_CONTACT_VERIFICATION_FILE = Path(__file__).with_name("minnesota_county_contact_verification.json")
COUNTY_BOUNDARIES_FILE = Path(__file__).with_name("minnesota_county_boundaries.json")


def _safe_url(value) -> str | None:
    """Linkable URL for the private dashboard, using the public sanitizer's rules.

    Credential-like query parameters, userinfo and private/reserved hosts are
    never rendered as links, even on the loopback-only private dashboard.
    """
    return safe_public_url(str(value)) if value else None


CENTRAL_TZ = ZoneInfo("America/Chicago")

def _format_time_pair(value) -> str:
    parsed = _parse_time(value)
    if not parsed: return _esc(value or "—")
    if parsed.tzinfo is None: parsed = parsed.replace(tzinfo=dt.timezone.utc)
    utc=parsed.astimezone(dt.timezone.utc); central=parsed.astimezone(CENTRAL_TZ)
    ct=f"{central.strftime('%b')} {central.day}, {central.year} {central.strftime('%I:%M:%S %p').lstrip('0')} {central.tzname()}"
    ut=f"{utc.strftime('%b')} {utc.day}, {utc.year} {utc.strftime('%I:%M:%S %p').lstrip('0')} UTC"
    return f'{ct}<br><span class="muted">{ut}</span>'

def _format_public_time_compact(value) -> str:
    parsed = _parse_time(value)
    if not parsed:
        return _esc(value or "—")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    central = parsed.astimezone(CENTRAL_TZ)
    return f"{central.strftime('%b')} {central.day}, {central.year} · {central.strftime('%I:%M %p').lstrip('0')} {central.tzname()}"


def _snapshot_time_fields(value, prefix: str) -> dict:
    parsed=_parse_time(value)
    if not parsed: return {f"{prefix}_central":None,f"{prefix}_utc":None}
    if parsed.tzinfo is None: parsed=parsed.replace(tzinfo=dt.timezone.utc)
    return {f"{prefix}_central":parsed.astimezone(CENTRAL_TZ).isoformat(),f"{prefix}_utc":parsed.astimezone(dt.timezone.utc).isoformat()}

def _parse_time(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _history_stats(entries: list[dict]) -> dict:
    if not entries:
        return {"success_rate": None, "consecutive_ok": 0, "last_change": None, "change_age_days": None}
    ok_count = sum(1 for x in entries if x.get("status") == "ok")
    consecutive = 0
    for item in reversed(entries):
        if item.get("status") != "ok":
            break
        consecutive += 1
    last_change = None
    for item in reversed(entries):
        if item.get("changes"):
            last_change = item.get("generated_at")
            break
    age = None
    parsed = _parse_time(last_change)
    if parsed:
        now = dt.datetime.now(dt.timezone.utc)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        age = max(0, (now - parsed.astimezone(dt.timezone.utc)).days)
    return {
        "success_rate": round((ok_count / len(entries)) * 100.0, 1),
        "consecutive_ok": consecutive,
        "last_change": last_change,
        "change_age_days": age,
    }


def _format_sparkline_number(value: float, *, unit: str = "") -> str:
    if unit in ("records", "sources") or (abs(value) >= 1000 and value.is_integer()):
        return f"{int(round(value)):,}"
    return str(round(value, 2))


def _svg_sparkline(values: list[float | int | None], *, width: int = 300, height: int = 72,
                   label: str = "Trend across retained observations", unit: str = "") -> str:
    clean = []
    for i, value in enumerate(values):
        if type(value) not in (int, float):
            continue
        try:
            number = float(value)
        except OverflowError:
            continue
        if math.isfinite(number):
            clean.append((i, number))
    if len(clean) < 2:
        return '<div class="muted">Not enough history yet</div>'
    vals = [v for _, v in clean]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        return f'<div class="flat-note">No change across {len(clean)} retained observations <strong>({_esc(_format_sparkline_number(lo, unit=unit))}{" " + _esc(unit) if unit else ""})</strong>.</div>'
    span = hi - lo
    denom = max(1, len(values) - 1)
    segments, segment, previous_index = [], [], -2
    for i, v in clean:
        if i != previous_index + 1 and segment:
            segments.append(segment)
            segment = []
        segment.append((8 + (i / denom) * (width - 16), height - 8 - ((v - lo) / span) * (height - 16)))
        previous_index = i
    if segment:
        segments.append(segment)
    shapes = []
    for segment in segments:
        if len(segment) == 1:
            x, y = segment[0]
            shapes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2" fill="currentColor"/>')
        else:
            points = " ".join(f"{x:.1f},{y:.1f}" for x, y in segment)
            shapes.append(f'<polyline points="{points}" fill="none" stroke="currentColor" stroke-width="2"/>')
    return (f'<svg class="spark" viewBox="0 0 {width} {height}" role="img" aria-label="{_esc(label)}">'
            + ''.join(shapes) + f'</svg><div class="chart-range">{_esc(_format_sparkline_number(lo, unit=unit))} – {_esc(_format_sparkline_number(hi, unit=unit))}{" " + _esc(unit) if unit else ""}</div>')



def _source_config_map(config: dict) -> dict:
    return {str(x.get("id")): x for x in config.get("sources", []) if x.get("id")}

def _dashboard_state(config: dict) -> dict:
    """Load unified aggregate state when configured, then annotate freshness."""
    state = config.get("_render_state")
    if state is None:
        path = config.get("aggregate_state_file") or config["state_file"]
        state = load_state(path)
    return with_freshness(
        state,
        worker_stale_minutes=int(config.get("worker_stale_minutes", 1560)),
        source_stale_minutes=int(config.get("source_stale_minutes", 1560)),
    )



def _load_mngac_schema() -> dict:
    """Backward-compatible parcel standard loader."""
    try:
        return load_gac_standard("parcel")
    except (OSError, json.JSONDecodeError):
        return {"standard": {}, "fields": []}


def _load_county_boundaries() -> dict:
    try:
        return json.loads(COUNTY_BOUNDARIES_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"source": {}, "counties": []}


def _gac_source(state: dict, standard_key: str = "parcel") -> tuple[str | None, dict | None]:
    standard_key = normalize_standard_key(standard_key)
    for source_id, source in (state.get("sources") or {}).items():
        if gac_payload(source, standard_key, require=("fields", "counties")):
            return source_id, source
    return None, None


def _gac_data(state: dict, standard_key: str = "parcel") -> dict | None:
    standard_key = normalize_standard_key(standard_key)
    _, source = _gac_source(state, standard_key)
    if not isinstance(source, dict):
        return None
    data = gac_payload(source, standard_key)
    return project_gac(data) if data else None


def _mngac_source(state: dict) -> tuple[str | None, dict | None]:
    return _gac_source(state, "parcel")


def _mngac_data(state: dict) -> dict | None:
    return _gac_data(state, "parcel")


def _county_slug_map() -> dict[str, str]:
    return {str(x.get("name")): str(x.get("slug")) for x in _load_counties() if x.get("name") and x.get("slug")}


def _mngac_map_svg(width: int = 620, height: int = 700) -> str:
    boundaries = _load_county_boundaries()
    features = boundaries.get("counties") or []
    coords = [
        point for feature in features for ring in (feature.get("rings") or [])
        for point in ring if isinstance(point, list) and len(point) >= 2
    ]
    if not coords:
        return '<div class="muted">Minnesota county boundaries are unavailable.</div>'
    min_x = min(float(p[0]) for p in coords); max_x = max(float(p[0]) for p in coords)
    min_y = min(float(p[1]) for p in coords); max_y = max(float(p[1]) for p in coords)
    pad = 18.0
    scale = min((width - 2 * pad) / max(max_x - min_x, 1.0), (height - 2 * pad) / max(max_y - min_y, 1.0))
    xoff = (width - (max_x - min_x) * scale) / 2.0
    yoff = (height - (max_y - min_y) * scale) / 2.0
    slugs = _county_slug_map()
    paths = []
    for feature in features:
        name = str(feature.get("name") or "")
        d_parts = []
        for ring in feature.get("rings") or []:
            if not ring:
                continue
            pts = [
                (xoff + (float(pt[0]) - min_x) * scale, yoff + (max_y - float(pt[1])) * scale)
                for pt in ring if isinstance(pt, list) and len(pt) >= 2
            ]
            if len(pts) < 3:
                continue
            d_parts.append("M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts) + " Z")
        if not d_parts:
            continue
        paths.append(
            f'<path class="mngac-county" data-county="{_esc(name)}" data-slug="{_esc(slugs.get(name, ""))}" '
            f'tabindex="0" role="button" fill-rule="evenodd" aria-label="{_esc(name)} County" d="{" ".join(d_parts)}">'
            f'<title>{_esc(name)} County</title></path>'
        )
    # 87 counties are 87 tab stops: offer a way past them, and share the
    # "no data" hatch pattern with every percentage map.
    return ('<a class="skip-link map-skip" href="#mngac-map-end">Skip county map</a>'
            f'<svg id="mngac-map" class="mngac-map" viewBox="0 0 {width} {height}" role="group" aria-label="Interactive Minnesota county map">'
            f'{percentage_patterns()}{"".join(paths)}</svg><span id="mngac-map-end" class="map-end" tabindex="-1"></span>')


def _mngac_county_record(state: dict, county_name: str) -> tuple[dict | None, dict | None]:
    data = _mngac_data(state)
    if not data:
        return None, None
    return data, (data.get("counties") or {}).get(county_name)


def _mngac_field_rows(county_stats: dict) -> str:
    from .dashboard_copy import requirement_label, technical_field_details
    schema = _load_mngac_schema()
    rows = []
    field_stats = county_stats.get("fields") or {}
    for spec in schema.get("fields") or []:
        field = str(spec.get("field") or "")
        stats = field_stats.get(field) or {}
        populated = stats.get("populated")
        total = stats.get("record_count")
        pct = stats.get("percent")
        present = stats.get("present_in_source_schema")
        scanned = stats.get("population_scanned")
        rows.append(
            f'<tr data-name="{_esc((str(spec.get("label") or "") + " " + field).lower())}" '
            f'data-inclusion="{_esc(spec.get("inclusion") or "")}">'
            f'<td><strong>{_esc(spec.get("label"))}</strong>'
            + technical_field_details(field, spec.get("section_name"),
                "Present" if present is True else "Missing" if present is False else "Unknown",
                "Scanned" if scanned is True else "Not scanned" if scanned is False else "No data")
            + f'</td><td>{_esc(requirement_label(spec.get("inclusion") or ""))}</td>'
            f'<td>{_esc(f"{populated:,}" if isinstance(populated, int) else "—")}</td>'
            f'<td>{_esc(f"{total:,}" if isinstance(total, int) else "—")}</td>'
            f'<td><strong>{_esc(f"{pct:.2f}%" if isinstance(pct, (int,float)) else "—")}</strong></td></tr>'
        )
    return "".join(rows)


def _load_counties() -> list[dict]:
    try:
        data = json.loads(COUNTIES_FILE.read_text(encoding="utf-8"))
        return data.get("counties", [])
    except (OSError, json.JSONDecodeError):
        return []


_PLACEHOLDER_CONTACT_NAMES = {"", "tbd", "tba", "n/a", "na", "none", "vacant", "unknown"}


def _reachable(contact: dict) -> bool:
    return bool(str(contact.get("phone") or "").strip() or str(contact.get("email") or "").strip())


def _listed_contacts(contacts) -> list[dict]:
    """Drop placeholder entries (e.g. name "TBD" with no phone or email)."""
    listed = []
    for contact in contacts or []:
        if not isinstance(contact, dict):
            continue
        name = str(contact.get("name") or "").strip().lower()
        if name in _PLACEHOLDER_CONTACT_NAMES and not _reachable(contact):
            continue
        listed.append(contact)
    return listed


def _load_county_contact_records() -> dict[str, dict]:
    try:
        baseline = json.loads(COUNTY_CONTACTS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        baseline = {"source": {}, "counties": []}
    try:
        verification = json.loads(COUNTY_CONTACT_VERIFICATION_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        verification = {"counties": []}

    mngeo_source = baseline.get("source") or {}
    verified = {str(x.get("county")): x for x in verification.get("counties", []) if x.get("county")}
    records = {}
    for item in baseline.get("counties", []):
        county = str(item.get("county") or "")
        if not county:
            continue
        check = verified.get(county) or {}
        official_contacts = _listed_contacts(check.get("contacts"))
        # The county site is authoritative only when it gives a way to reach
        # someone; otherwise keep the MnGeo baseline that does.
        use_county = check.get("authority") == "county" and any(_reachable(c) for c in official_contacts)
        records[county] = {
            "contacts": official_contacts if use_county else _listed_contacts(item.get("contacts")),
            "authority": "county" if use_county else ("mngeo" if check.get("verified") else "mngeo_unverified"),
            "source_name": "Official county website" if use_county else (mngeo_source.get("name") or "MnGeo County GIS Contacts"),
            "source_url": (check.get("official_contact_page_url") or check.get("official_county_url")) if use_county else mngeo_source.get("url"),
            "official_county_url": check.get("official_county_url"),
            "official_contact_page_url": check.get("official_contact_page_url"),
            "verified": check.get("verified"),
            "verification_note": check.get("evidence_note"),
        }
    for county, check in verified.items():
        if county in records or check.get("authority") != "county" or not any(
                _reachable(c) for c in _listed_contacts(check.get("contacts"))):
            continue
        records[county] = {
            "contacts": _listed_contacts(check.get("contacts")), "authority": "county",
            "source_name": "Official county website",
            "source_url": check.get("official_contact_page_url") or check.get("official_county_url"),
            "official_county_url": check.get("official_county_url"),
            "official_contact_page_url": check.get("official_contact_page_url"),
            "verified": check.get("verified"), "verification_note": check.get("evidence_note"),
        }
    return records


def _load_county_contacts() -> dict:
    return {county: record.get("contacts", []) for county, record in _load_county_contact_records().items()}


def _county_profiles(config: dict, state: dict, research: dict) -> dict:
    from .county_directory_view import with_published_directory
    profiles = compose_county_profiles(state, research, now=dt.datetime.now(dt.timezone.utc), freshness_policy=FreshnessPolicy(
        source_stale_minutes=int(config.get('source_stale_minutes', 1560)),
        worker_stale_minutes=int(config.get('worker_stale_minutes', 1560))))
    return with_published_directory(profiles, config.get("_county_directory") or {})


def _county_status(config: dict, county: dict, state: dict, *, profiles: dict | None = None, research: dict | None = None) -> dict:
    research = load_parcel_access() if research is None else research
    profiles = _county_profiles(config, state, research) if profiles is None else profiles
    profile = profiles[county['slug']]
    name = county["name"]
    matches = []
    for sid, src in (state.get("sources") or {}).items():
        if sid == "mn-parcel-county-catalog":
            continue
        source_slug = src.get("county_slug")
        if src.get('category') == 'Parcels' and source_slug == county["slug"]:
            matches.append(src)

    statewide_source_id, statewide_source = _mngac_source(state)
    statewide_data = gac_payload(statewide_source, "parcel", require=("fields", "counties")) or {}
    statewide_record = (statewide_data.get("counties") or {}).get(name)
    statewide_monitored = 'mngeo-open' in profile['monitoring']['paths']

    catalog = ((state.get("sources") or {}).get("mn-parcel-county-catalog") or {})
    catalog_record = (catalog.get("county_records") or {}).get(name)
    open_approved = catalog_approval((catalog_record or {}).get("gac_open_approval")) is True
    has_data = bool((catalog_record or {}).get("data_url"))

    permission = (profile.get("monitoring") or {}).get("permission")
    visible = []
    for src in matches:
        if permission and CountyPermission.skip_reason(src, permission, presentation=True):
            label, _note = CountyPermission.display(src, permission)
            visible.append({**src, "status": label, "_permission_blocked": True})
        else:
            visible.append(src)
    matches = visible
    monitored_sources = [src for src in matches if not src.get("_permission_blocked")]
    if statewide_monitored and isinstance(statewide_source, dict):
        monitored_sources.append(statewide_source)

    if monitored_sources:
        status = (
            "error" if any(x.get("status") == "error" for x in monitored_sources)
            else "warn" if any(x.get("status") == "warn" for x in monitored_sources)
            else "ok"
        )
    elif catalog_record and open_approved and has_data and catalog.get("status") == "ok":
        status = "catalog"
    elif catalog_record:
        status = "needs-source"
    else:
        status = "not-configured"

    parcel_access = research.get(name)
    monitoring_paths = profile['monitoring']['paths']
    if profile['monitoring']['active']:
        status = profile['monitoring']['health']
        # A healthy result that has not been re-checked within the freshness
        # window is not "actively checked": keep availability and check age apart.
        # An unknown clock (for example a missing worker report) is not current
        # either; the owner's coverage rule shows it as check overdue.
        if profile['monitoring'].get('reporting') in ('overdue', 'unknown') and status in ('ok', 'unknown'):
            status = 'overdue'
    blocked = [src for src in matches if src.get("_permission_blocked")]
    # A paused county-server check must not be shown as a failed check. MnGeo
    # coverage still uses its own health.
    if blocked and not any(not src.get("_permission_blocked") for src in matches) and "mngeo-open" not in monitoring_paths:
        status = blocked[0].get("status") or status
    matches = [{key: value for key, value in src.items() if key != "_permission_blocked"} for src in matches]
    return {
        "name": name,
        "slug": county["slug"],
        "status": status,
        "sources": matches,
        "catalog": catalog_record,
        "parcel_access": parcel_access,
        "profile": profile,
        "actively_monitored": bool(monitoring_paths),
        "monitoring_paths": monitoring_paths,
        "statewide_source_id": statewide_source_id,
        "statewide_source": statewide_source if statewide_monitored else None,
        "statewide_record": statewide_record,
    }


def _monitoring_path_label(info: dict) -> str:
    paths = set(info.get("monitoring_paths") or [])
    if paths == {"county-direct", "mngeo-open"}:
        return "County data + statewide MnGeo data"
    if "county-direct" in paths:
        return "County’s own data source"
    if "mngeo-open" in paths:
        return "MnGeo Plan Parcels Open"
    if info.get("status") == "catalog":
        return "MnGeo catalog only"
    return "Not actively checked"


def _county_monitoring_counts(config: dict, state: dict) -> dict:
    return county_profile_counts(_county_profiles(config, state, load_parcel_access()))


def _format_arcgis_date(value) -> str:
    """A catalog date as YYYY-MM-DD, read the same way as the age summary, or a dash."""
    day = catalog_date(value)
    return day.isoformat() if day else "—"


def _format_bar_value(value: float | int) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int) or (isinstance(value, float) and value.is_integer()):
        return f"{int(round(value)):,}"
    return f"{value:,.1f}"


def _bar_chart(items: list[tuple[str, float]], *, title: str, suffix: str = "") -> str:
    items = [(label, value) for label, value in items if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)]
    if not items:
        return f'<h3>{_esc(title)}</h3><div class="muted">Not enough data yet</div>'
    peak = max(abs(v) for _, v in items) or 1
    rows = "".join(
        f'<div class="bar-row"><span>{_esc(label)}</span><div class="bar-track"><i style="width:{min(100,abs(value)/peak*100):.1f}%"></i></div><strong>{_esc(_format_bar_value(value))}{_esc(suffix)}</strong></div>'
        for label, value in items
    )
    return f'<h3>{_esc(title)}</h3><div class="bars">{rows}</div>'



def _gac_standard_selector(active: str) -> str:
    from clearparcel.datawatch.dashboard_gac import _gac_standard_selector as render
    return render(active)




def _render_gac_standard(config: dict, standard_key: str) -> str:
    from clearparcel.datawatch.dashboard_gac import _render_gac_standard as render
    return render(config, standard_key)




def render_mngac(config: dict, standard_key: str = "parcel", *, county: str = "", view: str = "county") -> str:
    from clearparcel.datawatch.dashboard_gac import render_mngac as render
    return render(config, standard_key, county=county, view=view)




def render_counties(config: dict) -> str:
    from clearparcel.datawatch.dashboard_counties import render_counties as render
    return render(config)



def _render_county_mngac(state: dict, county: dict) -> str:
    from clearparcel.datawatch.dashboard_gac import _render_county_mngac as render
    return render(state, county)




def _render_county_gac_summaries(state: dict, county: dict) -> str:
    from clearparcel.datawatch.dashboard_gac import _render_county_gac_summaries as render
    return render(state, county)




def render_county(config: dict, slug: str) -> str:
    from clearparcel.datawatch.dashboard_counties import render_county as render
    return render(config, slug)


def _gac_county_payload(state: dict, standard_key: str, county_name: str, **kwargs) -> dict | None:
    from clearparcel.datawatch.dashboard_gac import _gac_county_payload as build
    return build(state, standard_key, county_name, **kwargs)


def _snapshot_gac_view(state: dict, standard_key: str, views: dict | None) -> dict | None:
    """Project one standard at most once per snapshot request.

    ``views`` is owned by the caller for a single state (one export or one
    cached state key); there is no module-level cache.
    """
    if views is None:
        return _gac_data(state, standard_key)
    if standard_key not in views:
        views[standard_key] = _gac_data(state, standard_key)
    return views[standard_key]




def _gac_observation(state: dict, standard_key: str) -> dict:
    """When one standard was last observed, kept apart from export creation time.

    ``retained`` marks a result carried forward from an earlier successful
    check because the latest attempt failed.
    """
    _, source = _gac_source(state, standard_key)
    source = source if isinstance(source, dict) else {}
    data = _gac_data(state, standard_key) or {}
    observed = data.get("observed_at") or source.get("last_success_at") or (
        source.get("checked_at") if source.get("status") == "ok" else None)
    return {"observed_at": observed, "latest_attempt_at": source.get("checked_at"),
            "retained": source.get("gac_check_status") in {"error", "unsupported"} or source.get("status") == "error"}


def _county_snapshot(config: dict, slug: str, *, include_mngac: bool = True, state: dict | None = None,
                     profiles: dict | None = None, research: dict | None = None,
                     contact_records: dict | None = None, gac_views: dict | None = None,
                     county: dict | None = None) -> dict | None:
    state = _dashboard_state(config) if state is None else state
    # A statewide build passes the identity it already loaded (review 22).
    if county is None or county.get("slug") != slug:
        county = next((x for x in _load_counties() if x.get("slug") == slug), None)
    if not county:
        return None
    contact_records = _load_county_contact_records() if contact_records is None else contact_records
    contact = contact_records.get(county["name"], {}) or {}
    research = load_parcel_access() if research is None else research
    profiles = _county_profiles(config, state, research) if profiles is None else profiles
    info = _county_status(config, county, state, profiles=profiles, research=research)
    catalog = info.get("catalog") or {}
    mngac_data = _snapshot_gac_view(state, "parcel", gac_views)
    mngac_county = (mngac_data.get("counties") or {}).get(county["name"]) if mngac_data else None
    mngac_payload = None
    gac_payload = {}
    if include_mngac:
        gac_payload = {
            key: {**payload, **_gac_observation(state, key)} for key in standard_keys()
            if (payload := _gac_county_payload(state, key, county["name"],
                                               data=_snapshot_gac_view(state, key, gac_views))) is not None
        }
    if include_mngac and mngac_data:
        mngac_payload = {
            "standard": mngac_data.get("standard") or {},
            "method": mngac_data.get("method"),
            "covered_counties": mngac_data.get("covered_counties"),
            "county": mngac_county,
        }
    directory = (config.get("_county_directory") or {}).get(profiles[slug].get("county", {}).get("fips"))
    directory_fields = {}
    if directory is not None:
        contact = {
            "contacts": [{**person, "title": person.get("role")} for person in directory["contacts"]],
            "authority": "county_directory",
        }
        directory_fields = {"county_directory": directory,
                            "access_field_basis": {"county_directory.access": "published_county_settings",
                                                   "parcel_access": "packaged_research_and_statewide_observation",
                                                   "parcel_source_profile.access": "packaged_research"}}
    return {
        "county": county["name"],
        "parcel_source_profile": profiles[slug],
        "status": info["status"],
        "actively_monitored": bool(info.get("actively_monitored")),
        "monitoring_paths": list(info.get("monitoring_paths") or []),
        "monitoring_path_label": _monitoring_path_label(info),
        "last_county_update": _format_arcgis_date(catalog.get("acqdate")),
        "catalog_refresh_date": _format_arcgis_date(catalog.get("rundate")),
        "county_metadata_publication_date": county_metadata_dates(catalog)["publication_date"] or "",
        "county_metadata_content_date": county_metadata_dates(catalog)["content_date"] or "",
        "public_data_approved": catalog_approval(catalog.get("gac_open_approval")),
        "parcel_data_url": _safe_url(catalog.get("data_url")) or "",
        "parcel_viewer_url": _safe_url(catalog.get("viewer_url")) or "",
        "parcel_access": {
            "county_direct_classification": (info.get("parcel_access") or {}).get("county_direct_classification"),
            "county_direct_label": access_label(info.get("parcel_access")),
            "statewide_open_coverage": (info.get("parcel_access") or {}).get("statewide_open_coverage") or {},
            "statewide_open_current": info.get("statewide_record") is not None,
            "statewide_open_label": statewide_access_label(
                info.get("parcel_access"),
                live_available=(info.get("statewide_record") is not None) if mngac_data else None,
            ),
            "research_complete": bool((info.get("parcel_access") or {}).get("research_complete")),
            "review_date": (info.get("parcel_access") or {}).get("review_date"),
            "parcel_dataset_fee": (info.get("parcel_access") or {}).get("parcel_dataset_fee"),
            "fee_product": (info.get("parcel_access") or {}).get("fee_product"),
            "evidence_note": (info.get("parcel_access") or {}).get("evidence_note"),
            "official_county_url": _safe_url((info.get("parcel_access") or {}).get("official_county_url")) or "",
            "parcel_page_url": _safe_url((info.get("parcel_access") or {}).get("parcel_page_url")) or "",
            "download_or_service_url": _safe_url((info.get("parcel_access") or {}).get("download_or_service_url")) or "",
            "viewer_url": _safe_url((info.get("parcel_access") or {}).get("viewer_url")) or "",
            "fee_policy_url": _safe_url((info.get("parcel_access") or {}).get("fee_policy_url")) or "",
            "usable_direct_machine_readable_source": bool((info.get("parcel_access") or {}).get("usable_direct_machine_readable_source")),
            "monitoring_assessment": (info.get("parcel_access") or {}).get("monitoring") or {},
        },
        "direct_sources": [
            {
                "name": x.get("name"), "status": x.get("status"),
                "feature_count": x.get("feature_count"), "checked_at": x.get("checked_at"),
                "worker": x.get("worker"), "last_success_at": x.get("last_success_at"),
                "reporting": x.get("reporting"), "stale": x.get("stale"), "worker_stale": x.get("worker_stale"),
            } for x in info.get("sources", [])
        ],
        "contacts": contact.get("contacts", []),
        "contact_source": contact.get("authority"),
        "contact_source_url": contact.get("source_url"),
        "contact_verified": contact.get("verified"),
        **directory_fields,
        "mngac": mngac_payload,
        "gac": gac_payload,
        **_snapshot_time_fields(dt.datetime.now(dt.timezone.utc).isoformat(), "snapshot_created"),
    }


def _participation_summary(state: dict, views: dict | None = None) -> dict:
    from .county_participation import summarize
    # Do not treat a county-direct GAC observation as the statewide publication.
    # Reuse the existing projected view only when it is the actual statewide source.
    chosen_id, _ = _mngac_source(state)
    source = (state.get("sources") or {}).get("mn-state-parcels") or {}
    if chosen_id == "mn-state-parcels":
        data = _snapshot_gac_view(state, "parcel", views) or {}
    else:
        payload = gac_payload(source, "parcel", require=("fields", "counties"))
        data = project_gac(payload) if payload else {}
    counties = data.get("counties")
    published = None
    if isinstance(counties, dict) and type(data.get("covered_counties")) is int and len(counties) == data["covered_counties"]:
        if all(isinstance(row, dict) and type(row.get("record_count")) is int and row["record_count"] > 0 for row in counties.values()):
            published = list(counties)
    observed = data.get("observed_at") or source.get("last_success_at")
    return summarize(state, published, published_observed_at=observed,
                     published_retained_or_overdue=bool(source.get("status") not in {"ok", "warn"}
                        or source.get("gac_check_status") in {"error", "unsupported"} or source.get("deferred")
                        or source.get("stale") or source.get("worker_stale") or source.get("check_withheld")))


def _statewide_snapshot(config: dict) -> dict:
    state = _dashboard_state(config)
    research = load_parcel_access()
    profiles = _county_profiles(config, state, research)
    counties = []
    contact_records = _load_county_contact_records()
    # Each standard is projected once for the whole snapshot, not once per county.
    views: dict = {}
    for county in _load_counties():
        item = _county_snapshot(config, county["slug"], include_mngac=False, state=state, profiles=profiles,
                                research=research, contact_records=contact_records, gac_views=views,
                                county=county)
        if item:
            counties.append(item)
    aggregate_sources = []
    for source_id, source in (state.get("sources") or {}).items():
        aggregate_sources.append({
            "id": source_id,
            "name": source.get("name") or source_id,
            "county": source.get("county_slug") or "",
            "status": source.get("status"),
            "feature_count": source.get("feature_count"),
            "worker": source.get("worker"),
            "reporting": source.get("reporting"),
            "stale": bool(source.get("stale")),
            "worker_stale": bool(source.get("worker_stale")),
            "last_success_at": source.get("last_success_at"),
            # A deferred first observation has no check time; never substitute
            # the worker's report time for a provider check (review 13).
            "checked_at": source.get("checked_at"),
            "last_report_at": source.get("last_report_at"),
        })
    aggregate_sources.sort(key=lambda row: (str(row.get("county") or ""), str(row.get("name") or "")))
    return {
        "title": f"{PRODUCT_NAME} snapshot",
        **_snapshot_time_fields(dt.datetime.now(dt.timezone.utc).isoformat(), "snapshot_created"),
        **_snapshot_time_fields(state.get("generated_at"), "watchtower_last_checked"),
        "overall": _status_class(state.get("overall","unknown")),
        "county_count": len(counties),
        "participation": _participation_summary(state, views),
        "source_count": len(aggregate_sources),
        "sources": aggregate_sources,
        "workers": state.get("workers") or {},
        "counties": counties,
        "mngac": _snapshot_gac_view(state, "parcel", views),
        "gac": {key: data for key in standard_keys() if (data := _snapshot_gac_view(state, key, views)) is not None},
    }


from clearparcel.datawatch.dashboard_exports import (
    _mngac_csv,
    _snapshot_csv,
    _snapshot_xlsx,
)
from clearparcel.datawatch.dashboard_routes import dispatch_gac_routes, dispatch_snapshot_exports

def _coverage_status(value: str) -> str:
    return {
        "ok": "Actively checked",
        "overdue": "Check overdue",
        "catalog": "MnGeo listing only",
        "needs-source": "Not currently checked",
        "not-configured": "No source information yet",
        "warn": "Needs attention",
        "error": "Check failed",
        "paused": "Paused",
        "awaiting-permission": "Awaiting permission",
    }.get(value, value.replace("-", " ").title())


def _health_status(value: str) -> str:
    value = str(value or "unknown").strip().lower()
    return {
        "ok": "Healthy",
        "warn": "Warning",
        "error": "Error",
        "unknown": "Unknown",
        "paused": "Paused",
        "awaiting-permission": "Awaiting permission",
    }.get(value, "Unknown")


def _status_class(value: str) -> str:
    value = str(value or "unknown").strip().lower()
    return value if value in {"ok", "warn", "error", "info", "unknown", "paused", "awaiting-permission"} else "unknown"


def _friendly_status(value: str) -> str:
    return _coverage_status(value)


def render_dashboard(config: dict) -> str:
    from clearparcel.datawatch.dashboard_views import render_dashboard as render
    return render(config)


def render_source(config: dict, source_id: str) -> str:
    from clearparcel.datawatch.dashboard_views import render_source as render
    return render(config, source_id)


_STATIC_SOURCE_KEYS = ("id", "name", "provider", "category", "status", "feature_count", "checked_at",
                       "worker", "last_success_at", "last_available_at", "last_report_at")
_STATIC_FLAGS = {"stale": lambda value: value if type(value) is bool else None,
                 "worker_stale": lambda value: value if type(value) is bool else None,
                 "health": lambda value: value if value in ("healthy", "unhealthy", "unknown") else None,
                 "reporting": lambda value: value if value in ("current", "stale") else None}


def _sanitize_public_state(state: dict) -> dict:
    """Return only user-facing monitoring facts safe for public/API use.

    Values pass through the same typed projection as the hosted public
    snapshot, so nested objects and non-profile worker names never survive.
    """
    canonical = sanitize_public_render_state(state if isinstance(state, dict) else {})
    public = {
        "schema_version": canonical.get("schema_version"),
        "generated_at": canonical.get("generated_at"),
        "overall": _status_class(canonical.get("overall") or "unknown"),
        "counts": canonical.get("counts") or {},
        "sources": {},
    }
    raw_sources = state.get("sources") if isinstance(state, dict) and isinstance(state.get("sources"), dict) else {}
    for sid, projected in canonical["sources"].items():
        summary = {key: projected[key] for key in _STATIC_SOURCE_KEYS if projected.get(key) is not None}
        raw = raw_sources.get(sid) if isinstance(raw_sources.get(sid), dict) else {}
        summary.update({key: value for key, validate in _STATIC_FLAGS.items()
                        if (value := validate(raw.get(key))) is not None})
        summary["status"] = _status_class(projected.get("status") or "unknown")
        # Missing change evidence stays unknown (None), never a measured zero.
        summary["change_count"] = projected.get("change_count")
        public["sources"][sid] = summary
    return public


_STATIC_MANIFEST = ".watchtower-static-manifest.json"


def _static_manifest(output: Path) -> set[str]:
    """Generated source pages recorded by an earlier build; anything else is ignored."""
    try:
        names = strict_json.loads((output / _STATIC_MANIFEST).read_text(encoding="utf-8")).get("source_pages")
    except (OSError, ValueError, AttributeError):
        return set()
    if not isinstance(names, list):
        return set()
    # Only flat generated page names; never a path that could leave the output directory.
    return {name for name in names if isinstance(name, str) and name.startswith("source-")
            and name.endswith(".html") and "/" not in name and "\\" not in name
            and name not in (".", "..") and Path(name).name == name}


def _write_static_manifest(output: Path, names: set[str]) -> None:
    tmp = output / (_STATIC_MANIFEST + ".tmp")
    tmp.write_text(json.dumps({"schema_version": 1, "source_pages": sorted(names)}, indent=2), encoding="utf-8")
    tmp.replace(output / _STATIC_MANIFEST)


def build_static_site(config: dict, output_dir: str | Path) -> dict:
    """Generate a sanitized, dependency-free static dashboard for Pages-style hosting."""
    output = Path(output_dir)
    state = _dashboard_state(config)
    # Totals or an overall that disagree with the sources are rejected before
    # anything in the output directory changes (audit WT31-03).
    validate_snapshot_totals(sanitize_public_render_state(state if isinstance(state, dict) else {}))
    output.mkdir(parents=True, exist_ok=True)
    public = _sanitize_public_state(state)
    sources = public.get("sources", {})
    current_pages = {"source-" + urllib.parse.quote(sid, safe="") + ".html" for sid in sources}
    previous_pages = _static_manifest(output)
    # Track old and new pages before writing, so an interrupted build still
    # leaves every generated page recorded for the next build to retire.
    _write_static_manifest(output, previous_pages | current_pages)
    raw_counts = public.get("counts") if isinstance(public.get("counts"), dict) else {}
    # Project to plain non-negative integers before the values reach markup;
    # a missing or malformed count is unavailable ("—"), never a measured zero.
    counts = {key: raw_counts[key] if type(raw_counts.get(key)) is int and raw_counts[key] >= 0 else "—"
              for key in ("ok", "warn", "error")}
    rows = []
    for sid, src in sorted(sources.items(), key=lambda x: str((x[1] or {}).get("name", x[0])).lower()):
        filename = "source-" + urllib.parse.quote(sid, safe="") + ".html"
        href = urllib.parse.quote(filename, safe="")
        rows.append(
            f'<tr><td><a href="{_esc(href)}"><strong>{_esc(src.get("name") or sid)}</strong></a>'
            f'<br><span class="muted">{_esc(sid)}</span></td>'
            f'<td><span class="pill {_status_class(src.get("status","unknown"))}">{_esc(_health_status(src.get("status","unknown")))}</span></td>'
            f'<td>{_esc(src.get("provider") or "—")}</td>'
            f'<td>{_esc(src.get("category") or "—")}</td>'
            f'<td>{_esc(f"{src.get("feature_count"):,}" if isinstance(src.get("feature_count"), int) else "—")}</td>'
            f'<td>{_esc(_static_change_count(src))}</td><td>{_esc(src.get("checked_at") or "—")}</td></tr>'
        )
        detail = f'<p><a href="index.html">← All data sources</a></p><div class="grid">' \
            f'<div class="card"><div class="muted">Data source</div><h2>{_esc(src.get("name") or sid)}</h2></div>' \
            f'<div class="card"><div class="muted">Status</div><div class="metric {_status_class(src.get("status","unknown"))}">{_esc(_health_status(src.get("status","unknown")))}</div></div>' \
            f'<div class="card"><div class="muted">Record count</div><div class="metric">{_esc(f"{src.get("feature_count"):,}" if isinstance(src.get("feature_count"), int) else "—")}</div></div></div>' \
            f'<div class="card"><h2>About this data</h2><p><strong>Provided by:</strong> {_esc(src.get("provider") or "—")}<br>' \
            f'<strong>Data type:</strong> {_esc(src.get("category") or "—")}<br><strong>Last checked:</strong> {_esc(src.get("checked_at") or "—")}<br>' \
            f'<strong>Changes found this check:</strong> {_esc(_static_change_count(src))}</p></div>'
        (output / filename).write_text(strip_markers(
            _layout(page_title(src.get("name") or sid), detail, refresh_seconds=300,
                    static=True, public_summary=False, static_bundle=True)),
            encoding="utf-8",
        )

    body = f'<div class="grid"><div class="card"><div class="muted">Overall status</div><div class="metric {_status_class(public.get("overall","unknown"))}">{_esc(_health_status(public.get("overall","unknown")))}</div></div>' \
        f'<div class="card"><div class="muted">Data sources</div><div class="metric">{len(sources)}</div><span class="subtext">Total source observations currently represented in the unified Watchtower state.</span></div>' \
        f'<div class="card"><div class="muted">Working normally</div><div class="metric ok">{counts["ok"]}</div></div>' \
        f'<div class="card"><div class="muted">Warnings / errors</div><div class="metric">{counts["warn"]} / {counts["error"]}</div></div></div>' \
        f'<div class="card"><div class="muted">Last checked</div><strong>{_esc(public.get("generated_at") or "No saved observation")}</strong></div><br>' \
        '<div class="card"><h2>Data being watched</h2><table><thead><tr><th>Data source</th><th>Status</th><th>Provided by</th><th>Type</th><th>Records</th><th>Changes found</th><th>Last checked</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>"
    page = _layout(PRODUCT_NAME, body, refresh_seconds=300, static=True,
                   public_summary=False, static_bundle=True)
    (output / "index.html").write_text(strip_markers(page), encoding="utf-8")
    (output / "state.json").write_text(json.dumps(public, indent=2), encoding="utf-8")
    # Retire pages for sources no longer present; only manifest-listed pages are removed.
    for name in sorted(previous_pages - current_pages):
        try:
            (output / name).unlink()
        except FileNotFoundError:
            pass
    _write_static_manifest(output, current_pages)
    return {"output_dir": str(output), "source_count": len(sources), "files": len(sources) + 2,
            "retired_pages": len(previous_pages - current_pages)}


def _static_change_count(src: dict) -> object:
    value = src.get("change_count")
    return value if type(value) is int else "—"

def _valid_refresh_request(token: str, expected_token: str, sec_fetch_site: str | None) -> bool:
    sec_fetch = (sec_fetch_site or "").lower()
    # Compare bytes: str comparison raises TypeError for non-ASCII input.
    return sec_fetch in ("same-origin", "same-site", "none", "") and hmac.compare_digest(
        str(token).encode("utf-8"), str(expected_token).encode("utf-8"))



def _dashboard_auth(config: dict, host: str = "127.0.0.1") -> tuple[str | None, str]:
    password = os.environ.get("CLEARPARCEL_WATCHTOWER_DASHBOARD_PASSWORD")
    username = os.environ.get("CLEARPARCEL_WATCHTOWER_DASHBOARD_USER", "watchtower")
    public_cfg = config.get("public_dashboard") or {}
    host_text = host.strip().lower()
    trusted_bind = host_text in ("127.0.0.1", "::1", "localhost")
    if not trusted_bind:
        try:
            addr = ipaddress.ip_address(host_text)
            trusted_bind = addr.is_loopback
        except ValueError:
            trusted_bind = False
    if (public_cfg.get("internet_exposure") or not trusted_bind) and not password:
        raise RuntimeError("Non-loopback or Internet dashboard exposure requires CLEARPARCEL_WATCHTOWER_DASHBOARD_PASSWORD")
    return password, username


def _local_host_names(bind_host: str, port: int) -> frozenset[str]:
    """Host header values a password-free loopback dashboard answers to.

    Without a password every request is authorized, so an attacker-controlled
    hostname that resolves to loopback (DNS rebinding) must not reach it.
    """
    names = {"127.0.0.1", "localhost", "[::1]"}
    bind = bind_host.strip().lower()
    if bind:
        names.add(f"[{bind}]" if ":" in bind and not bind.startswith("[") else bind)
    allowed = {f"{name}:{port}" for name in names}
    if port == 80:
        allowed |= names
    return frozenset(allowed)


def _validated_content_length(value: str | None, maximum: int = 4096) -> int:
    if value is None:
        raise ValueError("Content-Length is required")
    try:
        length = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Content-Length must be a nonnegative integer") from exc
    if length < 0:
        raise ValueError("Content-Length must be nonnegative")
    if length > maximum:
        raise OverflowError(f"request body exceeds {maximum} bytes")
    return length


class _BoundedThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, server_address, handler_cls, *, max_connections: int = 32, request_timeout: float | None = None):
        self._request_timeout = request_timeout
        self._connection_slots = threading.BoundedSemaphore(max(1, int(max_connections)))
        super().__init__(server_address, handler_cls)

    def process_request(self, request, client_address):
        if not self._connection_slots.acquire(blocking=False):
            try:
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Connection: close\r\nContent-Length: 0\r\n\r\n"
                )
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._connection_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        deadline = None
        try:
            if self._request_timeout is not None:
                deadline = RequestDeadline(self._request_timeout)
                deadline.attach(request)
            super().process_request_thread(request, client_address)
        finally:
            if deadline is not None:
                deadline.close()
            self._connection_slots.release()


def _dashboard_execution_profile(config: dict) -> str | None:
    value = os.environ.get("WATCHTOWER_EXECUTION_PROFILE", config.get("dashboard_execution_profile"))
    if value is not None:
        value = str(value).strip().lower()
        if value not in ("cloud", "local"):
            raise ValueError("dashboard execution profile must be cloud or local")
        return value
    if any(source.get("execution_profiles") for source in config.get("sources", [])):
        raise ValueError("profiled dashboard sources require WATCHTOWER_EXECUTION_PROFILE or dashboard_execution_profile")
    return None


def refresh_providers(config: dict, execution_profile) -> dict | None:
    """A dashboard refresh polls providers, so it claims the same provider-run spacing slot first."""
    from clearparcel.datawatch.dispatch_guard import DispatchGuardError, DispatchRefused, guard_dispatch
    from clearparcel.datawatch.storage import backend_from_env
    from clearparcel.datawatch.watch import prepare_check_config
    config = prepare_check_config(config)
    root = config.get("_root_dir") or Path(config.get("state_file", ".")).parent
    try:
        guard_dispatch(lambda: backend_from_env(root), command="dashboard-refresh", override=None,
                       profile=execution_profile)
    except (DispatchRefused, DispatchGuardError) as exc:
        print(json.dumps({"severity": "WARNING", "message": "Dashboard refresh refused before any provider request",
                          "watchtower_dispatch_refused": _safe_diagnostic(str(exc))}), file=sys.stderr)
        return None
    return check_sources(config, save=True, execution_profile=execution_profile)


TRUSTED_FRONTENDS = ("cloud-run-iap",)


def _trusted_frontend_auth(trusted_frontend: str) -> tuple[None, str]:
    """Accept an upstream authenticator instead of Basic auth, only where it exists.

    ``cloud-run-iap``: Identity-Aware Proxy enforced on the Cloud Run service
    itself authenticates every request (run.app URLs and any load balancer in
    front). It is accepted only inside a Cloud Run service, so a local or
    wildcard bind can never use it to skip the password requirement.
    """
    if trusted_frontend not in TRUSTED_FRONTENDS:
        raise RuntimeError(f"unsupported trusted frontend: {trusted_frontend!r}")
    if not os.environ.get("K_SERVICE"):
        raise RuntimeError("cloud-run-iap trust is only valid inside a Cloud Run service")
    return None, ""


def serve(config: dict, host: str = "127.0.0.1", port: int = 8765, *, read_only: bool = False,
          before_request=None, trusted_frontend: str | None = None) -> None:
    """Serve the private dashboard.

    ``read_only`` removes the refresh form and refuses every POST, so the server
    can never start a provider check. ``before_request`` is called (errors
    ignored) before each GET, for example to sync hosted state. ``trusted_frontend``
    replaces Basic auth with an upstream authenticator; see ``_trusted_frontend_auth``.
    """
    if trusted_frontend is not None:
        if not read_only:
            # Skipping app auth is only acceptable when nothing can be changed.
            raise RuntimeError("a trusted frontend requires read_only=True")
        auth_password, auth_username = _trusted_frontend_auth(trusted_frontend)
    else:
        auth_password, auth_username = _dashboard_auth(config, host)
    # Hosted IAP (trusted_frontend) and password-protected binds keep their own
    # controls; only the password-free loopback mode is pinned to local names.
    check_local_host = trusted_frontend is None and not auth_password
    execution_profile = None if read_only else _dashboard_execution_profile(config)
    csrf_token = "" if read_only else secrets.token_urlsafe(32)
    config["_csrf_token"] = csrf_token
    refresh_lock = threading.Lock()
    refresh_state = {"last_started": 0.0}
    refresh_cooldown_seconds = int(config.get("dashboard_refresh_cooldown_seconds", 300))
    request_timeout_seconds = max(2, min(int(config.get("dashboard_request_timeout_seconds", 10)), 60))
    max_connections = max(1, min(int(config.get("dashboard_max_connections", 32)), 256))

    def _guarded_refresh():
        now = dt.datetime.now(dt.timezone.utc).timestamp()
        if now - refresh_state["last_started"] < refresh_cooldown_seconds:
            return
        if not refresh_lock.acquire(blocking=False):
            return
        try:
            refresh_state["last_started"] = now
            refresh_providers(config, execution_profile)
        finally:
            refresh_lock.release()

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(request_timeout_seconds)

        def _authorized(self) -> bool:
            if not auth_password:
                return True
            header = self.headers.get("Authorization") or ""
            if not header.startswith("Basic "):
                return False
            try:
                decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
                user, password = decoded.split(":", 1)
            except Exception:
                return False
            # Compare bytes (str raises TypeError on non-ASCII) and always check both.
            user_ok = hmac.compare_digest(user.encode("utf-8"), auth_username.encode("utf-8"))
            password_ok = hmac.compare_digest(password.encode("utf-8"), auth_password.encode("utf-8"))
            return user_ok and password_ok

        def _require_auth(self) -> bool:
            if check_local_host:
                values = self.headers.get_all("Host", [])
                allowed = _local_host_names(host, self.server.server_port)
                if len(values) != 1 or values[0].strip().lower() not in allowed:
                    raw = b"Request rejected"
                    self.send_response(421)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(raw)
                    return True
            if self._authorized():
                return False
            raw = b"Authentication required"
            self.send_response(401)
            self.send_header("WWW-Authenticate", f'Basic realm="{PRODUCT_NAME}"')
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True

        def _send(self, status: int, content: str, content_type: str = "text/html; charset=utf-8"):
            if content_type.startswith("text/html"):
                notices = []
                if config.get("_sync_status", {}).get("refresh_failed"):
                    notices.append("Showing cached data: the latest storage sync failed.")
                directory = config.get("_directory_sync")
                if directory is not None and directory.status["refresh_failed"]:
                    last = directory.status["last_success_at"]
                    notices.append("County directory unavailable. " + (
                        f"Showing the last copy synchronized at {last}." if last else
                        "Published county information has not loaded. Showing packaged research."))
                if notices:
                    banner = "".join(f'<div class="sync-warning" role="status">{_esc(message)}</div>' for message in notices)
                    content = content.replace("<body>", "<body>" + banner, 1)
            # Only scripts our templates wrote are allowed (by hash); markers never leave.
            content, csp_header = secure_html(content if content_type.startswith("text/html") else strip_markers(content))
            raw = content.encode("utf-8")
            self.send_response(status); self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", csp_header)
            self.end_headers(); self.wfile.write(raw)

        def _send_bytes(self, status: int, raw: bytes, content_type: str, filename: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self._require_auth():
                return
            if before_request is not None:
                try:
                    before_request()
                except Exception:  # noqa: BLE001 - serve the last synced state
                    pass
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/healthz" and "_sync_status" in config:
                sync_status = dict(config["_sync_status"])
                failed = sync_status["refresh_failed"]
                directory = config.get("_directory_sync")
                if directory is not None:
                    sync_status["directory"] = dict(directory.status)
                    failed = failed or sync_status["directory"]["refresh_failed"]
                return self._send(503 if failed else 200,
                                  json.dumps(sync_status), "application/json; charset=utf-8")
            if dispatch_brand_asset(self, parsed.path):
                return
            if parsed.path == "/":
                return self._send(200, render_dashboard(config))
            if parsed.path == "/sources":
                from clearparcel.datawatch.dashboard_views import render_dashboard as render_sources
                return self._send(200, render_sources(config, sources_only=True))
            if parsed.path in {"/changes", "/alerts", "/downloads"}:
                from clearparcel.datawatch.dashboard_activity import render_changes, render_alerts, render_downloads
                return self._send(200, {"/changes": render_changes, "/alerts": render_alerts,
                                        "/downloads": render_downloads}[parsed.path](config))
            if parsed.path in {"/source-snapshot.json", "/source-snapshot.csv", "/source-snapshot.xlsx"}:
                from clearparcel.datawatch.dashboard_activity import source_snapshot
                sid = urllib.parse.parse_qs(parsed.query).get("id", [""])[0]
                snapshot = source_snapshot(config, sid)
                if snapshot is None:
                    return self._send(404, "Source not found", "text/plain; charset=utf-8")
                if parsed.path.endswith(".json"):
                    return self._send(200, json.dumps(snapshot, indent=2), "application/json; charset=utf-8")
                if parsed.path.endswith(".csv"):
                    return self._send(200, _snapshot_csv(snapshot), "text/csv; charset=utf-8")
                return self._send_bytes(200, _snapshot_xlsx(snapshot),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "watchtower-source.xlsx")
            if dispatch_snapshot_exports(
                self,
                parsed.path,
                parsed.query,
                statewide_snapshot=lambda: _statewide_snapshot(config),
                county_snapshot=lambda slug: _county_snapshot(config, slug),
            ):
                return
            if parsed.path in ("/county-profiles.csv", "/parcel-sources.csv"):
                snap = _statewide_snapshot(config)
                profiles = {row["parcel_source_profile"]["county"]["slug"]: row["parcel_source_profile"] for row in snap["counties"]}
                export = county_profiles_csv if parsed.path == "/county-profiles.csv" else parcel_sources_csv
                return self._send(200, export(profiles), "text/csv; charset=utf-8")
            if dispatch_gac_routes(parsed.path, parsed.query, config=config, send=self._send):
                return
            if parsed.path == "/counties":
                return self._send(200, render_counties(config))
            if parsed.path == "/terms":
                from clearparcel.datawatch.dashboard_terms import render_terms
                return self._send(200, render_terms(config))
            if parsed.path == "/county":
                slug = urllib.parse.parse_qs(parsed.query).get("slug", [""])[0]
                status = 200 if any(c.get("slug") == slug for c in _load_counties()) else 404
                return self._send(status, render_county(config, slug))
            if parsed.path == "/source":
                sid = urllib.parse.parse_qs(parsed.query).get("id", [""])[0]
                state = _dashboard_state(config)
                status = 200 if (state.get("sources") or {}).get(sid) else 404
                return self._send(status, render_source({**config, "_render_state": state}, sid))
            if parsed.path == "/api/state":
                public_state = _sanitize_public_state(_dashboard_state(config))
                return self._send(200, json.dumps(public_state, indent=2), "application/json; charset=utf-8")
            self._send(404, "Not found", "text/plain; charset=utf-8")

        def do_POST(self):
            if self._require_auth():
                return
            if read_only:
                raw = b"Read-only dashboard"
                self.send_response(405)
                self.send_header("Allow", "GET")
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)
                return
            if urllib.parse.urlparse(self.path).path != "/refresh":
                return self._send(404, "Not found", "text/plain; charset=utf-8")
            if self.headers.get("Transfer-Encoding"):
                return self._send(400, "Transfer-Encoding is not supported.", "text/plain; charset=utf-8")
            try:
                length = _validated_content_length(self.headers.get("Content-Length"), 4096)
            except OverflowError:
                return self._send(413, "Refresh request body is too large.", "text/plain; charset=utf-8")
            except ValueError:
                return self._send(400, "Invalid Content-Length.", "text/plain; charset=utf-8")
            form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8", errors="replace"))
            token = (form.get("csrf_token") or [""])[0]
            if not _valid_refresh_request(token, csrf_token, self.headers.get("Sec-Fetch-Site")):
                return self._send(403, "Refresh request rejected.", "text/plain; charset=utf-8")
            threading.Thread(target=_guarded_refresh, daemon=True).start()
            self.send_response(303); self.send_header("Location", "/"); self.end_headers()

        def log_message(self, format, *args):
            return

    server = _BoundedThreadingHTTPServer((host, port), Handler, max_connections=max_connections, request_timeout=request_timeout_seconds)
    print(f"{PRODUCT_NAME} dashboard: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def __getattr__(name: str):
    """Resolve names that v0.2.3 exposed here (see clearparcel.datawatch._compat)."""
    from clearparcel.datawatch import _compat
    return _compat.resolve(__name__, name)
