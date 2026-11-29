from __future__ import annotations
from clearparcel.datawatch.csp import SCRIPT_TAG

import datetime as dt
import hashlib
import importlib.util
import json
import os
import threading
import time
import urllib.parse
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from clearparcel.datawatch.dashboard import (
    _BoundedThreadingHTTPServer,
    _county_snapshot,
    _county_profiles,
    _dashboard_state,
    _gac_data,
    _mngac_data,
    _mngac_map_svg,
    _statewide_snapshot,
    _status_class,
    render_counties,
    render_county,
    render_mngac,
)
from clearparcel.datawatch.dashboard_exports import _mngac_csv, _snapshot_xlsx
from clearparcel.datawatch.dashboard_templates import _esc, _layout
from clearparcel.datawatch.product import PRODUCT_NAME, page_title
from clearparcel.datawatch.dashboard_routes import dispatch_gac_routes, dispatch_snapshot_exports
from clearparcel.datawatch.parcel_access import CountyPermission, load_parcel_access
from clearparcel.datawatch.county_profile_exports import county_profiles_csv, parcel_sources_csv
from clearparcel.datawatch.county_profiles import county_profile_counts, _latest, _timestamp
from clearparcel.datawatch.aggregate import CLOCK_SKEW_TOLERANCE_SECONDS
from clearparcel.datawatch.county_profile_panel import render_inline_county_panel, percentage_legend, percentage_color_js, research_summary, render_direct_schema_findings
from clearparcel.datawatch.direct_gac_schema import direct_schema_assessment
from clearparcel.datawatch.county_map_status import MAP_STATUSES, county_map_status, status_legend, status_patterns
from clearparcel.datawatch import strict_json
from clearparcel.datawatch.storage import LocalStorage, StorageConflictError, backend_from_env
from clearparcel.datawatch.county_directory_store import read_public_directory
from .county_directory_view import with_published_directory
from clearparcel.datawatch.county_admin_hosted import hosted_public_county_bucket
from clearparcel.datawatch.county_profile_pdf import county_profile_pdf
from clearparcel.datawatch.public_values import sanitize_source_metadata
from clearparcel.datawatch.build_info import application_identity
from clearparcel.datawatch.gac_standards import normalize_standard_key, standard_field_counts
from clearparcel.datawatch.analytics import posthog_csp_sources
from clearparcel.datawatch.brand_assets import dispatch_brand_asset
from clearparcel.datawatch.csp import secure_html, strip_markers
from clearparcel.datawatch.dashboard_summary import summary_for
from clearparcel.datawatch.dashboard_copy import source_status_label
from clearparcel.datawatch.public_details import dispatch_public_details, encode_response


from clearparcel.datawatch.public_projection import sanitize_public_render_state, validate_snapshot_structure


def _publication_max_age_seconds() -> int:
    """Use one bounded publication threshold for the view and health endpoint."""
    return max(60, min(int(os.environ.get("WATCHTOWER_PUBLIC_MAX_PUBLICATION_AGE_SECONDS", "1800")), 86400))


def _plausible_time(value, now: dt.datetime) -> dt.datetime | None:
    """A parsed time, or None when missing, invalid or beyond the skew tolerance in the future."""
    stamp = _timestamp(value)
    if stamp is None or (stamp - now).total_seconds() > CLOCK_SKEW_TOLERANCE_SECONDS:
        return None
    return stamp


def _publication_health(state: dict, *, max_age_seconds: int, now: dt.datetime | None = None) -> tuple[bool, dict]:
    stamp = str(state.get("public_published_at") or "").strip()
    if not stamp:
        return False, {"status": "stale", "reason": "publication_timestamp_missing"}
    try:
        published = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if published.tzinfo is None:
            published = published.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return False, {"status": "stale", "reason": "publication_timestamp_invalid"}
    now = now or dt.datetime.now(dt.timezone.utc)
    raw_age = int((now - published.astimezone(dt.timezone.utc)).total_seconds())
    if raw_age < -CLOCK_SKEW_TOLERANCE_SECONDS:
        # A publication time beyond the skew tolerance in the future is not
        # evidence of a current publication (audit WT31-07).
        return False, {"status": "stale", "reason": "publication_clock_skew", "public_published_at": stamp}
    age_seconds = max(0, raw_age)
    payload = {"status": "ok", "public_published_at": stamp, "age_seconds": age_seconds}
    if age_seconds > max_age_seconds:
        payload["status"] = "stale"
        payload["reason"] = "publication_too_old"
        return False, payload
    return True, payload


def _public_time(value) -> str:
    if not value:
        return "—"
    try:
        if len(str(value)) == 10:
            return dt.date.fromisoformat(str(value)).isoformat()
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return str(value)
        local = parsed.astimezone(ZoneInfo("America/Chicago"))
        time_text = local.strftime("%I:%M %p").lstrip("0")
        return f"{local.strftime('%b')} {local.day}, {local.year} · {time_text} {local.tzname()}"
    except (ValueError, TypeError):
        return str(value)


def _public_age(value) -> str:
    if not value:
        return "Unavailable"
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        seconds = int((dt.datetime.now(dt.timezone.utc) - parsed.astimezone(dt.timezone.utc)).total_seconds())
    except (ValueError, TypeError):
        return "Unavailable"
    if seconds < -CLOCK_SKEW_TOLERANCE_SECONDS:
        return "Unavailable"
    seconds = max(0, seconds)
    if seconds < 60:
        return "Just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} hr ago"
    return f"{hours // 24} days ago"


