"""Separate candidate source-name fields and standard population measurements.

Only aggregate counts; no person names. Field names are a candidate basis,
not proof of legal ownership. At most one direct name count per source check.
"""
from .gac_projection import county_field

NAME_FIELDS = {
    "owner": ("owner_name", "owner", "ownername", "ownrname", "own_name", "ownr_name", "owner_nm", "ownernm", "ownerdisplay"),
    "taxpayer": ("tax_name", "taxpayer_name", "taxpayer", "taxpayername", "taxname", "txtnam", "taxp_name", "taxpname"),
}
STANDARD_FIELDS = ("STATE_PIN", "COUNTY_PIN", "OWNER_NAME", "TAX_NAME", "EXP_DATE")


def direct_name_role(field):
    if isinstance(field, str):
        return next((role for role, names in NAME_FIELDS.items() if field.casefold() in names), None)
    return None


def direct_name_candidate(fields):
    """Prefer an explicit owner candidate, otherwise a taxpayer candidate.

    Do not add a query or mistake an owner ID/address for an owner name.
    """
    by_lower = {f.casefold(): f for f in fields if isinstance(f, str)}
    for role, candidates in NAME_FIELDS.items():
        for candidate in candidates:
            if candidate in by_lower:
                return role, by_lower[candidate]
    return None, None


def normalized_direct_profiles(profiles):
    """Interpret legacy tax_name-as-owner without mutating saved observations."""
    if not isinstance(profiles, dict):
        return {}
    result = {k: v for k, v in profiles.items() if k not in NAME_FIELDS}
    for key in NAME_FIELDS:
        value = profiles.get(key)
        if not isinstance(value, dict):
            continue
        role = direct_name_role(value.get('field'))
        if role:
            # An explicit correctly labeled measurement wins over legacy fallback.
            if role not in result or key == role:
                result[role] = dict(value)
        elif value.get('status') == 'unsupported':
            result.setdefault(key, {'status': 'unsupported'})
    return result


def standard_parcel_metrics(county, summaries=None):
    """Measured standardized counts with no inferred zero or statewide fallback."""
    county = county if isinstance(county, dict) else {}
    fields = county.get('fields') or {}
    summaries = summaries or {}
    result = {}
    for field in STANDARD_FIELDS:
        v = county_field(fields.get(field), summaries.get(field), observed=bool(county))
        n, d = v.get('populated'), v.get('record_count')
        valid = (v.get('population_scanned') is True and type(n) is int and type(d) is int
                 and 0 <= n <= d and d == county.get('record_count'))
        result[field] = {'population_scanned': True if valid else False if v.get('population_scanned') is False else None,
                         'populated': n if valid else None, 'record_count': d if valid else None,
                         'percent': round(100*n/d, 2) if valid and d else None}
    return result
