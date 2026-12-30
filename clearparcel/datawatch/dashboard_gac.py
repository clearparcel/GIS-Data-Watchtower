from __future__ import annotations
from clearparcel.datawatch.csp import SCRIPT_TAG

import json
import urllib.parse

from clearparcel.datawatch import dashboard as _dashboard
from clearparcel.datawatch.county_profile_panel import (
    percentage_color_js,
    percentage_legend,
    profile_time,
)
from clearparcel.datawatch.gac_standards import (
    gac_defaults,
    load_gac_standard,
    normalize_standard_key,
    standard_field_counts,
    observation_grouping_note,
    road_attribution_basis,
)
from clearparcel.datawatch.product import page_title
from .dashboard_gac_counties import navigation, resolve_county, county_map, render_county_results
from .dashboard_copy import COMPLETENESS_NOTE
from .parcel_name_metrics import standard_parcel_metrics


def _n(value) -> str:
    """Thousands-separated integer, or "—" when the statistic is missing."""
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else "—"

def _gac_standard_selector(active: str, county: dict | None = None) -> str:
    return navigation(active, 'statewide', county)


def _render_gac_standard(config: dict, standard_key: str, county: dict | None = None) -> str:
    standard_key = normalize_standard_key(standard_key)
    state = _dashboard._dashboard_state(config)
    data = _dashboard._gac_data(state, standard_key)
    schema = load_gac_standard(standard_key)
    defaults = gac_defaults(standard_key)
    standard = schema.get("standard") or {}
    all_counties = _dashboard._load_counties()
    total_counties = len(all_counties)
    selector = _gac_standard_selector(standard_key, county)
    updated_at = (state.get("public_published_at") if config.get("_public_mode")
                  else (state.get("public_published_at") or state.get("generated_at")))
    publication = f'<p>Dashboard updated: {_dashboard._esc(profile_time(updated_at))}</p>'
    _, gac_source = _dashboard._gac_source(state, standard_key)
    failed_check = (gac_source or {}).get("gac_check_status") in {"error", "unsupported"}
    failure_notice = (
        f'<div class="mngac-note warn" role="status"><strong>Latest configured GAC check failed:</strong> '
        f'{_dashboard._esc((gac_source or {}).get("gac_check_error") or "The result may be from an earlier successful observation.")}</div>'
        if failed_check else ""
    )
    if not data:
        body = (
            selector
            + failure_notice
            + '<p><a href="/counties">← Minnesota counties</a></p>'
            + f'<div class="card"><h2>{_dashboard._esc(standard.get("short_name") or "MN GAC")} data is not available yet</h2>'
            + f'<p>The configured {_dashboard._esc(defaults["dataset_label"])} source has not published a stored '
              'GAC completeness observation. No 0% values are inferred from absence.</p></div>'
            + county_map(standard_key, data)
            + percentage_legend() + publication
        )
        return _dashboard._layout(
            page_title(f'{standard.get("short_name") or "MN GAC"} Completeness'),
            body, refresh_seconds=30 if config.get("_public_mode") else 300, static=bool(config.get("_public_mode")),
            csrf_token=str(config.get("_csrf_token") or "")
        )

    covered = int(data.get("covered_counties") or 0)
    record_count = data.get("record_count")
    field_count = int(data.get("field_count") or len(schema.get("fields") or []))
    mandatory_count = int(data.get("mandatory_field_count") or 0)
    text_population_mode = str(data.get("text_population_mode") or "nonblank")
    overall_pct = data.get("field_population_percent")
    mandatory_pct = data.get("mandatory_population_percent")
    population_scope = str(
        data.get("population_scope") or ("all" if isinstance(overall_pct, (int, float)) else "mandatory")
    ).lower()
    scanned_field_count = int(
        data.get("scanned_field_count")
        or (field_count if population_scope == "all" else mandatory_count)
    )
    scan_note = (
        f"Population is scanned for all {field_count} standard fields."
        if population_scope == "all"
        else f"Provider-safe default: population is scanned for the {mandatory_count} Mandatory fields only; "
             f"all {field_count} standard fields are still schema-checked."
    )
    _, source = _dashboard._gac_source(state, standard_key)
    failure_notice = (
        f'<div class="mngac-note warn" role="status"><strong>Latest configured GAC check failed:</strong> '
        f'{_dashboard._esc((source or {}).get("gac_check_error") or "Showing the last successful observation.")}</div>'
        if (source or {}).get("gac_check_status") in {"error", "unsupported"} else ""
    )
    observed_at = data.get("observed_at") or (source or {}).get("last_success_at") or ((source or {}).get("checked_at") if (source or {}).get("status") == "ok" else None)
    metadata = data.get("county_metadata") or {}
    ng911_count = sum(1 for x in metadata.values() if isinstance(x, dict) and x.get("ng911_upload") is True)
    gac_open_count = sum(1 for x in metadata.values() if isinstance(x, dict) and x.get("gac_open") is True)
    standard_url = _dashboard._safe_url((data.get("standard") or {}).get("source_url") or standard.get("source_url"))
    standard_link = (
        f'<a href="{_dashboard._esc(standard_url)}" target="_blank" rel="noopener">'
        f'{_dashboard._esc(standard.get("short_name") or standard.get("name") or "official standard")}</a>'
        if standard_url else _dashboard._esc(standard.get("short_name") or "official MN GAC standard")
    )

    options = []
    if isinstance(overall_pct, (int, float)):
        options.append(f'<option value="__overall__">All {field_count} fields — share filled</option>')
    options.append('<option value="__mandatory__" selected>Mandatory fields — share filled</option>')
    if population_scope == "all":
        options.append('<option value="__fields_with_values__">Fields with any values — share of standard fields</option>')
    last_section = None
    summaries = data.get("fields") or {}
    field_rows = []
    for spec in schema.get("fields") or []:
        section_name = str(spec.get("section_name") or "Other")
        if section_name != last_section:
            if last_section is not None:
                options.append("</optgroup>")
            options.append(f'<optgroup label="{_dashboard._esc(section_name)}">')
            last_section = section_name
        field = str(spec.get("field") or "")
        stats = summaries.get(field) or {}
        scanned = stats.get("population_scanned") is not False and stats.get("record_count") is not None
        if scanned:
            options.append(
                f'<option value="{_dashboard._esc(field)}">{_dashboard._esc(spec.get("section"))}.{_dashboard._esc(spec.get("order"))} '
                f'{_dashboard._esc(spec.get("label"))} ({_dashboard._esc(field)}) — {_dashboard._esc(spec.get("inclusion"))}</option>'
            )
        populated = stats.get("populated")
        total = stats.get("record_count")
        pct = stats.get("percent")
        median = stats.get("county_median_percent")
        field_control = (
            f'<button type="button" class="mngac-field-select" data-field="{_dashboard._esc(field)}">'
            f'<strong>{_dashboard._esc(spec.get("label"))}</strong></button><details class="profile-evidence"><summary>Technical field name</summary><code>{_dashboard._esc(field)}</code></details>'
            if scanned else
            f'<strong>{_dashboard._esc(spec.get("label"))}</strong><details class="profile-evidence"><summary>Technical field name</summary><code>{_dashboard._esc(field)}</code></details>'
            '<br><span class="subtext">Schema checked · population not scanned in this routine observation</span>'
        )
        field_rows.append(
            f'<tr data-name="{_dashboard._esc((str(spec.get("label") or "")+" "+field).lower())}" '
            f'data-inclusion="{_dashboard._esc(spec.get("inclusion") or "")}">'
            f'<td>{field_control}</td>'
            f'<td>{_dashboard._esc(section_name)}</td><td>{_dashboard._esc(spec.get("inclusion"))}</td>'
            f'<td>{"Present" if stats.get("present_in_source_schema") is True else "Missing" if stats.get("present_in_source_schema") is False else "Unknown"}</td>'
            f'<td>{"Scanned" if scanned else "Not scanned"}</td>'
            f'<td>{_dashboard._esc(f"{populated:,}" if isinstance(populated,int) else "—")} / '
            f'{_dashboard._esc(f"{total:,}" if isinstance(total,int) else "—")}</td>'
            f'<td><strong>{_dashboard._esc(f"{pct:.2f}%" if isinstance(pct,(int,float)) else "—")}</strong></td>'
            f'<td>{_dashboard._esc(f"{median:.2f}%" if isinstance(median,(int,float)) else "—")}</td></tr>'
        )
    if last_section is not None:
        options.append("</optgroup>")

    counties_payload = {}
    slug_map = _dashboard._county_slug_map()
    for county in all_counties:
        name = str(county.get("name") or "")
        stats = (data.get("counties") or {}).get(name)
        meta = metadata.get(name) if isinstance(metadata, dict) else None
        entry = {"slug": slug_map.get(name), "metadata": meta if isinstance(meta, dict) else {}}
        if isinstance(stats, dict):
            entry.update({
                "record_count": stats.get("record_count"),
                "field_population_percent": stats.get("field_population_percent"),
                "mandatory_population_percent": stats.get("mandatory_population_percent"),
                "fields_with_values": stats.get("fields_with_values"),
                "field_count": stats.get("field_count"),
                "fields": stats.get("fields") or {},
            })
        else:
            entry["available"] = False
        counties_payload[name] = entry
    payload = {
        "standard_key": standard_key,
        "record_label": defaults["record_label"],
        "dataset_label": defaults["dataset_label"],
        "field_count": field_count,
        "scanned_field_count": scanned_field_count,
        "population_scope": population_scope,
        "counties": counties_payload,
        "fields": summaries,
    }
    payload_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    export_q = urllib.parse.urlencode({"standard": standard_key})
    record_label = defaults["record_label"]
    road_note = ('<p class="mngac-note">Road associations can include counties without public-data opt-in. '
                 'County scores describe the observed subset, not countywide network coverage. '
                 'Do not sum county counts to obtain a unique statewide total.</p>' if standard_key == "road" else "")
    map_svg = county_map(standard_key, data)
    text_rule_note = (
        "Routine text population is non-null based; empty strings may count as populated in this lightweight observation."
        if text_population_mode == "non_null"
        else "Text population excludes both NULL and empty-string values."
    )
    body = f"""
{selector}
{failure_notice}
<p><a href="/counties">← Minnesota counties</a> ·
<a href="/mngac.csv?{export_q}" data-ph-event="export" data-ph-format="csv">Download field summary (CSV)</a> ·
<a href="/mngac.json?{export_q}" data-ph-event="export" data-ph-format="json">Download GAC data (JSON)</a></p>
<div class="grid primary-grid">
  <div class="card"><div class="muted">Standard fields</div><div class="metric">{field_count}</div><span class="subtext">{_dashboard._esc(standard.get("short_name") or standard.get("name"))} v{_dashboard._esc(standard.get("version") or "—")}. {_dashboard._esc(scan_note)}</span></div>
  <div class="card"><div class="muted">Counties represented</div><div class="metric">{covered}/{total_counties}</div><span class="subtext">{_dashboard._esc(defaults["dataset_label"])} public records in this snapshot.</span></div>
  <div class="card"><div class="muted">NG911 participants</div><div class="metric">{ng911_count if metadata else "—"}/{total_counties}</div><span class="subtext">Participation reported by MnGeo metadata; separate from public-data opt-in.</span></div>
  <div class="card"><div class="muted">GAC public opt-in</div><div class="metric">{gac_open_count if metadata else "—"}/{total_counties}</div><span class="subtext">Counties marked open in MnGeo metadata; separate from NG911 participation.</span></div>
</div>
<div class="activity-strip">
  <div class="card"><div class="muted">Open {_dashboard._esc(record_label)}</div><div class="metric">{_dashboard._esc(f"{record_count:,}" if isinstance(record_count,int) else "—")}</div><span class="subtext">Records used for the current population statistics.</span></div>
  <div class="card"><div class="muted">Required fields filled</div><div class="metric">{_dashboard._esc(f"{mandatory_pct:.2f}%" if isinstance(mandatory_pct,(int,float)) else "—")}</div><span class="subtext">{mandatory_count} Mandatory fields; population is descriptive, not a compliance grade.</span></div>
</div>
<div class="mngac-note"><strong>Interpretation:</strong> this measures whether standardized fields contain values; it is <strong>not a standards-compliance score</strong>. Conditional and Optional fields can legitimately be blank. {_dashboard._esc(text_rule_note)} For public NG911-derived layers, NG911 participation and GAC public-data opt-in are separate facts. Source: {standard_link}. Observation: {_dashboard._format_time_pair(observed_at)}. {_dashboard._esc(observation_grouping_note(standard_key, data))}</div>
{road_note}
<div class="card">
  <div class="section-head"><div><h2>Interactive Minnesota county map</h2><p>Select a field or summary statistic, then select a county.</p></div></div>
  <div class="mngac-controls"><label>Map statistic<select id="mngac-metric">{"".join(options)}</select></label></div>
  <div class="mngac-layout">
    <div class="mngac-map-panel">{map_svg}{percentage_legend()}</div>
    <div class="card mngac-detail"><h3>County results</h3>
      <p>Select a county on the map or use the county search above to open its summary and field-by-field results.</p>
      <p>The map compares counties; the table below is the statewide overview.</p>
    </div>
  </div>
</div>
<div class="section-head"><div><h2>Statewide field completeness</h2><p>{_dashboard._esc(standard.get("short_name") or standard.get("name"))} population across represented {_dashboard._esc(record_label)}. Fields outside the current {_dashboard._esc(population_scope)} scan remain visible for schema coverage but are not assigned a population percentage.</p></div></div>
<div class="card">
  <div class="filters">
    <input id="mngac-q" placeholder="Filter standard fields…" aria-label="Filter MN GAC fields">
    <select id="mngac-inclusion" aria-label="Filter inclusion category"><option value="">All field requirements</option><option value="Mandatory">Required</option><option value="Conditional">Required in some cases</option><option value="If Available">When available</option><option value="Optional">Optional</option></select>
  </div>
  <div class="mngac-table-wrap"><table id="mngac-fields"><thead><tr><th>Field</th><th>Section</th><th>Standard requirement</th><th>Field exists in source</th><th>Values checked</th><th>Records with value</th><th>Share filled statewide</th><th>Typical county share filled</th></tr></thead><tbody>{"".join(field_rows)}</tbody></table></div>
</div>
<script type="application/json" id="mngac-data">{payload_json}</script>
{SCRIPT_TAG}
(function(){{
 const root=document,data=JSON.parse(root.getElementById('mngac-data').textContent),
 metric=root.getElementById('mngac-metric'),paths=[...root.querySelectorAll('.mngac-county')],
 q=root.getElementById('mngac-q'),inc=root.getElementById('mngac-inclusion');
 function meta(k){{if(k==='__overall__')return {{label:'All '+data.field_count+' fields — share filled'}};if(k==='__mandatory__')return {{label:'Mandatory fields — share filled'}};if(k==='__fields_with_values__')return {{label:'Fields with any values — share of standard fields'}};return data.fields[k]||{{label:k}}}}
 function value(n,k){{const c=data.counties[n];if(!c||c.available===false)return null;if(k==='__overall__')return c.field_population_percent;if(k==='__mandatory__')return c.mandatory_population_percent;if(k==='__fields_with_values__')return typeof c.fields_with_values==='number'&&c.field_count?Math.round(c.fields_with_values/c.field_count*10000)/100:null;const f=(c.fields||{{}})[k];return f&&typeof f.percent==='number'?f.percent:null}}
 {percentage_color_js()}
 function update(){{const k=metric.value,mm=meta(k);paths.forEach(p=>{{const v=value(p.dataset.county,k);p.style.fill=percentageColor(v);p.setAttribute('aria-label',p.dataset.county+' County, '+(mm.label||k)+', '+(typeof v==='number'?v.toFixed(2)+'%':'no data'))}})}}
 metric.addEventListener('change',update);root.querySelectorAll('.mngac-field-select').forEach(b=>b.addEventListener('click',()=>{{metric.value=b.dataset.field;update();root.getElementById('mngac-map').scrollIntoView({{behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'center'}})}}));
 function filter(){{const t=(q.value||'').toLowerCase(),c=inc.value;root.querySelectorAll('#mngac-fields tbody tr').forEach(r=>{{r.hidden=!((!t||r.dataset.name.includes(t))&&(!c||r.dataset.inclusion===c))}})}}q.addEventListener('input',filter);inc.addEventListener('change',filter);update();
}})();
</script>
{publication}
"""
    body += _comparison_details(config, state)
    return _dashboard._layout(
        page_title(f'Data completeness — {standard.get("short_name") or "Minnesota data standards"}'),
        body, refresh_seconds=30 if config.get("_public_mode") else 0, static=bool(config.get("_public_mode")),
        csrf_token=str(config.get("_csrf_token") or "")
    )

