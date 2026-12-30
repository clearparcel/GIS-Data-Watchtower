"""Private, permission-gated county source enrollments for regular checks."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from .county_profiles import county_identities
from .parcel_access import load_parcel_access
from .public_values import safe_public_url
from .storage import StorageBackend, StorageConflictError

_OBJECT = "county-directory/v1/monitoring/sources.json"
_SCHEMA_VERSION = 1
_ATTEMPTS = 5
_PROFILES = frozenset({"cloud", "local"})
_DATASETS = {
    "parcel_polygons": ("Parcels", "parcel boundaries"),
    "road_centerlines": ("Roads", "road centerlines"),
    "address_points": ("Address Points", "address locations"),
}
_FILE_SUFFIXES = frozenset({".zip", ".gpkg", ".geojson", ".json", ".csv"})


def _date(value: object) -> bool:
    try:
        return isinstance(value, str) and dt.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _read(storage: StorageBackend, path: Path) -> tuple[dict, str | int]:
    exists, version = storage.download_versioned(_OBJECT, path)
    if not exists:
        # A single saved draft cannot recover the other counties or removals.
        raise FileNotFoundError("county monitoring registry is not initialized")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("invalid county monitoring registry") from None
    if (not isinstance(value, dict) or type(value.get("schema_version")) is not int
            or value["schema_version"] != _SCHEMA_VERSION or not isinstance(value.get("counties"), dict)
            or version is None):
        raise ValueError("invalid county monitoring registry")
    return value, version


def _write(storage: StorageBackend, path: Path, version: str | int, value: dict) -> None:
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    storage.upload_if_version(_OBJECT, path, version)


def _monitoring_options(value: object, *, adapter: str) -> dict:
    if not isinstance(value, dict) or value.get("enabled") is not True:
        raise ValueError("regular checks need an explicit editor enrollment")
    profile = value.get("execution_profile")
    if not isinstance(profile, str) or profile not in _PROFILES:
        raise ValueError("choose a monitoring worker")
    raw_terms_url = value.get("terms_url")
    terms_url = safe_public_url(raw_terms_url)
    if raw_terms_url and not terms_url:
        raise ValueError("use a public provider-terms link without credentials")
    if not _date(value.get("terms_reviewed_on")):
        raise ValueError("record the date policy information was reviewed")
    if value.get("terms_confirmed") is not True:
        raise ValueError("confirm policy review found no restriction for this limited check")
    permission = value.get("county_permission") or {}
    if not isinstance(permission, dict):
        raise ValueError("invalid county response record")
    if permission.get("stop_requested") is True:
        raise ValueError("the county asked Watchtower not to check this source")
    reply = permission.get("reply", "none")
    if not isinstance(reply, str) or reply not in {"none", "permitted"}:
        raise ValueError("record a valid county response")
    permission_required = adapter != "arcgis_layer"
    if permission_required and reply != "permitted":
        raise ValueError("record the county's affirmative permission for file update checks")
    if reply == "permitted" and permission.get("scope") != "details-and-count":
        raise ValueError("record the bounded county permission scope")
    received_on = permission.get("received_on") or None
    if received_on is not None and not _date(received_on):
        raise ValueError("record a valid county response date")
    reference = permission.get("reference", "")
    if not isinstance(reference, str) or len(reference) > 240 or any(ord(ch) < 32 or ord(ch) == 127 for ch in reference):
        raise ValueError("add a valid private reference to the county response")
    if reply == "permitted" and not reference.strip():
        raise ValueError("add a private reference to the county's permission")
    raw_evidence_url = permission.get("evidence_url")
    evidence_url = safe_public_url(raw_evidence_url)
    if raw_evidence_url and not evidence_url:
        raise ValueError("use a public permission link without credentials")
    return {
        "status": "approved",
        "scope": "details-and-count",
        "execution_profile": profile,
        "terms_url": terms_url,
        "terms_reviewed_on": value["terms_reviewed_on"],
        "county_permission": {
            "reply": reply,
            "scope": "details-and-count" if reply == "permitted" else "none",
            "received_on": received_on,
            "reference": reference.strip(),
            "evidence_url": evidence_url,
        },
    }


_MAX_REST_PATH = 2048


def _is_rest_layer_path(path: str) -> bool:
    """``.../rest/services/<one or more segments>/(FeatureServer|MapServer)/<layer>``.

    Segment checks replace an ambiguous ``.+`` regular expression whose
    backtracking CodeQL flagged (review 16). Linear in the path length.
    """
    if len(path) > _MAX_REST_PATH:
        return False
    parts = path.split("/")
    if len(parts) < 6 or not parts[-1].isascii() or not parts[-1].isdigit():
        return False
    if parts[-2].lower() not in ("featureserver", "mapserver"):
        return False
    lowered = [part.lower() for part in parts[:-2]]
    for index in range(len(lowered) - 1):
        if lowered[index] == "rest" and lowered[index + 1] == "services":
            # At least one service-name segment before the server type.
            return len(lowered) - (index + 2) >= 1 and any(lowered[index + 2:])
    return False


def _source_kind(method: dict) -> tuple[str, str]:
    kind = method.get("kind")
    url = safe_public_url(method.get("url"))
    if not url:
        raise ValueError("regular checks require a public http or https data link")
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    if kind == "direct_rest":
        if not _is_rest_layer_path(path):
            raise ValueError("use a direct ArcGIS REST layer link ending in a layer number")
        if any(key.lower() != "f" or value.lower() not in {"json", "pjson"}
               for key, value in parse_qsl(parsed.query, keep_blank_values=True)):
            raise ValueError("use an unfiltered direct ArcGIS REST layer link")
        # Browser links commonly carry ?f=pjson. Count requests append /query
        # to the layer endpoint, so presentation parameters cannot travel with it.
        return "arcgis_layer", urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
    if kind == "direct_download":
        if Path(path).suffix.lower() not in _FILE_SUFFIXES:
            raise ValueError("use a direct download link to a supported data file")
        return "http_file", url
    raise ValueError("regular checks support direct GIS service and data file links")


class MonitoringMethodError(ValueError):
    """An enrollment rule failed for one specific access method.

    ``dataset`` and ``index`` name the method in the draft so the editor can
    point at the field that actually caused the rejection.
    """

    def __init__(self, message: str, dataset: str, index: int):
        super().__init__(message)
        self.dataset, self.index = dataset, index


def build_county_monitoring_sources(county: dict, draft: object, *, execution_profiles=("cloud", "local")) -> list[dict]:
    """Build bounded source records from a private draft; never from public URL input alone."""
    if not isinstance(draft, dict) or draft.get("fips") != county.get("fips"):
        raise ValueError("monitoring record does not match the selected county")
    access = draft.get("access", {})
    if not isinstance(access, dict):
        raise ValueError("county data access is invalid")
    enabled = []
    for dataset in _DATASETS:
        record = access.get(dataset)
        if not isinstance(record, dict):
            continue
        methods = record.get("methods", [])
        if not isinstance(methods, list):
            raise ValueError("county data access methods are invalid")
        enabled.extend((dataset, record, method, index) for index, method in enumerate(methods)
                       if isinstance(method, dict) and isinstance(method.get("monitoring"), dict)
                       and method["monitoring"].get("enabled") is True)
    if not enabled:
        return []
    research = load_parcel_access().get(county.get("name"), {})
    county_decision = (research.get("monitoring") or {}).get("decision")
    parcels = [(dataset, index) for dataset, _record, _method, index in enabled if dataset == "parcel_polygons"]
    if parcels and county_decision in {"hold-for-terms", "not-appropriate"}:
        raise MonitoringMethodError("this county's current monitoring decision does not allow new direct checks", *parcels[0])
    monitoring = research.get("monitoring") or {}
    if monitoring.get("stop_requested") is True or monitoring.get("reply") in {"declined", "stop"}:
        raise ValueError("the county asked Watchtower not to check its direct sources")

    sources, seen_urls = [], set()
    for dataset, record, method, index in enabled:
        try:
            sources.append(_enrolled_source(county, dataset, record, method, monitoring, seen_urls, execution_profiles))
        except MonitoringMethodError:
            raise
        except ValueError as exc:
            raise MonitoringMethodError(str(exc), dataset, index) from exc
    return sources


def _enrolled_source(county: dict, dataset: str, record: dict, method: dict, monitoring: dict,
                     seen_urls: set, execution_profiles) -> dict:
    category, label = _DATASETS[dataset]
    options = method["monitoring"]
    if record.get("classification") != "open":
        raise ValueError("only open data sources can be included in regular checks")
    restrictions = record.get("restrictions") or {}
    if not isinstance(restrictions, dict) or restrictions.get("status") != "reviewed_none":
        raise ValueError("review this dataset's use restrictions before enabling checks")
    adapter, url = _source_kind(method)
    if (dataset == "parcel_polygons" and adapter != "arcgis_layer"
            and monitoring.get("scope") == "none"):
        raise ValueError("this county's current monitoring decision does not allow new direct checks")
    identity = (dataset, url)
    if identity in seen_urls:
        raise ValueError("the same direct source is listed more than once")
    seen_urls.add(identity)
    approval = _monitoring_options(options, adapter=adapter)
    if approval["execution_profile"] not in execution_profiles:
        raise ValueError("choose an available monitoring worker")
    digest = hashlib.sha256(f"{county['slug']}\0{dataset}\0{url}".encode("utf-8")).hexdigest()[:16]
    source = {
        "id": f"county-{county['slug']}-{digest}",
        "name": f"{county['name']} County {label}",
        "provider": f"{county['name']} County",
        "category": category,
        "kind": adapter,
        "url": url,
        "county_slug": county["slug"],
        "execution_profiles": [approval["execution_profile"]],
        "monitoring_approval": approval,
    }
    if adapter == "arcgis_layer":
        source["count"] = True
    return source


def _validate_source(source: object, slug: str) -> dict:
    if not isinstance(source, dict):
        raise ValueError("invalid county monitoring source")
    required = {"id", "name", "provider", "category", "kind", "url", "county_slug", "execution_profiles", "monitoring_approval"}
    if not required <= set(source) <= required | {"count"}:
        raise ValueError("invalid county monitoring source")
    if (source.get("county_slug") != slug or not isinstance(source.get("kind"), str)
            or source["kind"] not in {"arcgis_layer", "http_file"}
            or not isinstance(source.get("category"), str)
            or source["category"] not in {entry[0] for entry in _DATASETS.values()}):
        raise ValueError("invalid county monitoring source")
    if not safe_public_url(source.get("url")) or source.get("execution_profiles") not in (["cloud"], ["local"]):
        raise ValueError("invalid county monitoring source")
    approval = source.get("monitoring_approval")
    if (not isinstance(approval, dict)
            or set(approval) != {"status", "scope", "execution_profile", "terms_url", "terms_reviewed_on", "county_permission"}
            or approval.get("status") != "approved" or approval.get("scope") != "details-and-count"
            or not isinstance(approval.get("execution_profile"), str) or approval["execution_profile"] not in _PROFILES
            or source["execution_profiles"] != [approval["execution_profile"]]
            or approval.get("terms_url") is not None and not safe_public_url(approval.get("terms_url"))
            or not _date(approval.get("terms_reviewed_on"))):
        raise ValueError("invalid county monitoring approval")
    permission = approval.get("county_permission")
    reply = permission.get("reply") if isinstance(permission, dict) else None
    file_requires_permission = source["kind"] == "http_file"
    if (not isinstance(permission, dict)
            or set(permission) != {"reply", "scope", "received_on", "reference", "evidence_url"}
            or reply not in ({"permitted"} if file_requires_permission else {"none", "permitted"})
            or permission.get("scope") != ("details-and-count" if reply == "permitted" else "none")
            or permission.get("received_on") is not None and not _date(permission.get("received_on"))
            or not isinstance(permission.get("reference"), str)
            or len(permission["reference"]) > 240
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in permission["reference"])
            or reply == "permitted" and not permission["reference"].strip()
            or permission.get("evidence_url") is not None and not safe_public_url(permission["evidence_url"])):
        raise ValueError("invalid county monitoring permission record")
    direct_kind = "direct_rest" if source["kind"] == "arcgis_layer" else "direct_download"
    adapter, validated_url = _source_kind({"kind": direct_kind, "url": source["url"]})
    if adapter != source["kind"] or validated_url != source["url"]:
        raise ValueError("invalid county monitoring endpoint")
    if source["kind"] == "arcgis_layer" and source.get("count") is not True:
        raise ValueError("ArcGIS monitoring must include one record count")
    if source["kind"] == "http_file" and "count" in source:
        raise ValueError("file monitoring cannot query a record count")
    if not re.fullmatch(r"county-[a-z0-9-]+-[0-9a-f]{16}", str(source.get("id"))):
        raise ValueError("invalid county monitoring source ID")
    return source


class CountySaveRequired(StorageConflictError):
    """Prepared removals are ahead of the last committed private draft."""


def _check_pending_save(entry: dict, revision: int) -> None:
    if entry.get("pending") and entry["revision"] > revision:
        raise CountySaveRequired("county monitoring removal awaits a saved revision")


class CountyMonitoringStore:
    """Separate private source registry; provider workers need only read this object."""

    def __init__(self, storage: StorageBackend):
        self._storage = storage

    def is_current(self, county: dict, sources: list[dict], *, revision: int) -> bool:
        """Compare saved intent without completing a pending removal or enrollment."""
        with TemporaryDirectory() as scratch:
            manifest, _ = _read(self._storage, Path(scratch) / "sources.json")
        _validate_counties(manifest["counties"])
        entry = manifest["counties"].get(county["slug"], {})
        _check_pending_save(entry, revision)
        return (bool(entry) and not entry.get("pending")
                and entry["revision"] == revision and entry["sources"] == sources)

    def prepare_removals(self, county: dict, draft: object, *, revision: int) -> None:
        """Remove old/changed checks before accepting a private save; never add here."""
        if type(revision) is not int or revision < 1:
            raise ValueError("county monitoring requires a saved private revision")
        desired = build_county_monitoring_sources(county, draft)
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / "sources.json"
            for attempt in range(_ATTEMPTS):
                manifest, version = _read(self._storage, path)
                counties = manifest["counties"]
                _validate_counties(counties)
                previous = counties.get(county["slug"], {"revision": 0, "sources": []})
                prior = previous["revision"]
                if prior > revision or (prior == revision and not previous.get("pending")):
                    return
                # Two saves may prepare the same next revision. Neither knows
                # the winner yet, so each may only narrow the retained set.
                retained = [source for source in previous["sources"] if source in desired]
                # A current, committed predecessor already rejects older writes.
                # For a missing or lagging predecessor, record the new revision
                # even when empty, before a delayed enrollment can arrive.
                if retained == previous["sources"] and (
                    prior == revision or (prior == revision - 1 and not previous.get("pending"))
                ):
                    return
                counties[county["slug"]] = {"revision": revision, "sources": retained, "pending": True}
                try:
                    _write(self._storage, path, version, manifest)
                    return
                except StorageConflictError:
                    if attempt + 1 == _ATTEMPTS:
                        raise

    def replace_county(self, county: dict, draft: object, *, revision: int) -> int:
        if type(revision) is not int or revision < 1:
            raise ValueError("county monitoring requires a saved private revision")
        sources = build_county_monitoring_sources(county, draft)
        for source in sources:
            _validate_source(source, county["slug"])
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / "sources.json"
            for attempt in range(_ATTEMPTS):
                manifest, version = _read(self._storage, path)
                counties = dict(manifest["counties"])
                _validate_counties(counties)
                existing = counties.get(county["slug"], {})
                _check_pending_save(existing, revision)
                if existing.get("revision", 0) > revision:
                    return len(existing["sources"])
                if existing.get("revision") == revision and not existing.get("pending"):
                    if existing["sources"] != sources:
                        raise ValueError("county monitoring revision has different content")
                    return len(sources)
                # Retain an empty entry as a revisioned removal. A delayed
                # publisher cannot reinstate an older enrollment after a stop.
                counties[county["slug"]] = {"revision": revision, "sources": sources}
                updated = {"schema_version": _SCHEMA_VERSION, "counties": counties}
                try:
                    _write(self._storage, path, version, updated)
                    return len(sources)
                except StorageConflictError:
                    if attempt + 1 == _ATTEMPTS:
                        raise
        raise StorageConflictError("county monitoring registry changed repeatedly")

    def read_registry(self) -> tuple[list[dict], dict]:
        with TemporaryDirectory() as scratch:
            try:
                manifest, _ = _read(self._storage, Path(scratch) / "sources.json")
            except FileNotFoundError as exc:
                raise ValueError("county monitoring registry is not initialized") from exc
        counties = manifest["counties"]
        _validate_counties(counties)
        return ([{**source, "_county_monitoring_revision": record["revision"]}
                 for record in counties.values() for source in record["sources"]],
                {slug: record["revision"] for slug, record in counties.items()})

    def read_sources(self) -> list[dict]:
        return self.read_registry()[0]


def _validate_counties(counties: dict) -> None:
    identities = county_identities()
    seen = set()
    for slug, record in counties.items():
        if (slug not in identities or not isinstance(record, dict)
                or not {"revision", "sources"} <= set(record) <= {"revision", "sources", "pending"}
                or type(record["revision"]) is not int or record["revision"] < 1
                or not isinstance(record["sources"], list)
                or "pending" in record and record["pending"] is not True):
            raise ValueError("invalid county monitoring registry")
        for item in record["sources"]:
            source = _validate_source(item, slug)
            if source["id"].casefold() in seen:
                raise ValueError("duplicate county monitoring source ID")
            seen.add(source["id"].casefold())