def render_public_dashboard(config: dict) -> str:
    state = _dashboard_state(config)
    sources = state.get("sources") or {}
    counts = state.get("counts") or {}
    workers = state.get("workers") or {}
    mngac = _mngac_data(state)
    parcel_counts = standard_field_counts("parcel")
    # A missing count is unavailable, never a measured zero.
    known = {key: counts.get(key) for key in ("ok", "warn", "error")
             if type(counts.get(key)) is int and counts.get(key) >= 0}
    healthy = known.get("ok", "—")
    issues = known["warn"] + known["error"] if "warn" in known and "error" in known else "—"
    published_at = state.get("public_published_at")
    publication_healthy, publication_health = _publication_health(state, max_age_seconds=_publication_max_age_seconds())
    publication_reporting = "Current" if publication_healthy else "Overdue" if publication_health.get("reason") == "publication_too_old" else "Unknown"
    checked_at = _latest(source.get("checked_at") for source in sources.values())
    now = dt.datetime.now(dt.timezone.utc)
    stale_after = dt.timedelta(minutes=int(config.get("source_stale_minutes", 1560)))
    overdue = sum(bool((stamp := _plausible_time(source.get("checked_at"), now)) and now - stamp > stale_after) for source in sources.values())
    # A check time beyond the skew tolerance in the future is unknown, not current.
    unknown_checks = sum(_plausible_time(source.get("checked_at"), now) is None for source in sources.values())
    research = load_parcel_access()
    profiles = _county_profiles(config, state, research)
    monitoring = county_profile_counts(profiles)

    rows = []
    for source_id, source in sorted(
        sources.items(),
        key=lambda item: str((item[1] or {}).get("name") or item[0]).lower(),
    ):
        name = source.get("name") or source_id
        status = source.get("status") or "unknown"
        rows.append(
            f'<tr data-name="{_esc(str(name).lower())}" data-status="{_esc(status)}">'
            f'<td><a href="/source?{urllib.parse.urlencode({"id": source_id})}"><strong>{_esc(name)}</strong></a>'
            f'<br><span class="subtext">{_esc(source.get("category") or "Other")}</span></td>'
            f'<td>{_esc(source.get("provider") or "—")}</td>'
            f'<td><span class="pill {_status_class(status)}">{_esc(source_status_label(status))}</span></td>'
            f'<td>{_esc(f"{source.get("feature_count"):,}" if isinstance(source.get("feature_count"), int) else source.get("feature_count") or "—")}</td>'
            f'<td>{_esc(source.get("change_count") if source.get("change_count") is not None else "—")}</td>'
            f'<td>{_esc(_public_time(source.get("last_success_at")))}</td>'
            '</tr>'
        )

    worker_cards = []
    for name in sorted(workers):
        worker = workers[name] or {}
        status = str(worker.get("overall") or "unknown")
        reported = _plausible_time(worker.get("last_report_at") or worker.get("checked_at"), now)
        reporting = "Reporting unknown" if reported is None else "Reporting overdue" if now - reported > dt.timedelta(minutes=int(config.get("worker_stale_minutes", 1560))) else "Reporting on time"
        worker_cards.append(
            '<div class="card worker-card">'
            f'<div><h3><span class="status-dot {_status_class(status)}"></span>{_esc(name.title())} monitoring system</h3>'
            f'<span class="subtext" data-worker-report="{_esc(name)}">{_esc({"ok": "Checks passing", "warn": "Some checks need attention", "error": "Checks failed"}.get(status, "Unknown"))} · {_esc(reporting)}</span></div>'
            '<div class="worker-meta">'
            f'<div><span class="muted">Sources</span><strong>{_esc(worker.get("source_count", "—"))}</strong></div>'
            f'<div><span class="muted">Last fully successful worker run</span><strong>{_esc(_public_time(worker.get("last_success_at")))}</strong></div>'
            f'<div><span class="muted">Latest monitoring report</span><strong>{_esc(_public_time(worker.get("last_report_at") or worker.get("checked_at")))}</strong></div>'
            '</div></div>'
        )

    map_data = {}
    for county_name, county in ((mngac or {}).get("counties") or {}).items():
        map_data[county_name] = {
            "pct": county.get("mandatory_population_percent"),
            "all_pct": county.get("field_population_percent"),
            "records": county.get("record_count"),
            "fields": county.get("fields_with_values"),
            "field_count": county.get("field_count"),
            "slug": county.get("slug"),
        }
    map_json = json.dumps(map_data, ensure_ascii=False).replace("</", "<\\/")
    map_svg = _mngac_map_svg(width=620, height=560)
    map_svg = map_svg.replace('</svg>', status_patterns() + '</svg>')
    summary = summary_for(config, state, profiles=profiles, research=research)
    profile_panel = render_inline_county_panel(revision=summary["content_revision"])
    county_options = ''.join(f'<option value="{_esc(slug)}">{_esc(p["county"]["name"])} County</option>'
                             for slug, p in sorted(profiles.items(), key=lambda item: item[1]["county"]["name"]))
    monitoring_json = json.dumps({slug: p["monitoring"]["paths"] for slug, p in profiles.items()})
    status_json = json.dumps({slug: county_map_status(p) for slug, p in profiles.items()})
    status_styles_json = json.dumps({key: {'label': label, 'fill': f'url(#{pattern})' if pattern else color}
                                   for key, (label, color, pattern) in MAP_STATUSES.items()})

    body = f"""
<div class="summary-v2">
  <div class="card"><div class="muted">Data sources monitored</div><div class="metric">{len(sources)}</div><span class="subtext">Some sources cover multiple counties.</span></div>
  <div class="card"><div class="muted">Sources passing their last check</div><div class="metric ok">{healthy}</div><span class="subtext">A successful check does not confirm data accuracy.</span></div>
  <div class="card"><div class="muted">Sources needing attention</div><div class="metric">{issues}</div><span class="subtext">Based on the latest result for each source.</span></div>
  <div class="card"><div class="muted">Counties with parcel observations</div><div class="metric">{monitoring["active"]}/{monitoring["total"]}</div><span class="subtext">{monitoring["mngeo_open"]} through MnGeo · {monitoring["county_direct"]} directly from counties · {monitoring["both"]} through both. Each county counted once.</span></div>
</div>
<p class="mngac-note">Explore data availability below, or <a href="/mngac">compare county data completeness</a>.</p>

<div class="activity-strip">
  <div class="card"><div class="muted">Dashboard updated</div><div class="metric" data-age-kind="publication" data-age-time="{_esc(published_at or "")}">{_esc(_public_age(published_at))}</div><span id="public-publication-time" class="subtext">{_esc(_public_time(published_at))}</span><p>The dashboard can be updated without running a new source check.</p><p id="public-publication-status">Dashboard update status: {_esc(publication_reporting)}</p></div>
  <div class="card"><div class="muted">Latest source check</div><div class="metric" data-age-time="{_esc(checked_at or "")}">{_esc(_public_age(checked_at))}</div><span class="subtext">{_esc(_public_time(checked_at))}</span><p>Most recent source check, including failed checks. Other sources may have older checks. This is separate from when the provider updated its data.</p><p id="source-reporting-status" class="{"warn" if overdue or unknown_checks else "muted"}">Source checks: {overdue} overdue · {unknown_checks} without a check time. Checks become overdue after {stale_after.total_seconds() / 3600:g} hours.</p></div>
</div>

<div class="section-head"><div><h2>Explore Minnesota GIS data</h2><p>Select any county to see its monitoring summary and field coverage.</p></div><a href="/counties">All 87 counties →</a></div>
<div class="hero-panel overview-county-explorer">
  <div class="card mngac-map-panel" id="overview-map-pane">
    <div class="overview-controls">
      <label>Map view<select id="overview-metric"><option value="schema">Data availability and standards</option><option value="monitoring">Sources used for checks</option><option value="completeness">Completeness across all standard fields</option></select></label>
      <label for="overview-county-select">Find a county<select id="overview-county-select"><option value="">Choose a county…</option>{county_options}</select></label>
    </div>
    <div class="overview-map-content">{map_svg}<div id="overview-legend"></div></div>
    <p class="subtext overview-map-note" id="overview-map-note"></p>
  </div>
  <div class="card hero-copy" id="home-county-pane" role="region" aria-labelledby="home-county-name">
    <div class="muted">Selected county</div>
    <h2 id="home-county-name">Choose a county</h2>
    <p id="home-county-detail">Choose a county to see available parcel data, source checks, and completeness results.</p>
    <div class="hero-stat">
      <div><small>Completeness across all standard fields</small><b id="home-county-all-rate">—</b></div>
      <div><small>Parcel records</small><b id="home-county-records">—</b></div>
      <div><small>Fields with values</small><b id="home-county-fields">—</b></div>
      <div><small>Required fields filled</small><b id="home-county-rate">—</b></div>
    </div>
    <div class="hero-actions" style="margin-top:16px">
      <a id="home-county-link" class="primary" href="/counties">Open county profile</a>
      <a id="home-county-gac-link" href="/mngac">Explore county data completeness</a>
    </div>
    <p id="home-county-profile-status" role="status"></p>
    <div id="home-county-profile" aria-busy="false"></div>
    <section id="home-county-infographics" aria-labelledby="county-coverage-title" hidden>
      <h3 id="county-coverage-title">County field coverage</h3>
      <div class="county-coverage-rings">
        <div><div class="county-coverage-ring unavailable" id="county-coverage-all" role="img" aria-label="Completeness across all standard fields: No data"><b id="county-coverage-all-value">No data</b></div><small>All {parcel_counts["fields"]} fields</small></div>
        <div><div class="county-coverage-ring unavailable" id="county-coverage-mandatory" role="img" aria-label="Required fields filled: No data"><b id="county-coverage-mandatory-value">No data</b></div><small>Mandatory fields (7)</small></div>
      </div>
      <div class="county-field-coverage" id="county-field-coverage" role="img" aria-label="Fields with values: No data">
        <div><span>Fields with values</span><b id="county-field-coverage-value">No data</b></div>
        <div class="county-field-track" aria-hidden="true"><i id="county-field-coverage-fill"></i></div>
      </div>
      <p class="subtext">Completeness is the share of fields with a value across the parcel records. The bar counts fields with at least one value. Optional fields may be blank. Filled values may still be inaccurate; these are not compliance scores.</p>
    </section>
  </div>
</div>

<div class="section-head"><div><h2>Data sources</h2><p>Sources checked by Watchtower. One statewide source may include many counties.</p></div><span>{len(sources)} data sources · {monitoring["active"]} counties with parcel observations</span></div>
<div class="card" id="datasets">
  <div class="filters"><input id="q" aria-label="Search data sources" placeholder="Search data sources…"><select id="health" aria-label="Source health"><option value="">All statuses</option><option value="ok">Source responding</option><option value="warn">Needs attention</option><option value="error">Check failed</option></select></div>
  <table><thead><tr><th>Data source</th><th>Provided by</th><th>Status</th><th>Records</th><th>Changes</th><th>Last successful check</th></tr></thead><tbody>{"".join(rows)}</tbody></table>
</div>

<details class="card profile-evidence"><summary>Technical details and research</summary><h2>Monitoring system status</h2><p>A dashboard update does not mean a new check ran. These times show when the monitoring system last sent results.</p>
<div class="grid worker-grid">{"".join(worker_cards) or '<div class="card muted">System metadata is unavailable.</div>'}</div>
<h3>Parcel source research</h3>{research_summary(profiles)}</details>
<section class="card public-about" id="about-watchtower" aria-labelledby="watchtower-about-title">
  <div class="public-about-header">
    <div class="public-about-heading">
      <span class="public-about-eyebrow">About this project</span>
      <h2 id="watchtower-about-title">Making Minnesota GIS data easier to understand.</h2>
      <p class="public-about-lead"><strong>{_esc(PRODUCT_NAME)} is an open-source ClearParcel project</strong> focused on making Minnesota GIS data easier to understand. It brings together public dataset availability, source monitoring, county access research, and data completeness results—helping people explore GIS data and see what has changed.</p>
    </div>
    <a class="public-about-link" href="https://github.com/clearparcel/GIS-Data-Watchtower" target="_blank" rel="noopener noreferrer" >View on GitHub<span class="sr-only"> (opens in a new tab)</span> <span aria-hidden="true">↗</span></a>
  </div>
  <p class="public-about-disclaimer"><strong>Disclaimer:</strong> Results are informational, may be incomplete or outdated, and are not official property records or a standards-compliance grade. Confirm current information and reuse terms with the original data provider.</p>
</section>

{SCRIPT_TAG}
(function(){{
  const countyData={map_json};
  const root=document;
  const monitoringPaths={monitoring_json};
  const countyStatuses={status_json},statusStyles={status_styles_json};
  const selector=root.getElementById("overview-metric");
  root.querySelectorAll('.mngac-county').forEach(p=>p.setAttribute('aria-pressed','false'));
  let selectedPath=null;
  function monitoringLabel(paths){{
    return paths.length===2?'Checks through both county and statewide data':paths.includes('county-direct')?'Checks through the county’s data source':paths.includes('mngeo-open')?'Checks through statewide MnGeo data':'No parcel source currently checked';
  }}
  function updateDescription(){{
    const detail=root.getElementById('home-county-detail');
    if(selector.value==='schema'){{
      detail.textContent=selectedPath?statusStyles[countyStatuses[selectedPath.dataset.slug]].label+'. This describes available data and checked field names. Statewide completeness results are shown separately; these are not compliance scores.':'Choose a county to see available parcel data, source checks, and completeness results.';
    }}else if(selector.value==='monitoring'){{
      detail.textContent=selectedPath?monitoringLabel(monitoringPaths[selectedPath.dataset.slug]||[])+'. The completeness results below use statewide parcel data.':'The map shows the sources Watchtower uses: county data, statewide MnGeo data, or both. Select a county for check status and completeness.';
    }}else{{
      const d=selectedPath&&countyData[selectedPath.dataset.county];
      detail.textContent=!selectedPath?'The map shows completeness across all {parcel_counts["fields"]} Minnesota GAC parcel-transfer fields. Unavailable statewide completeness remains distinct from 0%.':!d||d.all_pct==null?'Statewide completeness is unavailable for this county. These statistics are separate from county-direct monitoring; no 0% value is inferred.':'Share of fields containing values across all {parcel_counts["fields"]} parcel-transfer fields for this county. These statistics are separate from county-direct monitoring and do not measure standards compliance.';
    }}
  }}
  function updateOverview(){{
    const monitoring=selector.value==="monitoring";
    const schema=selector.value==='schema';
    root.querySelectorAll(".mngac-county").forEach(p=>{{
      const paths=monitoringPaths[p.dataset.slug]||[],d=countyData[p.dataset.county];
      p.style.fill=schema?statusStyles[countyStatuses[p.dataset.slug]].fill:monitoring?(paths.length===2?"#4c9b7b":paths.includes("county-direct")?"#3c708f":paths.includes("mngeo-open")?"#315373":"#3a4556"):fill(d&&d.all_pct);
      const label=schema?statusStyles[countyStatuses[p.dataset.slug]].label:monitoring?monitoringLabel(paths):d&&d.all_pct!=null?Number(d.all_pct).toFixed(2)+'% completeness across all standard fields':'Statewide completeness is unavailable';
      p.setAttribute('aria-label',p.dataset.county+' County, '+label);
    }});
    updateDescription();
    root.getElementById("overview-legend").innerHTML=schema?{json.dumps(status_legend())}:monitoring?'<div class="mngac-legend" role="group" aria-label="Monitoring path legend"><span><i class="mngac-swatch" style="background:#4c9b7b"></i>Both sources</span><span><i class="mngac-swatch" style="background:#3c708f"></i>County source</span><span><i class="mngac-swatch" style="background:#315373"></i>MnGeo open</span><span><i class="mngac-swatch" style="background:#3a4556"></i>No current checks</span></div>':{json.dumps(percentage_legend())};
    root.getElementById('overview-map-note').textContent=schema?'Standard-format availability is based on statewide MnGeo data or field names checked in a county source. A county may also offer other formats. Unconfirmed availability remains separate from a finding that no open data was found.':monitoring?'This view shows where Watchtower gets its check results. It does not list every available parcel dataset.':'Completeness measures filled values across all {parcel_counts["fields"]} standard fields. Optional fields may be blank. Filled values may still be inaccurate. Unavailable results are not shown as 0%.';
  }}
  selector.addEventListener("change",updateOverview);
  {percentage_color_js()}
  const fill=percentageColor;
  function show(name,path){{
    selectedPath=path;
    root.getElementById('overview-county-select').value=path.dataset.slug;
    window.watchtowerRefresh?.save();
    const d=countyData[name];
    root.querySelectorAll('.mngac-county').forEach(p=>{{p.classList.toggle('selected',p===path);p.setAttribute('aria-pressed',String(p===path))}});
    root.getElementById('home-county-name').textContent=name+' County';
    const rate=root.getElementById('home-county-rate'), rec=root.getElementById('home-county-records'), fields=root.getElementById('home-county-fields'), link=root.getElementById('home-county-link');
    if(!d){{
      rate.textContent='Unavailable';rec.textContent='—';fields.textContent='—';
    }}else{{
      rate.textContent=d.pct==null?'—':Number(d.pct).toFixed(2)+'%';
      rec.textContent=d.records==null?"Not available":Number(d.records).toLocaleString();
      // The observed denominator is shown only when measured; never a guessed total.
      fields.textContent=(d.fields==null?'—':d.fields)+' / '+(Number.isInteger(d.field_count)&&d.field_count>0?d.field_count:'—');
    }}
    const slug=(d&&d.slug)||path.dataset.slug||'';
    link.href=slug?'/county?slug='+encodeURIComponent(slug):'/counties';
    root.getElementById('home-county-all-rate').textContent=d&&d.all_pct!=null?Number(d.all_pct).toFixed(2)+'%':'Unavailable';
    root.getElementById('home-county-gac-link').href='/mngac?standard=parcel&view=county&county='+encodeURIComponent(slug);
    window.watchtowerCountyPane?.load(slug,d);
    updateDescription();
  }}
  root.querySelectorAll('.mngac-county').forEach(p=>{{
    p.addEventListener('click',()=>show(p.dataset.county,p));
    p.addEventListener('keydown',e=>{{if(e.key==='Enter'||e.key===' '){{e.preventDefault();show(p.dataset.county,p)}}}});
  }});
  updateOverview();
  root.getElementById('overview-county-select').addEventListener('change',event=>{{
    const path=[...root.querySelectorAll('.mngac-county')].find(p=>p.dataset.slug===event.target.value);
    if(path){{show(path.dataset.county,path);return}}
    selectedPath=null;
    root.querySelectorAll('.mngac-county').forEach(p=>{{p.classList.remove('selected');p.setAttribute('aria-pressed','false')}});
    root.getElementById('home-county-name').textContent='Choose a county';
    for(const id of ['home-county-rate','home-county-records','home-county-fields','home-county-all-rate'])root.getElementById(id).textContent='—';
    root.getElementById('home-county-link').href='/counties';root.getElementById('home-county-gac-link').href='/mngac';
    window.watchtowerCountyPane?.clear();updateDescription();window.watchtowerRefresh?.save();
  }});
}})();
function filterRows(){{
  const q=document.getElementById('q').value.toLowerCase(),h=document.getElementById('health').value;
  document.querySelectorAll('#datasets tbody tr').forEach(r=>{{r.hidden=!((!q||r.dataset.name.includes(q))&&(!h||r.dataset.status===h))}});
}}
document.getElementById('q').addEventListener('input',filterRows);
document.getElementById('health').addEventListener('change',filterRows);
</script>
{profile_panel}
"""
    return _layout(PRODUCT_NAME, body, refresh_seconds=30, static=True)