def render_mngac(config: dict, standard_key: str = "parcel", *, county: str = '', view: str = 'county') -> str:
    standard_key = normalize_standard_key(standard_key)
    if view not in {'county', 'statewide'}:
        raise ValueError('Unsupported MN GAC results view')
    selected_county = resolve_county(county)
    if view == 'county':
        return render_county_results(config, standard_key, selected_county)
    if standard_key != "parcel":
        return _render_gac_standard(config, standard_key, selected_county)
    state = _dashboard._dashboard_state(config)
    data = _dashboard._mngac_data(state)
    updated_at = (state.get("public_published_at") if config.get("_public_mode")
                  else (state.get("public_published_at") or state.get("generated_at")))
    publication = f'<p>Dashboard updated: {_dashboard._esc(profile_time(updated_at))}</p>'
    schema = _dashboard._load_mngac_schema()
    standard = schema.get("standard") or {}
    labels = standard_field_counts(schema=schema)
    all_counties = _dashboard._load_counties()
    total_counties = len(all_counties)
    selector = _gac_standard_selector("parcel", selected_county)
    _, gac_source = _dashboard._mngac_source(state)
    failure_notice = (
        f'<div class="mngac-note warn" role="status"><strong>Latest configured GAC check failed:</strong> '
        f'{_dashboard._esc((gac_source or {}).get("gac_check_error") or "The result may be from an earlier successful observation.")}</div>'
        if (gac_source or {}).get("gac_check_status") in {"error", "unsupported"} else ""
    )
    if not data:
        body = selector + (
            failure_notice +
            '<p><a href="/counties">← Minnesota counties</a></p>'
            '<div class="card"><h2>MN GAC completeness data is not available yet</h2>'
            '<p>The statewide parcel source has not published a stored MNGAC completeness observation. '
            'Once the configured MnGeo statewide parcel check records it, this page will show county and field statistics.</p></div>'
            + county_map(standard_key, data) + percentage_legend() + publication
        )
        return _dashboard._layout(page_title("MN GAC Completeness"), body, refresh_seconds=30 if config.get("_public_mode") else 300, static=bool(config.get("_public_mode")), csrf_token=str(config.get("_csrf_token") or ""))

    covered = int(data.get("covered_counties") or 0)
    uncovered = max(0, total_counties - covered)
    record_count = data.get("record_count")
    record_count_label = f"{record_count:,}" if isinstance(record_count, int) else "Not available"
    field_count = int(data.get("field_count") or len(schema.get("fields") or []))
    overall_pct = data.get("field_population_percent")
    mandatory_pct = data.get("mandatory_population_percent")
    source_id, source = _dashboard._mngac_source(state)
    observed_at = data.get("observed_at") or (source or {}).get("last_success_at") or ((source or {}).get("checked_at") if (source or {}).get("status") == "ok" else None)
    standard_url = _dashboard._safe_url((data.get("standard") or {}).get("source_url") or standard.get("source_url"))
    standard_link = (
        f'<a href="{_dashboard._esc(standard_url)}" target="_blank" rel="noopener">official MN GAC Parcel Data Standard</a>'
        if standard_url else "official MN GAC Parcel Data Standard"
    )

    options = [
        f'<option value="__overall__" selected>All {labels["fields"]} fields — share filled</option>',
        '<option value="__mandatory__">Mandatory fields — share filled</option>',
        '<option value="__fields_with_values__">Fields with any values — share of standard fields</option>',
    ]
    last_section = None
    for spec in schema.get("fields") or []:
        section_name = str(spec.get("section_name") or "Other")
        if section_name != last_section:
            if last_section is not None:
                options.append("</optgroup>")
            options.append(f'<optgroup label="{_dashboard._esc(section_name)}">')
            last_section = section_name
        options.append(
            f'<option value="{_dashboard._esc(spec.get("field"))}">'
            f'{_dashboard._esc(spec.get("section"))}.{_dashboard._esc(spec.get("order"))} {_dashboard._esc(spec.get("label"))} '
            f'({_dashboard._esc(spec.get("field"))}) — {_dashboard._esc(spec.get("inclusion"))}</option>'
        )
    if last_section is not None:
        options.append("</optgroup>")

    field_rows = []
    summaries = data.get("fields") or {}
    for spec in schema.get("fields") or []:
        field = str(spec.get("field") or "")
        stats = summaries.get(field) or {}
        populated = stats.get("populated")
        total = stats.get("record_count")
        pct = stats.get("percent")
        median = stats.get("county_median_percent")
        # Missing statistics stay "—"; they are never shown as zero counties.
        county_values = stats.get("counties_with_values")
        county_values = county_values if isinstance(county_values, int) and not isinstance(county_values, bool) else None
        counties_cell = (f'{county_values}/{total_counties}<br><span class="subtext">{county_values}/{covered} represented counties</span>'
                         if county_values is not None else '—')
        scanned = stats.get("population_scanned") is not False and total is not None
        schema_cell = ("Present" if stats.get("present_in_source_schema") is True
                       else "Missing" if stats.get("present_in_source_schema") is False else "Unknown")
        field_rows.append(
            f'<tr data-name="{_dashboard._esc((str(spec.get("label") or "") + " " + field).lower())}" '
            f'data-inclusion="{_dashboard._esc(spec.get("inclusion") or "")}">'
            f'<td><button type="button" class="mngac-field-select" data-field="{_dashboard._esc(field)}">'
            f'<strong>{_dashboard._esc(spec.get("label"))}</strong></button><details class="profile-evidence"><summary>Technical field name</summary><code>{_dashboard._esc(field)}</code></details></td>'
            f'<td>{_dashboard._esc(spec.get("section_name"))}</td><td>{_dashboard._esc(spec.get("inclusion"))}</td>'
            f'<td>{schema_cell}</td><td>{"Scanned" if scanned else "Not scanned"}</td>'
            f'<td>{counties_cell}</td>'
            f'<td>{_dashboard._esc(f"{populated:,}" if isinstance(populated, int) else "—")} / '
            f'{_dashboard._esc(f"{total:,}" if isinstance(total, int) else "—")}</td>'
            f'<td><strong>{_dashboard._esc(f"{pct:.2f}%" if isinstance(pct, (int,float)) else "—")}</strong></td>'
            f'<td>{_dashboard._esc(f"{median:.2f}%" if isinstance(median, (int,float)) else "—")}</td></tr>'
        )

    counties_payload = {}
    slug_map = _dashboard._county_slug_map()
    for county in all_counties:
        name = str(county.get("name") or "")
        stats = (data.get("counties") or {}).get(name)
        if stats:
            counties_payload[name] = {
                "slug": slug_map.get(name),
                "record_count": stats.get("record_count"),
                "field_population_percent": stats.get("field_population_percent"),
                "mandatory_population_percent": stats.get("mandatory_population_percent"),
                "fields_with_values": stats.get("fields_with_values"),
                "field_count": stats.get("field_count"),
                "fields": stats.get("fields") or {},
            }
        else:
            counties_payload[name] = {"slug": slug_map.get(name), "available": False}

    payload = {
        "counties": counties_payload,
        "fields": summaries,
        "standard": data.get("standard") or standard,
        "total_counties": total_counties,
        "covered_counties": covered,
    }
    payload_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    map_svg = county_map(standard_key, data)
    body = selector + f"""
<p><a href="/counties">← Minnesota counties</a> · <a href="/mngac.csv?standard=parcel" data-ph-event="export" data-ph-format="csv">Download field summary (CSV)</a> · <a href="/mngac.json?standard=parcel" data-ph-event="export" data-ph-format="json">Download MN GAC data (JSON)</a> · <a href="/snapshot.xlsx" data-ph-event="export" data-ph-format="xlsx">Statewide Excel with MN GAC sheets</a></p>
<div class="grid primary-grid">
  <div class="card"><div class="muted">Standard fields</div><div class="metric">{field_count}</div><span class="subtext">{_dashboard._esc(standard.get("name") or "MN GAC Parcel Data Standard")} v{_dashboard._esc(standard.get("version") or "—")}.</span></div>
  <div class="card"><div class="muted">Counties represented</div><div class="metric">{covered}/{total_counties}</div><span class="subtext">Counties currently represented in MnGeo Plan Parcels Open.</span></div>
  <div class="card"><div class="muted">Not represented</div><div class="metric">{uncovered}</div><span class="subtext">Shown as No data on the map, not as 0% populated.</span></div>
  <div class="card"><div class="muted">Open parcel records</div><div class="metric">{record_count_label}</div><span class="subtext">Parcel records included in the current MnGeo statewide open layer.</span></div>
</div>
<div class="activity-strip">
  <div class="card"><div class="muted">Completeness across all standard fields</div><div class="metric">{_dashboard._esc(f"{overall_pct:.2f}%" if isinstance(overall_pct,(int,float)) else "—")}</div><span class="subtext">Record-weighted populated cells across all {labels["fields"]} standard fields for represented counties. Descriptive only.</span></div>
  <div class="card"><div class="muted">Required fields filled</div><div class="metric">{_dashboard._esc(f"{mandatory_pct:.2f}%" if isinstance(mandatory_pct,(int,float)) else "—")}</div><span class="subtext">Share of required fields with a value across the records shown.</span></div>
</div>
<div class="mngac-note"><strong>How to read these percentages:</strong> this page measures whether standardized MNGAC fields contain values. It is <strong>not a compliance score</strong>. Conditional fields may be correctly blank when their condition does not apply; “If Available” fields are only required when the provider has the data; Optional fields may be blank. Required fields are measured separately. The parcel map defaults to all {labels["fields"]} fields because the {labels["mandatory_words"]} mandatory fields can produce tied percentages across counties; you can select the Mandatory metric separately. Neither percentage is a compliance grade. Source: {standard_link}. Observation: {_dashboard._format_time_pair(observed_at)}</div>
{failure_notice}
<div class="card">
  <div class="section-head"><div><h2>Interactive Minnesota county map</h2><p>Select an MN GAC field or summary statistic, then click or keyboard-select any county to inspect it.</p></div></div>
  <div class="mngac-controls">
    <label>Map statistic<select id="mngac-metric">{"".join(options)}</select></label>
  </div>
  <div class="mngac-layout">
    <div class="mngac-map-panel">{map_svg}
      {percentage_legend()}
    </div>
    <div class="card mngac-detail"><h3>County results</h3>
      <p>Select a county on the map or use the county search above to open its summary and field-by-field results.</p>
      <p>The map compares counties; the table below is the statewide overview.</p>
    </div>
  </div>
</div>
<div class="section-head"><div><h2>Statewide data completeness</h2><p>Population across all parcel records currently represented by MnGeo, plus county-level coverage.</p></div></div>
<div class="card">
  <div class="filters">
    <input id="mngac-q" placeholder="Filter standard fields…" aria-label="Filter MN GAC fields">
    <select id="mngac-inclusion" aria-label="Filter inclusion category"><option value="">All field requirements</option><option value="Mandatory">Required</option><option value="Conditional">Required in some cases</option><option value="If Available">When available</option><option value="Optional">Optional</option></select>
  </div>
  <div class="mngac-table-wrap"><table id="mngac-fields"><thead><tr>
    <th>Field</th><th>Section</th><th>Standard requirement</th><th>Field exists in source</th><th>Values checked</th><th>Counties with values</th>
    <th>Records with value</th><th>Share filled statewide</th><th>Typical county share filled</th>
  </tr></thead><tbody>{"".join(field_rows)}</tbody></table></div>
</div>
<script type="application/json" id="mngac-data">{payload_json}</script>
{SCRIPT_TAG}
(function(){{
  const root=document;
  const data=JSON.parse(root.getElementById('mngac-data').textContent);
  const metric=root.getElementById('mngac-metric');
  const paths=[...root.querySelectorAll('.mngac-county')];
  const q=root.getElementById('mngac-q'),inc=root.getElementById('mngac-inclusion');
  function metricMeta(key){{
    if(key==='__overall__')return {{label:'All {labels["fields"]} fields — share filled',inclusion:'Descriptive'}};
    if(key==='__mandatory__')return {{label:'Mandatory fields — share filled',inclusion:'Mandatory'}};
    if(key==='__fields_with_values__')return {{label:'Fields with any values — share of {labels["fields"]} standard fields',inclusion:'Descriptive'}};
    return data.fields[key]||{{label:key,inclusion:''}};
  }}
  function valueFor(name,key){{
    const c=data.counties[name]; if(!c||c.available===false)return null;
    if(key==='__overall__')return c.field_population_percent;
    if(key==='__mandatory__')return c.mandatory_population_percent;
    if(key==='__fields_with_values__')return typeof c.fields_with_values==='number'&&c.field_count?Math.round((c.fields_with_values/c.field_count)*10000)/100:null;
    const f=(c.fields||{{}})[key]; return f&&typeof f.percent==='number'?f.percent:null;
  }}
  {percentage_color_js()}
  const color=percentageColor;
  function updateMap(){{
    const key=metric.value,meta=metricMeta(key);
    paths.forEach(p=>{{
      const v=valueFor(p.dataset.county,key); p.style.fill=color(v);
      p.setAttribute('aria-label',p.dataset.county+' County, '+meta.label+', '+(typeof v==='number'?v.toFixed(2)+'%':'no data'));
    }});
  }}
  metric.addEventListener('change',updateMap);
  root.querySelectorAll('.mngac-field-select').forEach(b=>b.addEventListener('click',()=>{{metric.value=b.dataset.field;updateMap();root.getElementById('mngac-map').scrollIntoView({{behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'center'}})}}));
  function filterFields(){{
    const text=(q.value||'').toLowerCase(),cat=inc.value;
    root.querySelectorAll('#mngac-fields tbody tr').forEach(row=>{{row.hidden=!((!text||row.dataset.name.includes(text))&&(!cat||row.dataset.inclusion===cat))}});
  }}
  q.addEventListener('input',filterFields); inc.addEventListener('change',filterFields);
  updateMap();
}})();
</script>
{publication}
"""
    body += _comparison_details(config, state)
    return _dashboard._layout(page_title("Data completeness — Parcels"), body, refresh_seconds=30 if config.get("_public_mode") else 0, static=bool(config.get("_public_mode")), csrf_token=str(config.get("_csrf_token") or ""))

