"""County-first MN GAC navigation over saved observations only."""
from __future__ import annotations
from clearparcel.datawatch.csp import SCRIPT_TAG

import html
import re
from urllib.parse import urlencode

from . import dashboard as dashboard
from .county_profile_panel import percentage_color, percentage_legend, profile_time, render_direct_schema_findings
from .direct_gac_schema import direct_schema_assessment
from .gac_standards import gac_defaults, load_gac_standard, standard_field_counts, standard_keys, observation_grouping_note, road_attribution_basis
from .product import page_title
from .parcel_name_metrics import standard_parcel_metrics
from .dashboard_copy import COMPLETENESS_NOTE, requirement_label, technical_field_details

LABELS = {'parcel': 'Parcels', 'address': 'Address Points', 'road': 'Road Centerlines'}


def resolve_county(value: str) -> dict | None:
    name = str(value or '').strip().casefold()
    if not name:
        return None
    for county in dashboard._load_counties():
        if name in {county['slug'].casefold(), county['name'].casefold(), (county['name'] + ' County').casefold()}:
            return county
    raise ValueError('Choose a Minnesota county from the list.')


def gac_url(standard: str, view: str = 'county', county: str = '') -> str:
    values = {'standard': standard, 'view': view}
    if county:
        values['county'] = county
    return '/mngac?' + urlencode(values)


def navigation(standard: str, view: str, county: dict | None) -> str:
    esc = dashboard._esc
    slug = (county or {}).get('slug', '')
    links = ''.join(
        f'<a href="{esc(gac_url(key, view, slug))}"'
        + (' class="primary" aria-current="page"' if key == standard else '')
        + f'>{LABELS[key]}</a>' for key in standard_keys()
    )
    scopes = ''.join(
        f'<a href="{esc(gac_url(standard, key, slug))}"'
        + (' class="primary" aria-current="page"' if key == view else '')
        + f'>{label}</a>' for key, label in (('county', 'County results'), ('statewide', 'Statewide overview'))
    )
    options = ''.join(f'<option value="{esc(c["name"])}"></option>'
                      for c in dashboard._load_counties())
    return f'''<style>
.gac-navigation{{margin-bottom:20px}}.gac-navigation nav{{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 16px}}
.gac-navigation nav a,.gac-county-form button{{padding:10px 14px;border:1px solid var(--gac-btn-border,#33465e);border-radius:8px;background:var(--gac-btn-bg,#101925);color:var(--gac-btn-text,#dce9fa);font:inherit;text-decoration:none;cursor:pointer}}
.gac-navigation nav a[aria-current="page"],.gac-county-form button{{background:var(--gac-btn-active-bg,#1c4065);border-color:var(--gac-btn-active-border,#69a6ff);color:var(--gac-btn-active-text,#fff)}}
.gac-navigation a:focus-visible,.gac-county-form input:focus-visible,.gac-county-form button:focus-visible{{outline:2px solid var(--gac-focus,#91bcff);outline-offset:3px}}
.gac-county-form{{display:flex;align-items:end;flex-wrap:wrap;gap:12px}}.gac-county-form label{{display:grid;gap:6px;flex:1;min-width:180px;max-width:420px}}
.gac-county-form input{{width:100%;box-sizing:border-box;min-height:42px;padding:10px 12px;border:1px solid var(--gac-btn-border,#33465e);border-radius:8px;background:var(--gac-input-bg,#0c121d);color:var(--gac-input-text,#edf5ff);font:inherit}}.gac-county-form button{{min-height:42px}}
.gac-county-heading{{margin:20px 0 12px}}.gac-county-heading h2{{margin-bottom:6px}}
.gac-map-link:hover .mngac-county{{stroke:#fff;stroke-width:3;filter:drop-shadow(0 0 1.5px #0b111b)}}
.gac-field-table tr[hidden]{{display:none!important}}
.gac-county-map{{max-width:620px;margin:16px auto}}.gac-field-table td,.gac-field-table th{{white-space:normal}}
@media(max-width:760px){{.gac-county-form label{{max-width:none}}.gac-county-form button{{width:100%}}}}
</style>
<section class="card gac-navigation" aria-label="MN GAC results navigation">
<div class="muted">Data type</div><nav aria-label="Data standard">{links}</nav>
<nav aria-label="Results scope">{scopes}</nav>
<form action="/mngac" method="get" class="gac-county-form">
<input type="hidden" name="standard" value="{esc(standard)}"><input type="hidden" name="view" value="county">
<label for="gac-county-search">Choose county<input id="gac-county-search" name="county" type="search" list="gac-county-options" required autocomplete="off" placeholder="Type or choose a county" value="{esc((county or {}).get('name', ''))}"></label>
<datalist id="gac-county-options">{options}</datalist><button type="submit" class="primary">View county results</button>
</form></section>'''