def render_public_source(config: dict, source_id: str) -> str:
    source = (_dashboard_state(config).get("sources") or {}).get(source_id)
    if not source:
        return _layout(
            page_title("Source not found"),
            '<div class="card"><h2>Source not found</h2><p><a href="/">Return to dashboard</a></p></div>',
            refresh_seconds=30,
            static=True,
        )

    permission = CountyPermission.index_by_slug(load_parcel_access()).get(str(source.get("county_slug") or "").strip().lower())
    shown, note = CountyPermission.display(source, permission)
    note_html = f'<div class="card"><p>{_esc(note)}</p></div>' if note else ""
    body = (
        '<p><a href="/">← Watchtower overview</a></p>'
        '<div class="grid">'
        f'<div class="card"><div class="muted">Data source</div><h2>{_esc(source.get("name") or source_id)}</h2></div>'
        f'<div class="card"><div class="muted">Status</div><div class="metric {_status_class(shown)}">{_esc(source_status_label(shown))}</div></div>'
        f'<div class="card"><div class="muted">Records</div><div class="metric">{_esc(f"{source.get("feature_count"):,}" if isinstance(source.get("feature_count"), int) else "—")}</div></div>'
        '</div>'
        '<div class="card"><h2>Public monitoring summary</h2><dl class="definition-list">'
        f'<dt>Provided by</dt><dd>{_esc(source.get("provider") or "—")}</dd>'
        f'<dt>Data type</dt><dd>{_esc(source.get("category") or "—")}</dd>'
        f'<dt>Latest successful source check</dt><dd>{_esc(_public_time(source.get("last_success_at")))}</dd>'
        f'<dt>Reporting</dt><dd>{_esc(source.get("reporting") or "current")}</dd>'
        f'<dt>Changes detected since the previous check</dt><dd>{_esc(source.get("change_count") if source.get("change_count") is not None else "Not recorded")}</dd>'
        f'<dt>Data fields available</dt><dd>{_esc(source.get("field_count") if source.get("field_count") is not None else "—")}</dd>'
        f'<dt>Records missing parcel numbers</dt><dd>{_esc(source.get("parcel_id_null_count") if source.get("parcel_id_null_count") is not None else "Not checked")}</dd>'
        f'<dt>Extra records with repeated parcel numbers</dt><dd>{_esc(source.get("duplicate_id_extra_rows") if source.get("duplicate_id_extra_rows") is not None else "Not checked")}</dd>'
        f'<dt>Records missing map shapes</dt><dd>{_esc(source.get("null_geometry_count") if source.get("null_geometry_count") is not None else "Not checked")}</dd>'
        '</dl></div>'
        + note_html
    )
    if source.get('county_slug') and source.get('category') == 'Parcels':
        body += '<details class="card profile-evidence"><summary>Technical field details</summary>' + render_direct_schema_findings([direct_schema_assessment(source_id, source)]) + '</details>'
    return _layout(
        page_title(f'Data Source — {source.get("name") or source_id}'),
        body,
        refresh_seconds=30,
        static=True,
    )