def _render_county_mngac(state: dict, county: dict) -> str:
    data, stats = _dashboard._mngac_county_record(state, str(county.get("name") or ""))
    if not data:
        return (
            '<div class="card"><h2>Data completeness</h2>'
            '<p class="muted">A stored statewide MN GAC completeness observation is not available yet.</p>'
            '<p><a href="/mngac">Explore statewide data completeness →</a></p></div>'
        )
    standard = data.get("standard") or _dashboard._load_mngac_schema().get("standard") or {}
    if not stats:
        return (
            '<div class="card"><h2>Data completeness</h2>'
            '<p>This county is not represented in the current MnGeo Plan Parcels Open layer. '
            'Statewide population statistics are unavailable; this does not establish county-direct noncompliance.</p>'
            f'<p class="subtext">The statewide open layer currently represents {_dashboard._esc(_n(data.get("covered_counties")))} of {len(_dashboard._load_counties())} Minnesota counties.</p>'
            '<p><a href="/mngac">Explore statewide data completeness →</a></p></div>'
        )
    # Missing statistics render as "—", never as zero.
    record_count = _n(stats.get("record_count"))
    field_count = _n(stats.get("field_count"))
    fields_with_values = _n(stats.get("fields_with_values"))
    population_pct = stats.get("field_population_percent")
    mandatory_pct = stats.get("mandatory_population_percent")
    mandatory_full = _n(stats.get("mandatory_fields_full"))
    mandatory_count = _n(stats.get("mandatory_field_count"))
    rows = _dashboard._mngac_field_rows(stats)
    return f"""
<div class="section-head"><div><h2>Data completeness</h2><p>How often standard parcel fields contain values in this county’s statewide MnGeo data.</p></div><a href="/mngac">Statewide map →</a></div>
<div class="grid primary-grid">
  <div class="card"><div class="muted">MnGeo parcel records</div><div class="metric">{_dashboard._esc(record_count)}</div><span class="subtext">Records included in these county completeness results.</span></div>
  <div class="card"><div class="muted">Fields with values</div><div class="metric">{_dashboard._esc(fields_with_values)}/{_dashboard._esc(field_count)}</div><span class="subtext">Standard fields containing at least one value in this county.</span></div>
  <div class="card"><div class="muted">Completeness across all standard fields</div><div class="metric">{_dashboard._esc(f"{population_pct:.2f}%" if isinstance(population_pct,(int,float)) else "—")}</div><span class="subtext">Populated cells across all standard fields. This is descriptive, not a compliance score.</span></div>
  <div class="card"><div class="muted">Required fields filled</div><div class="metric">{_dashboard._esc(f"{mandatory_pct:.2f}%" if isinstance(mandatory_pct,(int,float)) else "—")}</div><span class="subtext">{_dashboard._esc(mandatory_full)}/{_dashboard._esc(mandatory_count)} Mandatory fields are populated for 100% of records.</span></div>
</div>
<p class="mngac-note">{COMPLETENESS_NOTE}</p><details class="profile-evidence"><summary>How this is measured</summary><div class="mngac-note">The GAC standard uses four inclusion categories: Mandatory, Conditional, If Available, and Optional. A blank Conditional, If Available, or Optional field can be valid, so these percentages should not be interpreted as a pass/fail compliance grade. Standard: {_dashboard._esc(standard.get("short_name") or "MN GAC Parcel Data Standard")} v{_dashboard._esc(standard.get("version") or "—")}.</div></details>
<details class="card profile-evidence"><summary>Field-by-field results and technical details</summary>
  <div class="filters"><input id="cmq" placeholder="Filter MNGAC fields…" aria-label="Filter county MNGAC fields"><select id="cmi" aria-label="Filter county inclusion category"><option value="">All field requirements</option><option value="Mandatory">Required</option><option value="Conditional">Required in some cases</option><option value="If Available">When available</option><option value="Optional">Optional</option></select></div>
  <div class="mngac-table-wrap"><table id="county-mngac-fields"><thead><tr><th>Field</th><th>Standard requirement</th><th>Records with value</th><th>Records included</th><th>Share filled</th></tr></thead><tbody>{rows}</tbody></table></div>
</details>
{SCRIPT_TAG}(function(){{const q=document.getElementById('cmq'),i=document.getElementById('cmi');function f(){{const t=(q.value||'').toLowerCase(),c=i.value;document.querySelectorAll('#county-mngac-fields tbody tr').forEach(r=>{{r.hidden=!((!t||r.dataset.name.includes(t))&&(!c||r.dataset.inclusion===c))}})}}q.addEventListener('input',f);i.addEventListener('change',f)}})();</script>
"""