def county_map(standard: str, data: dict | None = None, selected: str = '') -> str:
    """Native SVG links give map and search the same keyboard-friendly destination."""
    counties = (data or {}).get('counties') or {}

    def link(match):
        path = match.group(0)
        slug = html.unescape(re.search(r'data-slug="([^"]*)"', path).group(1))
        name = html.unescape(re.search(r'data-county="([^"]*)"', path).group(1))
        field = 'field_population_percent' if standard == 'parcel' else 'mandatory_population_percent'
        value = (counties.get(name) or {}).get(field)
        color = percentage_color(value)
        path = path.replace('tabindex="0" role="button" ', '')
        path = path.replace('class="mngac-county"', f'class="mngac-county" style="fill:{color}"')
        current = ' aria-current="page"' if slug == selected else ''
        return (f'<a class="gac-map-link" href="{dashboard._esc(gac_url(standard, county=slug))}"'
                f' aria-label="{dashboard._esc(name)} County MN GAC results"{current}>{path}</a>')

    return re.sub(r'<path\b[^>]*>.*?</path>', link, dashboard._mngac_map_svg(), flags=re.S)


def _percent(value, missing='No data') -> str:
    return f'{value:.2f}%' if type(value) in (int, float) else missing


def _count(value) -> str:
    return f'{value:,}' if type(value) is int and value >= 0 else '—'


