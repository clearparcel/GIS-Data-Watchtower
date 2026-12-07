"""Display-only endpoint reconciliation. Never authorizes provider requests."""
from urllib.parse import urlsplit, parse_qsl


def rest_identity(url):
    """Exact public REST layer identity; only response-format query is immaterial."""
    if not isinstance(url, str):
        return None
    try:
        u = urlsplit(url)
        if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password or u.fragment:
            return None
        path = u.path.rstrip('/')
        import re
        if not re.search(r'/rest/services/.+/(FeatureServer|MapServer)/[0-9]+$', path, re.I):
            return None
        if any(k != 'f' or v.lower() not in ('json', 'pjson') for k, v in parse_qsl(u.query, keep_blank_values=True, strict_parsing=True)):
            return None
        return (u.scheme, u.hostname.lower().rstrip('.'), u.port or (443 if u.scheme == 'https' else 80), path)
    except (ValueError, TypeError):
        return None


def endpoint_match(source, urls):
    """True/False/None; retained observations cannot be joined to a changed URL."""
    candidates = {identity for url in urls if (identity := rest_identity(url)) is not None}
    if not candidates:
        return None
    if 'url' not in source:
        return None
    current = rest_identity(source.get('url'))
    if current is None:
        return False
    provenance = source.get('provenance')
    if source.get('rate_limited') or (source.get('deferred') and not isinstance(provenance, dict)):
        return False
    if isinstance(provenance, dict) and 'source_url' in provenance and rest_identity(provenance['source_url']) != current:
        return False
    return current in candidates


def inventory_match(source, item):
    urls = [x.get('href') for x in item.get('approved_public_links', []) if isinstance(x, dict)]
    match = endpoint_match(source, urls)
    if match is not None:
        return match
    if 'url' not in source and isinstance(source.get('public_inventory_matches'), list):
        return item.get('inventory_id') in source['public_inventory_matches']
    return None
