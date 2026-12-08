"""Minnesota GAC standard definitions shared by monitoring and presentation."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_STANDARD_FILES = {
    "parcel": "mngac_parcel_fields.json",
    "address": "mngac_address_fields.json",
    "road": "mngac_road_fields.json",
}

_STANDARD_DEFAULTS = {
    "parcel": {
        "key": "parcel",
        "county_name_field": "CO_NAME",
        "county_code_field": "CO_CODE",
        "dataset_label": "MnGeo Plan Parcels Open",
        "record_label": "parcel records",
        "record_label_singular": "parcel record",
        "metadata_submission_field": None,
        "routine_batch_size": 12,
        "routine_population_scope": "all",
        "routine_text_population_mode": "nonblank",
        "grouping_note": "Grouped by CO_NAME and CO_CODE.",
    },
    "address": {
        "key": "address",
        "county_name_field": "CO_NAME",
        "county_code_field": None,
        "dataset_label": "MnGeo Loc Addresses Open",
        "record_label": "address points",
        "record_label_singular": "address point",
        "metadata_submission_field": "s2e_date_adp",
        "routine_batch_size": 12,
        "routine_population_scope": "mandatory",
        "routine_text_population_mode": "nonblank",
        "grouping_note": (
            "Grouped by county name (CO_NAME), normalized to the 87 canonical "
            "Minnesota counties. County-code anomalies do not split a denominator."
        ),
    },
    "road": {
        "key": "road",
        "county_name_field": "CO_NAME_L",
        "county_code_field": None,
        "dataset_label": "MnGeo Trans Road Centerlines Open",
        "record_label": "road segments",
        "record_label_singular": "road segment",
        "metadata_submission_field": "s2e_date_rcl",
        "routine_batch_size": 12,
        "routine_population_scope": "mandatory",
        "routine_text_population_mode": "nonblank",
        "grouping_note": (
            "Roads are associated with each distinct Minnesota county named on either side (CO_NAME_L or CO_NAME_R). "
            "Shared segments count once in each associated county and once in the statewide denominator (records with at least one recognized Minnesota county). "
            "Associations do not prove countywide coverage or publisher identity."
        ),
    },
}


def standard_keys() -> tuple[str, ...]:
    return tuple(_STANDARD_FILES)


def normalize_standard_key(value: object, *, default: str = "parcel") -> str:
    key = str(value or default).strip().lower()
    if key not in _STANDARD_FILES:
        raise ValueError(f"unsupported GAC standard: {key}")
    return key


def gac_payload(source: object, standard_key: str = "parcel", *,
                require: tuple[str, ...] = ("fields",)) -> dict | None:
    """One source's completeness payload for a standard, in either stored format.

    Modern observations use ``gac_completeness`` with a ``standard_key``;
    parcel observations written before the shared engine use
    ``mngac_completeness``. Every reader that selects parcel completeness must
    go through this helper so the two formats yield the same county views.
    """
    standard_key = normalize_standard_key(standard_key)
    if not isinstance(source, dict):
        return None
    candidates = []
    modern = source.get("gac_completeness")
    if isinstance(modern, dict):
        key = str(modern.get("standard_key") or (modern.get("standard") or {}).get("key") or "").lower()
        if key == standard_key:
            candidates.append(modern)
    if standard_key == "parcel" and isinstance(source.get("mngac_completeness"), dict):
        candidates.append(source["mngac_completeness"])
    return next((data for data in candidates if all(data.get(field) for field in require)), None)


def load_gac_standard(key: str = "parcel") -> dict:
    key = normalize_standard_key(key)
    path = Path(__file__).with_name(_STANDARD_FILES[key])
    document = json.loads(path.read_text(encoding="utf-8"))
    standard = document.setdefault("standard", {})
    standard.setdefault("key", key)
    return document


_NUMBER_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def standard_field_counts(key: str = "parcel", *, schema: dict | None = None) -> dict:
    """Field totals of the bundled standard, for labels; never an observation denominator."""
    fields = (load_gac_standard(key) if schema is None else schema).get("fields") or []
    mandatory = sum(1 for field in fields if field.get("inclusion") == "Mandatory")
    return {"fields": len(fields), "mandatory": mandatory,
            "mandatory_words": _NUMBER_WORDS[mandatory] if mandatory < len(_NUMBER_WORDS) else str(mandatory)}


def gac_defaults(key: str = "parcel") -> dict:
    key = normalize_standard_key(key)
    return dict(_STANDARD_DEFAULTS[key])


_COUNTY_ALIASES = {
    "saint louis": "St. Louis",
}


@lru_cache(maxsize=1)
def _county_name_lookup() -> dict[str, str]:
    document = json.loads(Path(__file__).with_name("minnesota_counties.json").read_text(encoding="utf-8"))
    lookup = {str(row["name"]).casefold(): str(row["name"]) for row in document.get("counties") or []}
    lookup.update(_COUNTY_ALIASES)
    return lookup


def minnesota_county_names() -> frozenset[str]:
    """The 87 canonical Minnesota county names."""
    return frozenset(_county_name_lookup().values())


def canonical_minnesota_county(value: object) -> str | None:
    name = " ".join(str(value or "").split()).strip()
    if not name:
        return None
    return _county_name_lookup().get(name.casefold())


def road_attribution_basis(data: dict) -> str | None:
    """Saved road observations without a version marker predate PI-20."""
    if not isinstance(data, dict):
        return None
    standard = data.get("standard")
    key = data.get("standard_key") or (standard.get("key") if isinstance(standard, dict) else None)
    if key != "road":
        return None
    marker = data.get("road_attribution_basis")
    if marker is None:
        return "left-side-only (legacy)"
    return marker if marker in ("either-side", "left-side-only (legacy)") else "unknown"


def observation_grouping_note(key: str, data: dict) -> str:
    if key == "road":
        basis = road_attribution_basis({**data, "standard_key": "road"})
        if basis == "left-side-only (legacy)":
            return ("Legacy road observation: grouped by left-side county name only (CO_NAME_L). "
                    "Right-side-only associations are excluded; countywide coverage is not established.")
        if basis != "either-side":
            return "Road observation attribution basis is unknown; countywide coverage is not established."
    return gac_defaults(key)["grouping_note"]