# Health and reporting labels depend on the current time as well as the
# stored state: rebuild cached profiles/exports at least this often so
# "current" turns "overdue" even when publication has stalled.
FRESHNESS_RECOMPUTE_SECONDS = 600


def _freshness_bucket() -> bytes:
    return str(int(time.time() // FRESHNESS_RECOMPUTE_SECONDS)).encode()


class _PublicStateCache:
    def __init__(self) -> None:
        self.root = Path(os.environ.get("WATCHTOWER_PUBLIC_WORKDIR", "/tmp/watchtower-public"))
        self.root.mkdir(parents=True, exist_ok=True)
        self.raw_path = self.root / "aggregate-raw.json"
        self.public_path = self.root / "aggregate-public.json"
        self.history_path = self.root / "history-empty.jsonl"
        self.history_path.touch(exist_ok=True)
        self.storage = backend_from_env(self.root)
        self.directory_storage = None
        self.directory_refresh_seconds = 0
        self._directory_lock = threading.Lock()
        self._directory_value = {}
        self._directory_read_at = None
        self.directory_failed = False
        self._research = None
        self._research_digest = None
        self.object_name = os.environ.get("WATCHTOWER_AGGREGATE_OBJECT", "aggregate-state.json")
        self.refresh_seconds = max(5, min(int(os.environ.get("WATCHTOWER_PUBLIC_REFRESH_SECONDS", "30")), 300))
        self._last_refresh = 0.0
        self._last_attempt = 0.0
        self._refresh_lock = threading.Lock()
        self._export_lock = threading.Lock()
        self._snapshot_key = None
        self._snapshot_value = None
        self._xlsx_value = None
        self._county_lock = threading.Lock()
        self._county_key = None
        self._county_inputs: dict | None = None
        self._county_values: dict[str, dict] = {}
        self._view_key = None
        self._view_value = None
        self.last_refresh_error = False

    @property
    def stale(self) -> bool:
        return self.last_refresh_error

    @property
    def config(self) -> dict:
        return {
            "state_file": str(self.public_path),
            "aggregate_state_file": str(self.public_path),
            "history_file": str(self.history_path),
            "sources": [],
            "_public_mode": True,
            "worker_stale_minutes": int(os.environ.get("WATCHTOWER_WORKER_STALE_MINUTES", "1560")),
            "source_stale_minutes": int(os.environ.get("WATCHTOWER_SOURCE_STALE_MINUTES", "1560")),
            "publication_max_age_seconds": _publication_max_age_seconds(),
        }

    def refresh(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and self.public_path.is_file() and now - self._last_refresh < self.refresh_seconds:
            return
        # Back off after storage errors and let concurrent requests use the
        # last-known snapshot while one refresh is in flight.
        if not force and self.public_path.is_file() and now - self._last_attempt < self.refresh_seconds:
            return
        if not self._refresh_lock.acquire(blocking=False):
            if self.public_path.is_file():
                return
            self._refresh_lock.acquire()
        try:
            now = time.monotonic()
            self._last_attempt = now
            if not self.storage.download(self.object_name, self.raw_path):
                raise FileNotFoundError(f"aggregate object not found: {self.object_name}")
            raw = strict_json.loads(self.raw_path.read_text(encoding="utf-8"))
            # Never replace a good snapshot with a structurally invalid one;
            # the failed refresh stays visible through stale/refresh_failed.
            validate_snapshot_structure(raw)
            public = sanitize_public_render_state(raw)
            tmp = self.public_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(public, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.public_path)
            self._last_refresh = now
            self.last_refresh_error = False
        except Exception:
            self.last_refresh_error = True
            if not self.public_path.is_file():
                raise
        finally:
            self._refresh_lock.release()

    @staticmethod
    def _state_key(state_bytes: bytes) -> str:
        identity = application_identity()
        return hashlib.sha256(
            state_bytes + str(identity.get("revision")).encode() + str(identity.get("version")).encode()
            + _freshness_bucket()
        ).hexdigest()

    def _ensure_snapshot(self) -> dict:
        directory = self.directory()
        key = self._directory_key(self._state_key(self.public_path.read_bytes()), directory)
        if key != self._snapshot_key:
            self._snapshot_value = _statewide_snapshot({**self.config, "_county_directory": directory})
            self._xlsx_value = None
            self._snapshot_key = key
        return self._snapshot_value

    def snapshot(self) -> dict:
        with self._export_lock:
            return self._ensure_snapshot()

    def directory(self) -> dict:
        if self.directory_storage is None:
            return {}
        with self._directory_lock:
            now = time.monotonic()
            interval = max(5, self.directory_refresh_seconds) if self.directory_failed else self.directory_refresh_seconds
            if self._directory_read_at is None or now - self._directory_read_at >= interval:
                self._directory_read_at = now
                try:
                    self._directory_value = read_public_directory(self.directory_storage)
                    self.directory_failed = False
                except Exception:
                    self.directory_failed = True
                    raise
            if self.directory_failed:
                raise OSError("county directory refresh unavailable")
            return self._directory_value

    @staticmethod
    def _directory_key(state_key: str, directory: dict) -> str:
        if not directory:
            return state_key
        return hashlib.sha256(state_key.encode("ascii") + json.dumps(directory, sort_keys=True).encode("ascii")).hexdigest()

    def county_snapshot(self, slug: str) -> dict | None:
        """County export, computed once per published state.

        The statewide state and county profiles are built once per state key
        and reused for every county; only real county slugs are cached. A
        separate lock keeps page views from waiting behind county exports.
        """
        with self._county_lock:
            state_bytes = self.public_path.read_bytes()
            directory = self.directory()
            key = self._directory_key(self._state_key(state_bytes), directory)
            if key != self._county_key:
                config = {**self.config, "_render_state": strict_json.loads(state_bytes.decode("utf-8-sig")),
                          "_county_directory": directory}
                state = _dashboard_state(config)
                research = load_parcel_access()
                self._county_inputs = {"config": config, "state": state, "research": research,
                                       "profiles": _county_profiles(config, state, research),
                                       "gac_views": {}}
                self._county_values = {}
                self._county_key = key
            if slug not in self._county_values:
                inputs = self._county_inputs
                value = _county_snapshot(inputs["config"], slug, state=inputs["state"],
                                         profiles=inputs["profiles"], research=inputs["research"],
                                         gac_views=inputs["gac_views"])
                if value is None:
                    return None
                self._county_values[slug] = value
            return self._county_values[slug]

    def view(self) -> dict:
        """Capture an immutable state/profile/summary bundle for one request."""
        with self._export_lock:
            state_bytes = self.public_path.read_bytes()
            # Bundled research is immutable for the lifetime of this application
            # process. Keep this private to the cache; load_parcel_access callers
            # elsewhere still receive their own mutable documents.
            if self._research is None:
                self._research = load_parcel_access()
                self._research_digest = hashlib.sha256(json.dumps(self._research, sort_keys=True).encode()).digest()
            research = self._research
            key = hashlib.sha256(state_bytes + self._research_digest
                                 + json.dumps(application_identity(), sort_keys=True).encode()
                                 + json.dumps(self.config, sort_keys=True).encode()
                                 + _freshness_bucket()).hexdigest()
            if key != self._view_key:
                state = sanitize_public_render_state(strict_json.loads(state_bytes.decode("utf-8-sig")))
                profiles = _county_profiles(self.config, state, research)
                summary = summary_for(self.config, state, profiles=profiles, research=research)
                self._view_value = {"state": state, "profiles": profiles, "summary": summary}
                self._view_key = key
            return {**self._view_value, "summary": {**self._view_value["summary"], "refresh_failed": self.stale}}

    def snapshot_xlsx(self) -> bytes:
        with self._export_lock:
            snapshot = self._ensure_snapshot()
            if self._xlsx_value is None:
                rendered = _snapshot_xlsx(snapshot)
                if len(rendered) > 32 * 1024 * 1024:
                    raise RuntimeError("rendered public export exceeds cache size limit")
                self._xlsx_value = rendered
            return self._xlsx_value


def _public_request_timeout_seconds() -> int:
    try:
        value = int(os.environ.get("WATCHTOWER_PUBLIC_REQUEST_TIMEOUT_SECONDS", "10"))
    except (TypeError, ValueError):
        value = 10
    return max(2, min(value, 60))


def serve_public(host: str = "0.0.0.0", port: int = 8080, *, county_directory_root: Path | None = None) -> None:
    cache = _PublicStateCache()
    hosted_bucket = hosted_public_county_bucket(os.environ)
    storage_errors = (OSError, ValueError, StorageConflictError)
    if county_directory_root is not None:
        if hosted_bucket is not None:
            raise ValueError("select either a local or hosted county directory")
        cache.directory_storage = LocalStorage(county_directory_root)
    if hosted_bucket is not None:
        from google.api_core.exceptions import GoogleAPICallError
        from google.auth.exceptions import GoogleAuthError
        from .storage import GCSStorage
        cache.directory_storage = GCSStorage(hosted_bucket)
        cache.directory_refresh_seconds = 4
        storage_errors += (GoogleAPICallError, GoogleAuthError)
    directory_enabled = county_directory_root is not None or hosted_bucket is not None
    cache.refresh(force=True)
    max_connections = max(1, min(int(os.environ.get("WATCHTOWER_PUBLIC_MAX_CONNECTIONS", "64")), 256))
    max_publication_age_seconds = _publication_max_age_seconds()
    pdf_enabled = directory_enabled and importlib.util.find_spec("reportlab") is not None
    pdf_slots = threading.BoundedSemaphore(2)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, content: str, content_type: str = "text/html; charset=utf-8"):
            if cache.stale and content_type.startswith("text/html"):
                content = content.replace(
                    "<main class=\"public-main\">",
                    '<main class="public-main"><div class="mngac-note warn" role="status">'
                    'Showing a cached public snapshot because the latest storage refresh failed.</div>',
                    1,
                )
            if status == 200 and content_type.startswith("text/html") and "</head>" in content:
                revision = getattr(self, "_render_revision", None)
                if revision:
                    content = content.replace("</head>", '<meta data-content-revision="' + revision + '"></head>', 1)
                presentation = getattr(self, "_presentation_revision", None)
                if presentation:
                    content = content.replace("</head>", '<meta data-presentation-revision="' + presentation + '"></head>', 1)
            analytics_sources = posthog_csp_sources()
            # Only scripts our templates wrote are allowed (by hash); markers are
            # removed from every response so the per-process secret never leaves.
            content, csp_header = secure_html(
                content if content_type.startswith("text/html") else strip_markers(content),
                script_origins=(analytics_sources[0],) if analytics_sources else (),
                connect_origins=(analytics_sources[1],) if analytics_sources else ())
            raw = content.encode("utf-8")
            status, raw, headers = encode_response(status, raw, content_type,
                self.headers.get("Accept-Encoding", ""), self.headers.get("If-None-Match"))
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            if status != 304:
                self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-cache" if status in {200, 304} else "no-store")
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.send_header("Content-Security-Policy", csp_header)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

        def _send_bytes(self, status: int, raw: bytes, content_type: str, filename: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-cache" if directory_enabled else "public, max-age=30")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

        def do_HEAD(self):
            # Same status and headers as GET (uptime checks often use HEAD); no body.
            return self.do_GET()

        def _county_pdf(self, query):
            if not pdf_enabled:
                return self._send(404, "Not found", "text/plain; charset=utf-8")
            slug = urllib.parse.parse_qs(query).get("slug", [""])[0]
            if not pdf_slots.acquire(blocking=False):
                return self._send(503, "County PDF generation is busy.", "text/plain; charset=utf-8")
            try:
                snapshot = cache.county_snapshot(slug)
                if snapshot is None:
                    return self._send(404, "County not found", "text/plain; charset=utf-8")
                if cache.stale:
                    snapshot = {**snapshot, "snapshot_note": "Showing the last available monitoring snapshot."}
                raw = county_profile_pdf(snapshot)
            except storage_errors + (RuntimeError, ImportError):
                return self._send(503, "County PDF temporarily unavailable.", "text/plain; charset=utf-8")
            finally:
                pdf_slots.release()
            return self._send_bytes(200, raw, "application/pdf", f"{slug}-watchtower.pdf")

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            # Brand images are packaged with the app, so they never wait on storage.
            if dispatch_brand_asset(self, parsed.path):
                return
            # Cloud Run reserves certain run.app paths ending in z. Preserve the
            # legacy external endpoint and provide an equivalent non-reserved path.
            if parsed.path in {"/healthz", "/api/health"}:
                try:
                    cache.refresh()
                    state = strict_json.loads(cache.public_path.read_text(encoding="utf-8"))
                    healthy, payload = _publication_health(state, max_age_seconds=max_publication_age_seconds)
                    if directory_enabled:
                        try:
                            cache.directory()
                            payload["directory_status"] = "available"
                        except storage_errors:
                            healthy = False
                            payload.update(status="unavailable", directory_status="unavailable")
                    if cache.stale:
                        healthy = False
                        payload = {**payload, "status": "stale", "refresh_failed": True}
                    return self._send(200 if healthy else 503, json.dumps(payload, separators=(",", ":")), "application/json; charset=utf-8")
                except Exception:
                    return self._send(503, '{"status":"unavailable"}', "application/json; charset=utf-8")

            try:
                cache.refresh()
            except Exception:
                return self._send(503, "Dashboard data is temporarily unavailable.", "text/plain; charset=utf-8")

            if parsed.path == "/county-profile.pdf":
                return self._county_pdf(parsed.query)
            config = cache.config
            if parsed.path in {"/api/summary", "/api/county-profile", "/", "/counties", "/county", "/mngac", "/source"}:
                view = cache.view()
                if directory_enabled:
                    try:
                        directory = cache.directory()
                    except storage_errors:
                        return self._send(503, "County directory temporarily unavailable.", "text/plain; charset=utf-8")
                    revision = cache._directory_key(view["summary"]["content_revision"], directory)
                    view = {**view, "summary": {**view["summary"], "content_revision": revision},
                            "profiles": with_published_directory(view["profiles"], directory)}
                    config = {**config, "_county_directory": directory, "_directory_refresh": True,
                              "_county_pdf_enabled": pdf_enabled}
                self._render_revision = view["summary"]["content_revision"]
                self._presentation_revision = view["summary"].get("presentation_revision")
                config = {**config, "_render_state": view["state"]}
                if dispatch_public_details(self, parsed.path, parsed.query, view):
                    return
            try:
                if dispatch_snapshot_exports(
                    self, parsed.path, parsed.query, statewide_snapshot=cache.snapshot,
                    county_snapshot=cache.county_snapshot, statewide_xlsx=cache.snapshot_xlsx,
                ):
                    return
            except storage_errors:
                return self._send(503, "Snapshot temporarily unavailable.", "text/plain; charset=utf-8")
            if parsed.path == "/":
                return self._send(200, render_public_dashboard(config))
            if parsed.path == "/counties":
                return self._send(200, render_counties(config))
            if parsed.path == "/county":
                slug = urllib.parse.parse_qs(parsed.query).get("slug", [""])[0]
                status = 200 if slug in view["profiles"] else 404
                return self._send(status, render_county(config, slug))
            # /mngac uses the captured revision; JSON/CSV exports read the current cache, as before.
            if dispatch_gac_routes(parsed.path, parsed.query, config=config, send=self._send):
                return
            if parsed.path == "/source":
                source_id = urllib.parse.parse_qs(parsed.query).get("id", [""])[0]
                status = 200 if (view["state"].get("sources") or {}).get(source_id) else 404
                return self._send(status, render_public_source(config, source_id))
            if parsed.path == "/api/state":
                return self._send(200, cache.public_path.read_text(encoding="utf-8"), "application/json; charset=utf-8")
            if parsed.path in ("/county-profiles.csv", "/parcel-sources.csv"):
                try:
                    snap = cache.snapshot()
                except storage_errors:
                    return self._send(503, "Snapshot temporarily unavailable.", "text/plain; charset=utf-8")
                profiles = {row["parcel_source_profile"]["county"]["slug"]: row["parcel_source_profile"] for row in snap["counties"]}
                export = county_profiles_csv if parsed.path == "/county-profiles.csv" else parcel_sources_csv
                return self._send(200, export(profiles), "text/csv; charset=utf-8")
            return self._send(404, "Not found", "text/plain; charset=utf-8")

        def do_POST(self):
            return self._send(405, "Method not allowed", "text/plain; charset=utf-8")

        def log_message(self, format, *args):
            return

    server = _BoundedThreadingHTTPServer((host, port), Handler, max_connections=max_connections, request_timeout=_public_request_timeout_seconds())
    print(f"{PRODUCT_NAME} public dashboard: http://{host}:{port}")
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