def _render_county_gac_summaries(state: dict, county: dict) -> str:
    name = str(county.get("name") or "")
    cards = []
    for standard_key in ("address", "road"):
        schema = load_gac_standard(standard_key)
        defaults = gac_defaults(standard_key)
        data = _dashboard._gac_data(state, standard_key)
        label = schema.get("standard", {}).get("short_name") or standard_key.title()
        if not data:
            cards.append(
                f'<div class="card"><h3>{_dashboard._esc(label)}</h3>'
                '<p class="muted">A stored statewide completeness observation is not available yet.</p>'
                f'<p><a href="/mngac?standard={_dashboard._esc(standard_key)}">Open statewide standard →</a></p></div>'
            )
            continue
        stats = (data.get("counties") or {}).get(name)
        meta = (data.get("county_metadata") or {}).get(name) or {}
        if isinstance(stats, dict):
            record_count = stats.get("record_count")
            mandatory = stats.get("mandatory_population_percent")
            availability = (
                f'{record_count:,} {defaults["record_label"]}' if isinstance(record_count, int)
                else f'Public {defaults["record_label"]} represented'
            )
            fill = f'{mandatory:.2f}%' if isinstance(mandatory, (int, float)) else "—"
        elif meta.get("ng911_upload") is True and meta.get("gac_open") is False:
            availability = "NG911 participant · not opted into public GAC data"
            fill = "No public data"
        elif meta.get("gac_open") is True:
            availability = "GAC public opt-in recorded · no records observed"
            fill = "No data"
        else:
            availability = "Not represented in the public statewide layer"
            fill = "No data"
        submitted = profile_time(meta.get("submitted_at")) if meta.get("submitted_at") else "Not available"
        road_context = ""
        if standard_key == "road":
            flag = lambda v: "Yes" if v is True else "No" if v is False else "Unknown"
            if isinstance(stats, dict):
                availability = f"{_n(stats.get('record_count'))} associated road segments"
            road_context = (f'<br><strong>NG911 contribution:</strong> {flag(meta.get("ng911_upload"))}'
                            f'<br><strong>Public-data opt-in:</strong> {flag(meta.get("gac_open"))}'
                            f'<br><strong>Attribution:</strong> {_dashboard._esc(road_attribution_basis({**data, "standard_key": "road"}))}'
                            '<br>Countywide coverage is not established by these associations.')
        cards.append(
            f'<div class="card"><h3>{_dashboard._esc(label)}</h3>'
            f'<p><strong>Public representation:</strong> {_dashboard._esc(availability)}'
            f'<br><strong>Required fields filled:</strong> {_dashboard._esc(fill)}'
            f'<br><strong>Latest reported submission:</strong> {_dashboard._esc(submitted)}{road_context}</p>'
            f'<p><a href="/mngac?standard={_dashboard._esc(standard_key)}">Open statewide standard →</a></p></div>'
        )
    return (
        '<div class="section-head"><div><h2>Address and road GAC status</h2>'
        '<p>NG911 participation, public-data opt-in and field population are reported separately.</p>'
        '</div></div><div class="grid">' + "".join(cards) + '</div>'
    )