def render_county_results(config: dict, standard_key: str, county: dict | None) -> str:
    esc = dashboard._esc
    state = dashboard._dashboard_state(config)
    data = dashboard._gac_data(state, standard_key)
    _, source = dashboard._gac_source(state, standard_key)
    source = source or {}
    data = data or {}
    schema = load_gac_standard(standard_key)
    defaults = gac_defaults(standard_key)
    name = (county or {}).get('name', '')
    slug = (county or {}).get('slug', '')
    stats = (data.get('counties') or {}).get(name)
    observed = data.get('observed_at') or source.get('last_success_at') or (source.get('checked_at') if source.get('status') == 'ok' else None)
    body = navigation(standard_key, 'county', county)
    standard = schema.get('standard') or {}
    if source.get('gac_check_status') in {'error', 'unsupported'}:
        body += '<p class="mngac-note warn" role="status">Latest configured GAC check failed. Results may be from an earlier successful observation.</p>'
    if standard_key == "road" and data:
        body += '<p class="mngac-note">' + esc(observation_grouping_note("road", data)) + ' County scores measure the observed associations, not countywide network coverage.</p>'
    if not county:
        body += '<div class="gac-county-heading"><h2>Explore county results</h2><p>Choose a county above or on the map to see its record counts, data completeness and individual field results.</p></div>'
    else:
        body += f'<div class="gac-county-heading"><h2>{esc(name)} County — {LABELS[standard_key]}</h2><p>County results from {esc(defaults["dataset_label"])}. Observation: {esc(profile_time(observed))}.</p></div>'
        body += f'<details class="profile-evidence"><summary>How this is measured</summary><p>{esc(standard.get("short_name") or standard.get("name"))} v{esc(standard.get("version") or "—")}. {esc(observation_grouping_note(standard_key, data))}</p></details>'
        if standard_key == 'road':
            meta = (data.get('county_metadata') or {}).get(name) or {}
            flag = lambda v: 'Yes' if v is True else 'No' if v is False else 'Unknown'
            body += (f'<p><strong>NG911 contribution:</strong> {flag(meta.get("ng911_upload"))}; '
                     f'<strong>Public-data opt-in:</strong> {flag(meta.get("gac_open"))}. '
                     'Associated records may be present without public-data opt-in. Countywide coverage is not established.</p>')
        if not isinstance(stats, dict):
            reason = ('This county is not represented in the current saved observation.' if data else
                      'A saved observation for this MN GAC standard is not available yet.')
            heading = (('Not in MnGeo Open Parcels' if standard_key == 'parcel'
                        else f'Not in statewide open {LABELS[standard_key]}')
                       if data else 'Statewide results unavailable')
            qualification = 'Absence is not reported as 0%.'
            if standard_key == 'parcel':
                qualification += ' It does not establish direct-feed noncompliance.'
            body += f'<div class="card"><h3>{heading}</h3><p>{reason} {qualification}</p></div>'
        else:
            all_rate = _percent(stats.get('field_population_percent'), 'Not scanned' if data.get('population_scope') == 'mandatory' else 'No data')
            all_card = f'<div class="card"><div class="muted">Completeness across all standard fields</div><div class="metric">{all_rate}</div></div>'
            mandatory_card = f'<div class="card"><div class="muted">Required fields filled</div><div class="metric">{_percent(stats.get("mandatory_population_percent"))}</div></div>'
            ordered_cards = (all_card + mandatory_card) if standard_key == 'parcel' else (mandatory_card + all_card)
            count_label = 'Associated road segments' if standard_key == 'road' else 'County ' + defaults['record_label']
            body += f'''<div class="grid primary-grid" role="group" aria-label="Selected county summary">
<div class="card"><div class="muted">{esc(count_label)}</div><div class="metric">{_count(stats.get('record_count'))}</div></div>
{ordered_cards}
<div class="card"><div class="muted">Standard fields</div><div class="metric">{len(schema['fields'])}</div></div></div>
<p class="mngac-note">{COMPLETENESS_NOTE}</p>'''
            if standard_key == 'road' and road_attribution_basis({**data, 'standard_key': 'road'}) == 'either-side':
                body += (f'<p>Left association: {_count(stats.get("left_association_count"))}; '
                         f'right association: {_count(stats.get("right_association_count"))}; '
                         f'both sides: {_count(stats.get("both_association_count"))}. '
                         'Either-side count counts each segment only once in this county.</p>')
            if standard_key == 'parcel':
                focus = standard_parcel_metrics(stats, data.get('fields'))
                focus_rows = ''.join(f'<tr><th scope="row">{esc(field)}</th><td>{_count(metric["populated"])}</td><td>{_count(metric["record_count"])}</td><td>{_percent(metric["percent"])}</td></tr>' for field, metric in focus.items())
                body += ('<section class="card"><h3>Identifier, owner and taxpayer field population</h3>'
                         '<p>Standardized MnGeo fields are measured separately. No data is not zero. Population does not certify uniqueness, identity, or legal ownership.</p>'
                         '<div class="table-scroll"><table><thead><tr><th>Standard field</th><th>Populated</th><th>Records</th><th>Share filled</th></tr></thead><tbody>'
                         + focus_rows + '</tbody></table></div></section>')
                labels = standard_field_counts(schema=schema)
                body += (f'<details class="profile-evidence"><summary>About the map percentages</summary><p class="subtext">The {labels["mandatory_words"]} mandatory fields can yield identical percentages across '
                         'counties even when all-field population differs. The parcel map compares all '
                         f'{labels["fields"]} standard fields; conditional and optional fields may legitimately be blank.</p></details>')
            if data.get('text_population_mode') == 'non_null':
                body += '<p class="subtext">Text population is non-null based; empty strings may count as populated in this observation.</p>'
            rows = []
            for spec in schema['fields']:
                field = spec['field']
                values = (stats.get('fields') or {}).get(field) or {}
                not_scanned = values.get('population_scanned') is False
                scanned = values.get('population_scanned') is True
                scan = 'Scanned' if scanned else 'Not scanned' if not_scanned else 'No data'
                present = values.get('present_in_source_schema')
                shape = 'Present' if present is True else 'Missing' if present is False else 'Unknown'
                populated = _count(values.get('populated')) if scanned else '—'
                records = _count(values.get('record_count')) if scanned else '—'
                percent = _percent(values.get('percent')) if scanned else scan
                rows.append(f'<tr data-name="{esc((spec["label"] + " " + field).lower())}" data-inclusion="{esc(spec["inclusion"])}">'
                            f'<td><strong>{esc(spec["label"])}</strong>{technical_field_details(field, spec["section_name"], shape, scan)}</td>'
                            f'<td>{esc(requirement_label(spec["inclusion"]))}</td>'
                            f'<td>{populated}</td><td>{records}</td><td>{percent}</td></tr>')
            body += f'''<section class="card"><h2>County field results</h2>
<div class="filters"><input id="gac-field-search" type="search" placeholder="Find a field" aria-label="Find a county field"><select id="gac-field-inclusion" aria-label="Filter by field requirement"><option value="">All field requirements</option><option value="Mandatory">Required</option><option value="Conditional">Required in some cases</option><option value="If Available">When available</option><option value="Optional">Optional</option></select></div>
<div class="table-scroll"><table class="gac-field-table" id="gac-county-fields"><caption>{esc(name)} County — {LABELS[standard_key]} data completeness</caption><thead><tr><th>Field</th><th>Standard requirement</th><th>Records with value</th><th>Records included</th><th>Share filled</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p id="gac-no-fields" hidden role="status">No fields match these filters.</p></section>
{SCRIPT_TAG}(function(){{const q=document.getElementById('gac-field-search'),i=document.getElementById('gac-field-inclusion');function filter(){{let visible=0;document.querySelectorAll('#gac-county-fields tbody tr').forEach(r=>{{const show=r.dataset.name.includes(q.value.toLowerCase())&&(!i.value||r.dataset.inclusion===i.value);r.hidden=!show;if(show)visible++}});document.getElementById('gac-no-fields').hidden=visible>0}}q.addEventListener('input',filter);i.addEventListener('change',filter)}})();</script>'''
        if standard_key == 'parcel':
            assessments = [direct_schema_assessment(sid, item) for sid, item in sorted((state.get('sources') or {}).items())
                           if item.get('category') == 'Parcels' and item.get('county_slug') == slug]
            findings = render_direct_schema_findings(assessments)
            if findings:
                body += '<details class="card profile-evidence"><summary>County source technical details</summary>' + findings + '</details>'
        body += f'<p><a href="/county?slug={esc(slug)}">Open full {esc(name)} County profile</a> · <a href="{esc(gac_url(standard_key, county=slug))}">Link to these county results</a></p>'
    map_label = (f'Completeness across all {len(schema["fields"])} standard fields'
                 if standard_key == 'parcel' else 'Required fields filled')
    map_html = county_map(standard_key, data, slug)
    # Inside <details> nothing tabbable follows the map, so the skip target must
    # sit after the disclosure or Tab would loop back into the county links.
    map_end = '<span id="mngac-map-end" class="map-end" tabindex="-1"></span>'
    if county:
        map_html = map_html.replace(map_end, '')
    map_content = (f'<div class="gac-county-map"><h2>Interactive Minnesota county map</h2><p>{map_label}. Select a county to open its results.</p>'
                   + map_html + percentage_legend() + '</div>')
    body += f'<details><summary>Choose another county on the map</summary>{map_content}</details>{map_end}' if county else map_content
    updated_at = (state.get("public_published_at") if config.get("_public_mode")
                  else (state.get("public_published_at") or state.get("generated_at")))
    body += f'<p class="subtext">Dashboard updated: {esc(profile_time(updated_at))}</p>'
    return dashboard._layout(page_title(f'Data completeness — {name + " County — " if name else ""}{LABELS[standard_key]}'), body,
                             refresh_seconds=30 if config.get('_public_mode') else 0,
                             static=bool(config.get('_public_mode')), csrf_token=str(config.get('_csrf_token') or ''))