_UNPROJECTED = object()


def _gac_county_payload(state: dict, standard_key: str, county_name: str, *, data=_UNPROJECTED) -> dict | None:
    """County slice of one standard; pass ``data`` to reuse an already projected view."""
    if data is _UNPROJECTED:
        data = _dashboard._gac_data(state, standard_key)
    if not isinstance(data, dict):
        return None
    metadata = (data.get("county_metadata") or {}).get(county_name)
    county = (data.get("counties") or {}).get(county_name)
    county = county if isinstance(county, dict) else None
    return {
        "standard_key": standard_key,
        **({"road_attribution_basis": road_attribution_basis({**data, "standard_key": "road"}),
            "road_countywide_coverage": "not-established"} if standard_key == "road" else {}),
        "standard": data.get("standard") or {},
        "method": data.get("method"),
        "population_scope": data.get("population_scope"),
        "text_population_mode": data.get("text_population_mode"),
        "covered_counties": data.get("covered_counties"),
        "record_count": (county or {}).get("record_count"),
        "field_count": data.get("field_count"),
        "mandatory_field_count": data.get("mandatory_field_count"),
        "field_population_percent": (county or {}).get("field_population_percent"),
        "mandatory_population_percent": (county or {}).get("mandatory_population_percent"),
        "fields": data.get("fields") or {},
        "county": county,
        **({"parcel_field_population": standard_parcel_metrics(county, data.get("fields"))} if standard_key == "parcel" else {}),
        "metadata": metadata if isinstance(metadata, dict) else {},
    }


def __getattr__(name: str):
    """Resolve names that v0.2.3 exposed here (see clearparcel.datawatch._compat)."""
    from clearparcel.datawatch import _compat
    return _compat.resolve(__name__, name)


def _comparison_details(config: dict, state: dict) -> str:
    from .dashboard_summary import render_diagnostics, summary_for
    return ('<details class="card profile-evidence"><summary>Compare data types and missing fields</summary>'
            + render_diagnostics(summary_for(config, state)) + '</details>')
