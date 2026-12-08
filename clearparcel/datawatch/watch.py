from __future__ import annotations

import contextvars
import datetime as dt
import email.utils
import functools
import hashlib
import ipaddress
import json
import math
import os
import re
import shutil
import socket  # noqa: F401 - tests patch watch.socket.getaddrinfo
import subprocess
import tempfile
import tracemalloc
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import xml.parsers.expat
from pathlib import Path
from clearparcel.datawatch.data_freshness import publisher_updated_at as _publisher_updated_at, valid_expected_days as _valid_expected_days
from clearparcel.datawatch.public_values import provider_edit_timestamp
from clearparcel.datawatch.parcel_name_metrics import direct_name_candidate
from clearparcel.datawatch.transport import RequestDeadline, PinnedURL, resolve_addresses, effective_proxy, guarded_opener
from clearparcel.datawatch.file_lock import FileLock, atomic_write
from clearparcel.datawatch import strict_json
from clearparcel.datawatch.gac_standards import canonical_minnesota_county, gac_defaults, load_gac_standard, normalize_standard_key
from clearparcel.datawatch.product import PRODUCT_NAME

class ProviderRateLimitError(RuntimeError):
    """Provider explicitly asked the client to slow down."""

    def __init__(self, retry_after: str | None = None, host: str | None = None):
        self.retry_after = retry_after
        # Host of the URL actually requested (may differ from the source URL,
        # e.g. a metadata service), so the backoff targets the right provider.
        self.host = host
        super().__init__(f"provider rate limit (HTTP 429); retry-after={retry_after or 'unspecified'}")


class PermanentProviderError(RuntimeError):
    """A provider response that should not be repeated automatically."""

    def __init__(self, status: int, message: str | None = None):
        self.status = status
        super().__init__(message or f"provider returned HTTP {status}")


class BackedOffHostError(PermanentProviderError):
    """A redirect led to a host under HTTP 429 backoff; stop this source without retries or fallback."""

    def __init__(self, host: str):
        self.host = host
        super().__init__(429, f"redirect rejected: {host} is under an HTTP 429 backoff")


_PERMANENT_HTTP_STATUSES = {401, 403, 404, 410}

# HTTP 429 backoff bounds. A provider's Retry-After is honored within these
# limits; an absent or unparseable value uses the default.
_RATE_LIMIT_DEFAULT_SECONDS = 3600
_RATE_LIMIT_MIN_SECONDS = 60
# Retry-After is honoured in full up to a year (an effectively indefinite hold);
# backoffs longer than a week are flagged for operator review rather than shortened.
_RATE_LIMIT_MAX_SECONDS = 365 * 24 * 3600
_RATE_LIMIT_REVIEW_SECONDS = 7 * 24 * 3600
_EXECUTION_PROFILES = frozenset({"cloud", "local"})


def _retry_after_seconds(value: str | None, now: dt.datetime, default: int = _RATE_LIMIT_DEFAULT_SECONDS) -> int:
    """Parse Retry-After (delta-seconds or HTTP-date) into bounded seconds."""
    # Provider-supplied header: never let a malformed value escape this function.
    seconds = None
    try:
        text = str(value or "").strip()
        if re.fullmatch(r"[0-9]+", text):
            # HTTP allows any number of digits. Classify the whole value before
            # capping it: strip leading zeros first, and treat a value too long
            # to matter as beyond the maximum (an operator hold). Truncating
            # first would turn a padded long delay into the minimum.
            digits = text.lstrip("0") or "0"
            seconds = int(digits) if len(digits) <= 10 else _RATE_LIMIT_MAX_SECONDS
        elif text and len(text) <= 64:
            when = email.utils.parsedate_to_datetime(text)
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
            seconds = int((when - now).total_seconds())
    except Exception:
        seconds = None
    if seconds is None:
        seconds = default
    # Requests beyond the maximum come back as the maximum; the caller marks
    # them hold-until-cleared, so they are never resumed automatically.
    return max(_RATE_LIMIT_MIN_SECONDS, min(_RATE_LIMIT_MAX_SECONDS, seconds))


def _hostname(url: object) -> str | None:
    try:
        host = urllib.parse.urlparse(str(url or "")).hostname
    except ValueError:
        return None
    return host.lower().rstrip(".") if host else None


def _source_host(source: dict) -> str | None:
    return _hostname(source.get("url"))


def _source_hosts(source: dict) -> list[str]:
    """Every provider host a source check is configured to contact."""
    hosts = [_source_host(source)]
    for key in ("gac_completeness", "mngac_completeness"):
        settings = source.get(key)
        if isinstance(settings, dict):
            hosts.append(_hostname(settings.get("metadata_url")))
    return list(dict.fromkeys(host for host in hosts if host))


def _rate_limit_not_before(entry: object) -> dt.datetime | None:
    """The entry's backoff deadline as an aware instant, or None when unreadable."""
    if not isinstance(entry, dict):
        return None
    try:
        not_before = dt.datetime.fromisoformat(str(entry.get("not_before")))
    except ValueError:
        return None
    return not_before if not_before.tzinfo is not None else None


def _active_rate_limits(previous: object, now: dt.datetime) -> dict:
    """Return persisted per-host 429 backoffs that have not yet expired.

    A damaged entry for a named host never releases that host: it becomes an
    operator hold (``invalid_backoff``) until someone repairs or clears it.
    """
    active = {}
    if not isinstance(previous, dict):
        return active
    for host, entry in previous.items():
        if not isinstance(host, str) or not host:
            continue
        if isinstance(entry, dict) and entry.get("hold_until_cleared") is True:
            # The provider asked for longer than the maximum: stay blocked until
            # an operator clears the entry, however much time passes. Checked
            # before the deadline, so a hold never depends on a readable time.
            active[host] = dict(entry)
            continue
        not_before = _rate_limit_not_before(entry)
        if not_before is None:
            # Fail closed: an unreadable deadline is not evidence the backoff ended.
            active[host] = {**(entry if isinstance(entry, dict) else {}),
                            "hold_until_cleared": True, "operator_review": True, "invalid_backoff": True}
            continue
        if not_before > now:
            # Re-bound stored values only to the (year-long) maximum; a provider's
            # requested backoff is never shortened.
            ceiling = now + dt.timedelta(seconds=_RATE_LIMIT_MAX_SECONDS)
            active[host] = {**entry, "not_before": min(not_before, ceiling).isoformat()}
    return active


def _resolve_execution_profile(execution_profile: str | None) -> str | None:
    profile = (execution_profile or os.environ.get("WATCHTOWER_EXECUTION_PROFILE") or "").strip().lower() or None
    if profile is not None and profile not in _EXECUTION_PROFILES | {"any"}:
        raise ValueError(f"unsupported execution profile: {profile}")
    return profile


def source_disabled(source: dict) -> bool:
    """Whether a registry entry is parked. Fails closed on a malformed flag.

    Only an absent ``enabled`` or JSON ``true`` runs; a string such as
    ``"false"`` or a number is never read as enabled (registry validation
    also rejects it before any request).
    """
    return "enabled" in source and source["enabled"] is not True


def _profile_skip_reason(source: dict, execution_profile: str | None) -> str | None:
    """Explain why a source must not be polled by this worker, if it must not."""
    if source_disabled(source):
        return "disabled"
    profiles = source.get("execution_profiles")
    if execution_profile:
        if not profiles or (execution_profile not in profiles and "any" not in profiles):
            return "execution-profile"
        return None
    # No worker profile: only unassigned (legacy) sources and "any" sources may
    # run. Assigned sources require the worker to declare where it is running.
    if profiles and "any" not in profiles:
        return "execution-profile-unresolved"
    return None


def _held_county_slugs() -> frozenset[str]:
    """Counties whose research decision is hold-for-terms, read from the data file each run."""
    from clearparcel.datawatch.parcel_access import load_parcel_access
    counties = json.loads(Path(__file__).with_name("minnesota_counties.json").read_text(encoding="utf-8"))["counties"]
    slug_by_name = {str(c.get("name")): str(c.get("slug")) for c in counties}
    return frozenset(slug_by_name[name] for name, record in load_parcel_access().items()
                     if (record.get("monitoring") or {}).get("decision") == "hold-for-terms" and name in slug_by_name)


@functools.lru_cache(maxsize=1)
def _county_slugs() -> dict:
    counties = json.loads(Path(__file__).with_name("minnesota_counties.json").read_text(encoding="utf-8"))["counties"]
    return {str(c.get("name")): str(c.get("slug")) for c in counties}


def _county_slug(name: str) -> str | None:
    """Canonical county slug for a Minnesota county name from the bundled county list."""
    return _county_slugs().get(name)


def _hold_skip_reason(source: dict, held_counties: frozenset[str]) -> str | None:
    """County-direct parcel sources for hold-for-terms counties are never polled (AGENTS.md)."""
    slug = str(source.get("county_slug") or "").strip().lower()
    if slug and slug in held_counties and str(source.get("category") or "").strip().lower().startswith("parcel"):
        return "hold-for-terms"
    return None


def _permissions_by_slug() -> dict[str, dict]:
    """Per-county permission records from the research file, keyed by county slug."""
    from clearparcel.datawatch.parcel_access import CountyPermission, load_parcel_access
    return CountyPermission.index_by_slug(load_parcel_access())


def _permission_skip_reason(source: dict, permissions: dict[str, dict]) -> str | None:
    from clearparcel.datawatch.parcel_access import CountyPermission
    slug = str(source.get("county_slug") or "").strip().lower()
    if not slug:
        return None
    return CountyPermission.skip_reason(source, permissions.get(slug))


# The product token and repository URL stay stable. The comment carries the
# official name; User-Agent tokens cannot contain spaces.
USER_AGENT = f"GIS-Data-Watchtower/0.1 ({PRODUCT_NAME}; +https://github.com/clearparcel/GIS-Data-Watchtower)"
_REDIRECT_CODES = {301, 302, 303, 307, 308}
_ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")
_MAX_DIAGNOSTIC_CHARS = 1024
_MNGAC_NUMERIC_NO_VALUE_FIELDS = {"EMV_LAND","EMV_BLDG","EMV_TOTAL","TAX_YEAR","MKT_YEAR","TAX_CAPAC","TOTAL_TAX","SPEC_ASSES"}


class ProviderResponseTooLargeError(RuntimeError):
    """A provider response exceeded the configured byte budget."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _safe_diagnostic(value, limit: int = _MAX_DIAGNOSTIC_CHARS) -> str:
    """Make lower-trust diagnostics inert in JSON, terminals, and line-oriented logs."""
    text = _ANSI_ESCAPE_RE.sub("", str(value if value is not None else ""))
    out = []
    for char in text:
        code = ord(char)
        if char in "\r\n\t":
            out.append(" ")
        elif code < 32 or 127 <= code < 160:
            out.append(f"\\x{code:02x}")
        else:
            out.append(char)
    cleaned = re.sub(r"\s+", " ", "".join(out)).strip()
    if len(cleaned) > max(16, int(limit)):
        cleaned = cleaned[: max(15, int(limit) - 1)] + "…"
    return cleaned


def _max_response_bytes() -> int:
    default = 16 * 1024 * 1024
    hard_max = 128 * 1024 * 1024
    try:
        value = int(os.environ.get("WATCHTOWER_MAX_RESPONSE_BYTES", default))
    except (TypeError, ValueError):
        value = default
    return max(1024, min(value, hard_max))


def _read_bounded(stream, limit: int | None = None) -> bytes:
    limit = _max_response_bytes() if limit is None else max(1, int(limit))
    chunks = []
    total = 0
    while True:
        chunk = stream.read(min(65536, limit - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ProviderResponseTooLargeError(f"provider response exceeded {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


def _redirect_allow_hosts() -> set[str]:
    return {
        item.strip().lower().rstrip(".")
        for item in os.environ.get("WATCHTOWER_REDIRECT_ALLOW_HOSTS", "").split(",")
        if item.strip()
    }


def _url_host(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise RuntimeError(f"redirect rejected: unsupported scheme {parsed.scheme or '<none>'}")
    if parsed.username is not None or parsed.password is not None:
        raise RuntimeError("redirect rejected: URL userinfo is not allowed")
    if not parsed.hostname:
        raise RuntimeError("redirect rejected: destination has no hostname")
    return parsed.hostname.lower().rstrip(".")


# Hosts under an HTTP 429 backoff during the current check run. Redirects to
# them are refused so a different source cannot reach a host that asked to stop.
_RUN_BLOCKED_HOSTS: contextvars.ContextVar[set] = contextvars.ContextVar("watchtower_blocked_hosts")
# Optional durable sink for 429 backoffs beyond local state (the cloud job's
# storage embargo object). Called with the current backoffs after each local
# checkpoint; it must raise if it cannot persist them.
_RATE_LIMIT_SINK: contextvars.ContextVar = contextvars.ContextVar("watchtower_rate_limit_sink", default=None)
# County-editor URLs are public inputs. Keep their network boundary scoped to
# the adapter call so derived count URLs, redirects and fallbacks inherit it.
_PUBLIC_SOURCE_REQUESTS: contextvars.ContextVar[bool] = contextvars.ContextVar("watchtower_public_source_requests", default=False)


def _block_hosts(hosts) -> None:
    blocked = _RUN_BLOCKED_HOSTS.get(None)
    if blocked is not None:
        blocked.update(hosts)


def _public_request_url(url: str, deadline: RequestDeadline) -> str:
    """Bind an enrolled request to public addresses without a second DNS lookup."""
    if not _PUBLIC_SOURCE_REQUESTS.get():
        return url
    host = _url_host(url)
    parsed = urllib.parse.urlsplit(url)
    addresses = getattr(url, "addresses", None)
    if addresses is None:
        addresses = resolve_addresses(host, parsed.port or (443 if parsed.scheme == "https" else 80), deadline)
    if not addresses:
        raise RuntimeError("county monitoring request rejected: destination has no addresses")
    for family, _, _, _, sockaddr in addresses:
        address = ipaddress.ip_address(sockaddr[0])
        # Reject 6to4 explicitly: early supported Python patch versions called
        # even private-IPv4 embeddings global; newer ipaddress rejects them.
        if (family not in (socket.AF_INET, socket.AF_INET6) or not address.is_global
                or address.is_multicast or address.is_reserved or getattr(address, "is_site_local", False)
                or getattr(address, "sixtofour", None) is not None):
            raise RuntimeError("county monitoring request rejected: destination is not public")
    return PinnedURL(url, addresses)


def _validated_redirect(current_url: str, location: str, initial_url: str, *, deadline: RequestDeadline | None = None) -> str:
    target = urllib.parse.urljoin(current_url, location)
    target_host = _url_host(target)
    if target_host in _RUN_BLOCKED_HOSTS.get(()):
        raise BackedOffHostError(target_host)
    _url_host(initial_url)
    _url_host(current_url)
    if urllib.parse.urlsplit(target).scheme.lower() == "http" and "https" in {
        urllib.parse.urlsplit(current_url).scheme.lower(), urllib.parse.urlsplit(initial_url).scheme.lower()
    }:
        raise RuntimeError("redirect rejected: HTTPS request redirected to plain HTTP")
    if deadline is None:
        with RequestDeadline(20) as bounded:
            return _validated_redirect(current_url, location, initial_url, deadline=bounded)
    parsed = urllib.parse.urlsplit(target)
    addresses = resolve_addresses(target_host, parsed.port or (443 if parsed.scheme == "https" else 80), deadline)
    target = PinnedURL(target, addresses)
    target = _public_request_url(target, deadline)
    if not _PUBLIC_SOURCE_REQUESTS.get() and target_host in _redirect_allow_hosts():
        return target

    # A fresh lookup cannot establish the original connection's trust boundary.
    # Require public addresses even on same-host hops; private hops need explicit approval.
    reserved_host = target_host in {"localhost", "metadata.google.internal"} or target_host.endswith((".localhost", ".internal"))
    target_public = all(ipaddress.ip_address(info[4][0]).is_global for info in addresses)
    if reserved_host or not target_public:
        raise RuntimeError(f"redirect rejected: destination {target_host} is not public/approved")
    return target


def _max_redirects() -> int:
    try:
        value = int(os.environ.get("WATCHTOWER_MAX_REDIRECTS", "0"))
    except ValueError:
        value = 0
    return max(0, min(value, 10))


def _urllib_request_once(
    url: str,
    timeout: int,
    *,
    data: bytes | None = None,
    content_type: str | None = None,
    deadline: RequestDeadline | None = None,
    method: str | None = None,
) -> tuple[bytes, dict]:
    if deadline is None:
        with RequestDeadline(timeout) as bounded:
            return _urllib_request_once(url, timeout, data=data, content_type=content_type, deadline=bounded, method=method)
    url = _public_request_url(url, deadline)
    headers = {"User-Agent": USER_AGENT}
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, headers=headers, method=method or ("POST" if data is not None else "GET"))
    opener = guarded_opener(url, deadline, _NoRedirectHandler)
    try:
        with opener.open(req, timeout=deadline.remaining()) as response:
            content_length = response.headers.get("Content-Length")
            if content_length and method != "HEAD":
                try:
                    if int(content_length) > _max_response_bytes():
                        raise ProviderResponseTooLargeError(
                            f"provider response declared {content_length} bytes; limit is {_max_response_bytes()}"
                        )
                except ValueError:
                    pass
            body = b"" if method == "HEAD" else _read_bounded(response)
            deadline.remaining()
            return body, {
                "status": int(response.status),
                "headers": {k.lower(): v for k, v in response.headers.items()},
                "final_url": response.geturl(),
                "transport": "urllib-post" if data is not None else "urllib",
            }
    except urllib.error.HTTPError as exc:
        exc.close()
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        if exc.code == 429:
            raise ProviderRateLimitError(retry_after, _hostname(url)) from exc
        if exc.code in _PERMANENT_HTTP_STATUSES:
            raise PermanentProviderError(exc.code, f"provider returned HTTP {exc.code}; fallback transport not attempted") from exc
        if exc.code in _REDIRECT_CODES:
            return b"", {
                "status": int(exc.code),
                "headers": {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])},
                "final_url": url,
                "location": exc.headers.get("Location") if exc.headers else None,
                "transport": "urllib-post" if data is not None else "urllib",
            }
        raise RuntimeError(f"provider returned HTTP {exc.code}; fallback transport not attempted") from exc
    except Exception:
        deadline.remaining()
        raise

def load_config(path: str | Path) -> dict:
    config_path = Path(path).expanduser().resolve()
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    root = Path(os.environ.get("CLEARPARCEL_WATCHTOWER_ROOT") or config_path.parent.parent).expanduser().resolve()
    overrides = {
        "state_file": "CLEARPARCEL_WATCHTOWER_STATE_FILE",
        "history_file": "CLEARPARCEL_WATCHTOWER_HISTORY_FILE",
        "alerts_file": "CLEARPARCEL_WATCHTOWER_ALERTS_FILE",
        "alerts_text_file": "CLEARPARCEL_WATCHTOWER_ALERTS_TEXT_FILE",
        "aggregate_state_file": "CLEARPARCEL_WATCHTOWER_AGGREGATE_STATE_FILE",
    }
    for key, env_name in overrides.items():
        env_value = os.environ.get(env_name)
        if env_value:
            config[key] = env_value
            continue
        raw = config.get(key)
        if not raw:
            continue
        value = Path(raw).expanduser()
        if not value.is_absolute():
            value = root / value
        config[key] = str(value.resolve())
    config["_config_path"] = str(config_path)
    config["_root_dir"] = str(root)
    return config

def _validated_state(value: object) -> dict:
    """The minimum shape every state reader relies on (audit WT31-09).

    Valid JSON is not enough: a list or ``null`` root, or non-object
    containers, would fail later instead of falling back to the backup.
    """
    if not isinstance(value, dict):
        raise ValueError("Watchtower state root is not an object")
    for key in ("sources", "rate_limits"):
        if key in value and not isinstance(value[key], dict):
            raise ValueError(f"Watchtower state {key} is malformed")
    if "sources" in value and not all(isinstance(record, dict) for record in value["sources"].values()):
        raise ValueError("Watchtower state contains a malformed source record")
    return value


def load_state(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        return {"schema_version": 1, "sources": {}}
    try:
        return _validated_state(strict_json.loads(p.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as primary:  # JSONDecodeError, UnicodeDecodeError and bad shape
        backup = p.with_suffix(p.suffix + ".bak")
        if backup.is_file():
            try:
                recovered = _validated_state(strict_json.loads(backup.read_text(encoding="utf-8-sig")))
                recovered["_state_recovered_from_backup"] = True
                return recovered
            except (OSError, ValueError):
                pass
        raise RuntimeError(f"Watchtower state is unreadable: {p}") from primary

def _save_json(path: Path, value: dict) -> None:
    # Serialize first so a bad value cannot leave a partial file behind.
    raw = json.dumps(value, indent=2, allow_nan=False).encode("utf-8")
    if path.is_file():
        # Keep the last good file as .bak, itself written atomically, so a
        # crash mid-write never leaves both the primary and backup truncated.
        # Never replace a good backup with an unreadable primary.
        try:
            current = path.read_bytes()
            # Rotate only a document with the expected shape, never merely valid JSON.
            _validated_state(json.loads(current.decode("utf-8-sig")))
            atomic_write(path.with_suffix(path.suffix + ".bak"), current, mode=path.stat().st_mode & 0o777)
        except (OSError, ValueError):
            pass
    atomic_write(path, raw)

def _hash_json(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def _curl_response_metadata(output: bytes | str | None, headers_path: Path) -> tuple[int | None, str | None, str | None]:
    """Read the final observed status before considering transfer/body failures."""
    metadata = output.decode("utf-8", errors="replace") if isinstance(output, bytes) else (output or "")
    statuses = re.findall(r"(?m)^__CP_HTTP__([0-9]{3})\r?$", metadata)
    status = int(statuses[-1]) if statuses else None
    if status is not None and not 100 <= status <= 599:
        status = None
    redirects = re.findall(r"(?m)^__CP_REDIRECT__([^\r\n]*)\r?$", metadata)
    location = (redirects[-1].strip() if redirects else "") or None
    retry_after = None
    try:
        if headers_path.is_file() and headers_path.stat().st_size <= 256 * 1024:
            header_text = headers_path.read_text(encoding="iso-8859-1", errors="replace")
            # An interrupted curl may have dumped the response headers before
            # emitting its stdout marker. Only the last response can impose a stop.
            final_block = re.split(r"(?m)(?=^HTTP/)", header_text)[-1]
            status_line, newline, final_headers = final_block.partition("\n")
            if newline and (status is None or status < 200):
                if re.fullmatch(r"HTTP/[0-9]+(?:\.[0-9]+)?[ \t]+429(?:[ \t].*)?", status_line):
                    status = 429
            match = re.search(r"(?im)^Retry-After:[ \t]*([^\r\n]+)", final_headers)
            retry_after = match.group(1).strip() if match else None
    except OSError:
        pass  # Missing optional headers must not discard an observed backoff signal.
    return status, location, retry_after


def _curl_request_once(
    url: str,
    timeout: int,
    *,
    transport: str,
    data: bytes | None = None,
    content_type: str | None = None,
    deadline: RequestDeadline | None = None,
) -> tuple[bytes, dict]:
    if deadline is None:
        with RequestDeadline(timeout) as bounded:
            return _curl_request_once(url, timeout, transport=transport, data=data, content_type=content_type, deadline=bounded)
    url = _public_request_url(url, deadline)
    timeout = deadline.remaining()
    pinned = getattr(url, "addresses", None)
    if pinned and effective_proxy(url):
        raise RuntimeError("redirect rejected: configured proxy cannot enforce validated destination")
    curl_exe = shutil.which("curl") or shutil.which("curl.exe")
    if not curl_exe:
        raise RuntimeError("curl fallback unavailable")
    limit = _max_response_bytes()
    with tempfile.TemporaryDirectory(prefix="watchtower-curl-") as td:
        body_path = Path(td) / "body.bin"
        headers_path = Path(td) / "headers.txt"
        command = [
            curl_exe,
            "--disable",
            "--globoff",
            "--connect-timeout", str(min(timeout, 15)),
            "--max-time", str(timeout),
            "--max-filesize", str(limit),
            "--proto", "=http,https",
            "-A", USER_AGENT,
            "-sS",
            "--suppress-connect-headers",
            "-D", str(headers_path),
            "-o", str(body_path),
            "-w", "\n__CP_HTTP__%{http_code}\n__CP_REDIRECT__%{redirect_url}",
        ]
        if pinned:
            parsed = urllib.parse.urlsplit(url)
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            ips = list(dict.fromkeys(info[4][0] for info in pinned))
            ips = [f"[{ip}]" if ":" in ip else ip for ip in ips]
            binding = ["--noproxy", "*"]
            try:
                ipaddress.ip_address(parsed.hostname)
            except ValueError:
                binding.extend(["--resolve", f"{parsed.hostname}:{port}:{','.join(ips)}"])
            command[2:2] = binding
        if data is not None:
            command.extend(["-H", f"Content-Type: {content_type or 'application/octet-stream'}", "--data-binary", "@-"])
        command.append(url)
        try:
            cp = subprocess.run(
                command,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=deadline.remaining(),
            )
        except subprocess.TimeoutExpired as exc:
            status, _, retry_after = _curl_response_metadata(exc.output, headers_path)
            if status == 429:
                raise ProviderRateLimitError(retry_after, _hostname(url)) from None
            if status in _PERMANENT_HTTP_STATUSES:
                raise PermanentProviderError(status, f"curl HTTP status {status}; transfer timed out") from None
            raise TimeoutError("provider request wall-clock deadline exceeded") from None
        status, location, retry_after = _curl_response_metadata(cp.stdout, headers_path)
        if status == 429:
            raise ProviderRateLimitError(retry_after, _hostname(url))
        if status in _PERMANENT_HTTP_STATUSES:
            raise PermanentProviderError(status, f"curl HTTP status {status}")
        deadline.remaining()
        if cp.returncode == 63:
            raise ProviderResponseTooLargeError(f"provider response exceeded {limit} bytes")
        if cp.returncode != 0:
            detail = _safe_diagnostic(cp.stderr.decode("utf-8", errors="replace"))
            raise RuntimeError(f"curl failed ({cp.returncode}: {detail})")
        if status is None:
            raise RuntimeError("curl returned no HTTP status marker")
        if body_path.is_file() and body_path.stat().st_size > limit:
            raise ProviderResponseTooLargeError(f"provider response exceeded {limit} bytes")
        body = body_path.read_bytes() if body_path.is_file() else b""
        return body, {
            "status": status,
            "headers": {},
            "final_url": url,
            "location": location,
            "transport": transport,
        }


def _curl_request(
    url: str,
    timeout: int,
    *,
    transport: str = "curl",
    initial_url: str | None = None,
    data: bytes | None = None,
    content_type: str | None = None,
    deadline: RequestDeadline | None = None,
    redirect_budget: int | None = None,
) -> tuple[bytes, dict]:
    if deadline is None:
        with RequestDeadline(timeout) as bounded:
            return _curl_request(url, timeout, transport=transport, initial_url=initial_url, data=data, content_type=content_type, deadline=bounded, redirect_budget=redirect_budget)
    url = _public_request_url(url, deadline)
    deadline.remaining()
    initial_url = initial_url or url
    current = url
    max_redirects = _max_redirects() if redirect_budget is None else max(0, int(redirect_budget))
    for hop in range(max_redirects + 1):
        body, meta = _curl_request_once(
            current, timeout, transport=transport, data=data, content_type=content_type, deadline=deadline
        )
        status = int(meta.get("status") or 0)
        if status in _REDIRECT_CODES:
            location = meta.get("location")
            if not location:
                raise RuntimeError(f"provider returned redirect HTTP {status} without Location")
            if data is not None and status not in (307, 308):
                raise RuntimeError(f"POST redirect HTTP {status} rejected to avoid method/payload forwarding")
            if hop >= max_redirects:
                raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")
            current = _validated_redirect(current, str(location), initial_url, deadline=deadline)
            continue
        if status in _PERMANENT_HTTP_STATUSES:
            raise PermanentProviderError(status, f"curl HTTP status {status}")
        if status < 200 or status >= 300:
            raise RuntimeError(f"curl HTTP status {status}")
        meta["final_url"] = current
        return body, meta
    raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")


def _request(url: str, timeout: int, *, prefer_curl: bool = False, deadline: RequestDeadline | None = None) -> tuple[bytes, dict]:
    if deadline is None:
        with RequestDeadline(timeout) as bounded:
            return _request(url, timeout, prefer_curl=prefer_curl, deadline=bounded)
    url = _public_request_url(url, deadline)
    _url_host(url)
    if prefer_curl:
        return _curl_request(url, timeout, transport="curl-preferred", deadline=deadline)
    current = url
    max_redirects = _max_redirects()
    for hop in range(max_redirects + 1):
        try:
            body, meta = _urllib_request_once(current, timeout, deadline=deadline)
        except (urllib.error.URLError, TimeoutError, OSError) as primary:
            deadline.remaining()
            try:
                body, meta = _curl_request(current, timeout, transport="curl-fallback", initial_url=url, deadline=deadline, redirect_budget=max_redirects - hop)
                meta["primary_error"] = _safe_diagnostic(f"{type(primary).__name__}: {primary}")
                return body, meta
            except (ProviderRateLimitError, PermanentProviderError):
                raise
            except Exception as fallback:
                raise RuntimeError(
                    f"urllib transport failed ({_safe_diagnostic(type(primary).__name__ + ': ' + str(primary))}); "
                    f"curl fallback failed ({_safe_diagnostic(type(fallback).__name__ + ': ' + str(fallback))})"
                ) from primary
        status = int(meta.get("status") or 0)
        if status in _REDIRECT_CODES:
            location = meta.get("location")
            if not location:
                raise RuntimeError(f"provider returned redirect HTTP {status} without Location")
            if hop >= max_redirects:
                raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")
            current = _validated_redirect(current, str(location), url, deadline=deadline)
            continue
        if status in _PERMANENT_HTTP_STATUSES:
            raise PermanentProviderError(status)
        if status < 200 or status >= 300:
            raise RuntimeError(f"provider returned HTTP {status}")
        meta["final_url"] = current
        return body, meta
    raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")


def _head_request(url: str, timeout: int) -> dict:
    """Perform a redirect-guarded HEAD request without downloading the response body."""
    _url_host(url)
    current = url
    max_redirects = _max_redirects()
    with RequestDeadline(timeout) as deadline:
        current = _public_request_url(current, deadline)
        for hop in range(max_redirects + 1):
            _, meta = _urllib_request_once(current, timeout, method="HEAD", deadline=deadline)
            status = int(meta.get("status") or 0)
            if status in _REDIRECT_CODES:
                location = meta.get("location")
                if not location:
                    raise RuntimeError(f"provider returned redirect HTTP {status} without Location")
                if hop >= max_redirects:
                    raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")
                current = _validated_redirect(current, str(location), url, deadline=deadline)
                continue
            if status < 200 or status >= 300:
                raise RuntimeError(f"provider returned HTTP {status}")
            meta["transport"] = "urllib-head"
            return meta
    raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")


def _http_file(source: dict, timeout: int) -> dict:
    meta = _head_request(source["url"], timeout)
    headers = meta.get("headers") or {}
    tracked = {
        "etag": headers.get("etag"),
        "last_modified": headers.get("last-modified"),
        "content_length": headers.get("content-length"),
    }
    tracked = {k: v for k, v in tracked.items() if v not in (None, "")}
    content_type = headers.get("content-type")
    problems = []
    expected = source.get("expected_content_type")
    if expected and content_type and str(expected).lower() not in str(content_type).lower():
        problems.append(f"content type changed: expected {expected}, got {content_type}")
    if not tracked:
        problems.append("provider returned no ETag, Last-Modified, or Content-Length freshness metadata")
    return {
        "http_status": meta["status"],
        "transport": meta.get("transport"),
        "content_type": content_type,
        "tracked_values": tracked,
        "schema_hash": _hash_json({"content_type": content_type}),
        "problems": problems,
    }


def _provider_json(body: bytes):
    """Parse provider JSON; NaN/Infinity values are read as missing (None)."""
    return strict_json.loads(body.decode("utf-8-sig"))


def _json_request(url: str, timeout: int, *, prefer_curl: bool = False) -> tuple[dict, dict]:
    body, meta = _request(url, timeout, prefer_curl=prefer_curl)
    data = _provider_json(body)
    if isinstance(data, dict) and "error" in data:
        error = data["error"]
        code = error.get("code") if isinstance(error, dict) else None
        # ArcGIS can return a refusal inside an HTTP 200 response. Preserve
        # the same stop signal used by HTTP transport and optional probes.
        if isinstance(code, str) and re.fullmatch(r"[0-9]{3}", code):
            code = int(code)
        if type(code) is int:
            if code == 429:
                raise ProviderRateLimitError(host=_hostname(meta.get("final_url") or url))
            if code in _PERMANENT_HTTP_STATUSES | {498, 499}:
                raise PermanentProviderError(code, f"ArcGIS provider refused request (code {code})")
        raise RuntimeError(f"ArcGIS error: {_safe_diagnostic(data['error'])}")
    return data, meta


def _post_json(url: str, payload: dict, timeout: int, *, deadline: RequestDeadline | None = None) -> tuple[dict, dict]:
    if deadline is None:
        with RequestDeadline(timeout) as bounded:
            return _post_json(url, payload, timeout, deadline=bounded)
    url = _public_request_url(url, deadline)
    _url_host(url)
    body = json.dumps(payload).encode("utf-8")
    current = url
    max_redirects = _max_redirects()
    for hop in range(max_redirects + 1):
        try:
            raw, meta = _urllib_request_once(
                current, timeout, data=body, content_type="application/json", deadline=deadline
            )
        except (urllib.error.URLError, TimeoutError, OSError) as primary:
            deadline.remaining()
            try:
                raw, meta = _curl_request(
                    current,
                    timeout,
                    transport="curl-post-fallback",
                    deadline=deadline,
                    redirect_budget=max_redirects - hop,
                    initial_url=url,
                    data=body,
                    content_type="application/json",
                )
                meta["primary_error"] = _safe_diagnostic(f"{type(primary).__name__}: {primary}")
                data_obj = _provider_json(raw)
                return data_obj, meta
            except (ProviderRateLimitError, PermanentProviderError):
                raise
            except Exception as fallback:
                raise RuntimeError(
                    f"POST transport failed ({_safe_diagnostic(type(primary).__name__ + ': ' + str(primary))}); "
                    f"curl fallback failed ({_safe_diagnostic(type(fallback).__name__ + ': ' + str(fallback))})"
                ) from primary
        status = int(meta.get("status") or 0)
        if status in _REDIRECT_CODES:
            location = meta.get("location")
            if not location:
                raise RuntimeError(f"provider returned redirect HTTP {status} without Location")
            if status not in (307, 308):
                raise RuntimeError(f"POST redirect HTTP {status} rejected to avoid method/payload forwarding")
            if hop >= max_redirects:
                raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")
            current = _validated_redirect(current, str(location), url, deadline=deadline)
            continue
        if status in _PERMANENT_HTTP_STATUSES:
            raise PermanentProviderError(status)
        if status < 200 or status >= 300:
            raise RuntimeError(f"provider returned HTTP {status}")
        data_obj = _provider_json(raw)
        return data_obj, meta
    raise RuntimeError(f"provider redirect limit exceeded ({max_redirects})")

def _arcgis_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    query["f"] = ["json"]
    return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(query, doseq=True)))

def _arcgis_child_url(url: str, child: str, params: dict | None = None) -> str:
    """A child operation or sublayer URL built from the parsed layer URL (fifth review V10).

    Appending to the raw string would put ``/query`` inside an existing query
    string. Compatible existing parameters are kept; operation parameters
    override them.
    """
    parsed = urllib.parse.urlparse(url)
    query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
    query.update(params or {})
    return urllib.parse.urlunparse(parsed._replace(path=parsed.path.rstrip("/") + "/" + child,
                                                   query=urllib.parse.urlencode(query)))


def _spatial_wkid(data: dict) -> int | None:
    candidates = [
        data.get("sourceSpatialReference"),
        data.get("spatialReference"),
        (data.get("extent") or {}).get("spatialReference"),
    ]
    for sr in candidates:
        if isinstance(sr, dict):
            wkid = sr.get("latestWkid") or sr.get("wkid")
            if isinstance(wkid, int):
                return wkid
    return None

def _parcel_id_candidate(field_names: list[str]) -> tuple[str | None, str]:
    """Choose a likely parcel identifier conservatively; never treat OBJECTID as a parcel ID."""
    ranked = [
        ("parcelid", "high"), ("parcel_id", "high"), ("parcel_id_num", "high"),
        ("pin", "high"), ("pid", "high"), ("parcelno", "high"), ("parcel_no", "high"),
        ("parcelnumber", "high"), ("parcel_number", "high"),
        ("taxparcelid", "high"), ("tax_parcel_id", "high"),
        ("parcel", "medium"), ("taxid", "medium"), ("tax_id", "medium"),
    ]
    # Provider-supplied names are later placed in query clauses; skip anything unusual.
    field_names = [str(x) for x in field_names if _SQL_IDENTIFIER.fullmatch(str(x))]
    by_lower = {str(x).lower(): str(x) for x in field_names}
    for candidate, confidence in ranked:
        if candidate in by_lower:
            return by_lower[candidate], confidence
    for field in field_names:
        lower = str(field).lower()
        if ("parcel" in lower or lower.endswith("pin")) and not lower.startswith("object"):
            return str(field), "medium"
    return None, "none"


def _validated_provider_count(value, *, label: str = "count", maximum: int = 2_147_483_647) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be an integer")
    if value < 0 or value > maximum:
        raise ValueError(f"{label} out of allowed range 0..{maximum}")
    return value


_SQL_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _sql_identifier(field: str) -> str:
    """Return a provider field name only if it is safe to place in a where/having clause."""
    if not isinstance(field, str) or not _SQL_IDENTIFIER.fullmatch(field):
        raise ValueError(f"unsupported field name for an ArcGIS query: {_safe_diagnostic(str(field))}")
    return field


def _arcgis_count_query(url: str, where: str, timeout: int, *, prefer_curl: bool = False) -> int:
    query_url = _arcgis_child_url(url, "query", {
        "where": where, "returnCountOnly": "true", "f": "json",
    })
    data, _ = _json_request(query_url, timeout, prefer_curl=prefer_curl)
    return _validated_provider_count(data.get("count"), label="ArcGIS count")


def _response_features(data: object, label: str) -> list:
    """The ``features`` array of an ArcGIS query reply; a malformed reply is not an empty one."""
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list) or not all(isinstance(feature, dict) for feature in features):
        raise RuntimeError(f"{label} response has no valid features array")
    return features


def _arcgis_duplicate_id_summary(url: str, field: str, timeout: int, *, prefer_curl: bool = False) -> dict:
    field = _sql_identifier(field)
    query_url = _arcgis_child_url(url, "query", {
        "where": f"{field} IS NOT NULL",
        "outFields": field,
        "groupByFieldsForStatistics": field,
        "outStatistics": json.dumps([{"statisticType":"count","onStatisticField":field,"outStatisticFieldName":"n"}]),
        "having": "COUNT(" + field + ") > 1",
        "returnGeometry": "false", "resultRecordCount": "2000", "f": "json",
    })
    data, _ = _json_request(query_url, timeout, prefer_curl=prefer_curl)
    groups = _response_features(data, "ArcGIS duplicate-ID statistics")
    duplicate_groups = len(groups)
    # A group without a valid count is malformed, never a measured zero. The
    # query asks only for groups larger than one, so a smaller count is too.
    duplicate_rows = 0
    for group in groups:
        size = _validated_provider_count((group.get("attributes") or {}).get("n"),
                                         label="ArcGIS duplicate-ID group count")
        if size < 2:
            raise ValueError("ArcGIS duplicate-ID group count is below the requested minimum of 2")
        duplicate_rows += size - 1
    # A provider transfer limit below 2,000 also truncates the groups: the
    # totals are then lower bounds, not a complete scan (audit WT31-08).
    capped = len(groups) >= 2000 or data.get("exceededTransferLimit") is True
    return {"duplicate_id_groups": duplicate_groups, "duplicate_id_extra_rows": duplicate_rows, "duplicate_scan_capped": capped}


def _field_candidate(field_names: list[str], exact: list[str], contains: list[str] | None = None) -> str | None:
    # Provider-supplied names are later placed in query clauses; skip anything unusual.
    field_names = [str(x) for x in field_names if _SQL_IDENTIFIER.fullmatch(str(x))]
    by_lower = {str(x).lower(): str(x) for x in field_names}
    for name in exact:
        if name.lower() in by_lower:
            return by_lower[name.lower()]
    for field in field_names:
        lower = str(field).lower()
        if any(token.lower() in lower for token in (contains or [])):
            return str(field)
    return None


def _valid_bounds(extent: object) -> bool:
    """Finite numeric bounds with each minimum not above its maximum."""
    keys = ("xmin", "ymin", "xmax", "ymax")
    if not isinstance(extent, dict) or not all(
            type(extent.get(k)) in (int, float) and math.isfinite(extent[k]) for k in keys):
        return False
    return extent["xmin"] <= extent["xmax"] and extent["ymin"] <= extent["ymax"]


def _extent_basis(data: dict) -> dict | None:
    extent = data.get("extent") or {}
    keys = ("xmin", "ymin", "xmax", "ymax")
    # Impossible bounds are not a measurement: they would become the next
    # comparison baseline (fifth review V11). Unmeasured keeps the last bounds.
    if not _valid_bounds(extent):
        return None
    # An explicit reference describes these coordinates even if the layer uses
    # another native system. Do not infer a numeric ID for a custom reference.
    wkid = _spatial_wkid(extent) if "spatialReference" in extent else _spatial_wkid(data)
    return {k: extent[k] for k in keys} | {"wkid": wkid, "reference_version": 2}


def _extent_change(previous: dict | None, current: dict | None) -> dict | None:
    if not _valid_bounds(previous) or not _valid_bounds(current):
        return None
    if previous.get("reference_version") != current.get("reference_version"):
        # A legacy baseline may have been labeled with the native layer WKID.
        # Take the first corrected observation as the new comparison baseline.
        return None
    if previous.get("wkid") is None and current.get("wkid") is None:
        return None
    if previous.get("wkid") != current.get("wkid"):
        # Coordinates in different reference systems (or units) cannot be
        # subtracted; the extents are incomparable, not shifted (V11).
        return {"incomparable": True, "previous_wkid": previous.get("wkid"), "current_wkid": current.get("wkid")}
    deltas = {k: current[k] - previous[k] for k in ("xmin","ymin","xmax","ymax")}
    old_w = max(abs(previous["xmax"] - previous["xmin"]), 1e-12)
    old_h = max(abs(previous["ymax"] - previous["ymin"]), 1e-12)
    normalized = max(abs(deltas["xmin"])/old_w, abs(deltas["xmax"])/old_w, abs(deltas["ymin"])/old_h, abs(deltas["ymax"])/old_h) * 100.0
    return {"coordinate_deltas": deltas, "max_extent_shift_percent": normalized}


# Only text fields can hold a blank string. Numeric, date and ID fields must
# not be compared with '' (some provider SQL dialects reject or coerce it).
_TEXT_FIELD_TYPES = frozenset({"esriFieldTypeString"})


def _missing_predicate(field: str, field_type: object = None) -> str:
    """Null/blank predicate for one field, chosen from its layer metadata type."""
    field = _sql_identifier(field)
    if isinstance(field_type, str) and field_type.startswith("esriFieldType") and field_type not in _TEXT_FIELD_TYPES:
        return f"{field} IS NULL"
    # Text, or a type the layer did not report: keep the blank-string check.
    return f"{field} IS NULL OR {field} = ''"


def _completeness_from_missing(field: str, total: int | None, missing: int | None) -> dict:
    if total is not None and missing is not None and missing > total:
        # The two counts saw different moments of a changing layer. Keep the raw
        # counts for diagnosis; a clamped 0% would look like a real measurement.
        return {"field": field, "missing": missing, "populated": None, "complete_percent": None,
                "total": total, "inconsistent_counts": True}
    populated = None if total is None or missing is None else max(0, total - missing)
    pct = None if total in (None, 0) or populated is None else round((populated / total) * 100.0, 2)
    return {"field": field, "missing": missing, "populated": populated, "complete_percent": pct}


def _field_completeness(url: str, field: str, total: int | None, timeout: int, *, prefer_curl: bool = False,
                        field_type: object = None) -> dict:
    field = _sql_identifier(field)
    missing = _arcgis_count_query(url, _missing_predicate(field, field_type), timeout, prefer_curl=prefer_curl)
    return _completeness_from_missing(field, total, missing)


def _gac_population_expression(field_spec: dict, actual_field: str, *, standard_key: str = "parcel") -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", actual_field):
        raise ValueError(f"unsafe GAC field name: {actual_field}")
    data_type = str(field_spec.get("data_type") or "").lower()
    canonical = str(field_spec.get("field") or "").upper()
    if "text" in data_type:
        return f"CASE WHEN {actual_field} IS NULL OR {actual_field} = '' THEN 0 ELSE 1 END"
    if standard_key == "parcel" and canonical in _MNGAC_NUMERIC_NO_VALUE_FIELDS:
        return f"CASE WHEN {actual_field} IS NULL OR {actual_field} = 0 OR {actual_field} = -9999 THEN 0 ELSE 1 END"
    return f"CASE WHEN {actual_field} IS NULL THEN 0 ELSE 1 END"


def _mngac_population_expression(field_spec: dict, actual_field: str) -> str:
    """Backward-compatible parcel expression helper."""
    return _gac_population_expression(field_spec, actual_field, standard_key="parcel")


def _gac_statistic(
    field_spec: dict,
    actual_field: str,
    standard_key: str,
    *,
    text_population_mode: str = "nonblank",
) -> tuple[str, str]:
    """Return the provider statistic type/expression for one standard field."""
    if standard_key == "parcel":
        return "sum", _gac_population_expression(field_spec, actual_field, standard_key="parcel")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", actual_field):
        raise ValueError(f"unsafe GAC field name: {actual_field}")
    if "text" in str(field_spec.get("data_type") or "").lower():
        if text_population_mode == "non_null":
            return "count", actual_field
        if text_population_mode == "nonblank":
            return "count", f"NULLIF({actual_field}, '')"
        raise ValueError("GAC text_population_mode must be non_null or nonblank")
    return "count", actual_field


def _median(values: list[float]) -> float | None:
    clean = sorted(float(x) for x in values if isinstance(x, (int, float)))
    if not clean:
        return None
    mid = len(clean) // 2
    if len(clean) % 2:
        return round(clean[mid], 2)
    return round((clean[mid - 1] + clean[mid]) / 2.0, 2)




def _gac_enabled(settings: object) -> bool:
    """Whether a completeness setting asks for statistics: ``true`` or a non-empty object.

    The registry refuses other types (fourth review Q05); a stray string or
    number is never read as on here either.
    """
    return settings is True or (isinstance(settings, dict) and bool(settings))


def _arcgis_gac_completeness(
    url: str,
    field_names: list[str],
    object_id_field: str | None,
    timeout: int,
    *,
    standard_key: str = "parcel",
    prefer_curl: bool = False,
    batch_size: int | None = None,
    county_name_field: str | None = None,
    county_code_field: str | None = None,
    population_scope: str | None = None,
    text_population_mode: str | None = None,
) -> dict:
    """Calculate bounded county/field population statistics for an MN GAC schema.

    Parcel retains the established all-field expression strategy. Address and Road
    default to provider-friendly Mandatory-field population using native grouped
    COUNT statistics; text fields use COUNT(NULLIF(field,'')) so null and empty
    string values are both unpopulated. All standard fields remain schema-checked.
    """
    standard_key = normalize_standard_key(standard_key)
    schema = load_gac_standard(standard_key)
    defaults = gac_defaults(standard_key)
    specs = list(schema.get("fields") or [])
    if standard_key == "parcel":
        scope = "all"
        text_mode = "nonblank"
        if str(population_scope or "all").strip().lower() != "all":
            raise ValueError("parcel GAC population_scope must be all")
    else:
        scope = str(population_scope or defaults["routine_population_scope"]).strip().lower()
        if scope not in {"mandatory", "all"}:
            raise ValueError("GAC population_scope must be mandatory or all")
        text_mode = str(text_population_mode or defaults["routine_text_population_mode"]).strip().lower()
        if text_mode not in {"non_null", "nonblank"}:
            raise ValueError("GAC text_population_mode must be non_null or nonblank")

    by_lower = {str(name).lower(): str(name) for name in field_names}
    configured_county = county_name_field or defaults["county_name_field"]
    configured_code = defaults["county_code_field"] if county_code_field is None else county_code_field
    county_field = by_lower.get(str(configured_county).lower())
    code_field = by_lower.get(str(configured_code).lower()) if configured_code else None
    road = standard_key == "road"
    right_field = by_lower.get("co_name_r") if road else None
    if road and (not right_field or str(county_field).lower() != "co_name_l" or configured_code):
        raise RuntimeError("Road GAC completeness requires distinct left and right county-name fields without county-code grouping")
    oid_field = object_id_field or by_lower.get("objectid")
    if oid_field and not _SQL_IDENTIFIER.fullmatch(str(oid_field)):
        raise ValueError("GAC object-id field name is not a plain identifier")
    if not county_field or not oid_field or (configured_code and not code_field):
        required = f"{configured_county}"
        if configured_code:
            required += f", {configured_code}"
        raise RuntimeError(f"GAC {standard_key} completeness requires {required} and an object-id field")

    present_specs: list[tuple[dict, str]] = []
    missing_fields: list[str] = []
    for spec in specs:
        actual = by_lower.get(str(spec.get("field") or "").lower())
        if actual:
            present_specs.append((spec, actual))
        else:
            missing_fields.append(str(spec.get("field") or ""))

    scanned_specs = (
        present_specs
        if scope == "all"
        else [(spec, actual) for spec, actual in present_specs if spec.get("inclusion") == "Mandatory"]
    )
    scanned_fields = {str(spec.get("field") or "") for spec, _ in scanned_specs}

    effective_batch_size = defaults["routine_batch_size"] if batch_size is None else batch_size
    batch_size = max(1, min(int(effective_batch_size), 20))
    counties: dict[str, dict] = {}
    county_denominators: dict[str, tuple[str | None, int]] | None = None
    query_count = 0
    # Null and non-Minnesota groups also belong to the layer denominator.
    excluded_counts: dict[str, int] | None = None
    road_pair_denominators = None
    road_unique_populated: dict[str, int] = {}
    road_unique_records = 0
    for offset in range(0, len(scanned_specs), batch_size):
        batch = scanned_specs[offset:offset + batch_size]
        stats = [{
            "statisticType": "count",
            "onStatisticField": oid_field,
            "outStatisticFieldName": "record_count",
        }]
        aliases: dict[str, dict] = {}
        sum_aliases: set[str] = set()
        for idx, (spec, actual) in enumerate(batch):
            alias = f"p{idx}"
            aliases[alias] = spec
            statistic_type, statistic_field = _gac_statistic(
                spec, actual, standard_key, text_population_mode=text_mode
            )
            if statistic_type == "sum":
                sum_aliases.add(alias)
            stats.append({
                "statisticType": statistic_type,
                "onStatisticField": statistic_field,
                "outStatisticFieldName": alias,
            })
        group_fields = [county_field] + ([right_field] if road else ([code_field] if code_field else []))
        grouped_fields = ",".join(group_fields)
        params = {
            "where": "1=1",
            "groupByFieldsForStatistics": grouped_fields,
            "outFields": grouped_fields,
            "outStatistics": json.dumps(stats, separators=(",", ":")),
            "returnGeometry": "false",
            "orderByFields": grouped_fields if road else county_field,
            "f": "json",
        }
        query_url = _arcgis_child_url(url, "query", params)
        data, _ = _json_request(query_url, timeout, prefer_curl=prefer_curl)
        query_count += 1
        if data.get("exceededTransferLimit") is True:
            raise RuntimeError("GAC statistics response exceeded the provider transfer limit")
        batch_denominators: dict[str, tuple[str | None, int]] = {}
        batch_excluded: dict[str, int] = {}
        road_pairs = {}
        road_batch_unique = 0
        for feature in _response_features(data, "GAC statistics"):
            attrs = feature.get("attributes") or {}
            # A group without its grouping attributes is malformed, never an
            # empty county; a present null county is a genuine null group.
            if county_field not in attrs:
                raise RuntimeError(f"GAC statistics group is missing its {county_field} attribute")
            raw_value = attrs.get(county_field)
            if raw_value is not None and not isinstance(raw_value, str):
                # A county name is text; a number or object is a malformed group.
                raise RuntimeError(f"GAC statistics group has a non-text {county_field} value")
            raw_county_name = (raw_value or "").strip()
            if road:
                if right_field not in attrs or (attrs[right_field] is not None and not isinstance(attrs[right_field], str)):
                    raise RuntimeError("Road GAC statistics group is missing a valid right county-name attribute")
                right_value = attrs[right_field]
                pair = (raw_value, right_value)
                if pair in road_pairs:
                    raise RuntimeError("Duplicate road GAC county-pair group")
                count = _validated_provider_count(attrs.get("record_count"), label="road GAC pair row count")
                road_pairs[pair] = count
                left_name = canonical_minnesota_county(raw_value)
                right_name = canonical_minnesota_county(right_value)
                names = sorted({n for n in (left_name, right_name) if n})
                if not names:
                    # Exclude a physical record only when neither side is recognized.
                    # Preserve distinct raw pair identities across batches below.
                    excluded_label = " / ".join(sorted({v.strip() for v in pair if v and v.strip()}))
                    batch_excluded[excluded_label] = batch_excluded.get(excluded_label, 0) + count
                    continue
                road_batch_unique += count
                for alias, spec in aliases.items():
                    if alias not in attrs:
                        raise ValueError(f"missing GAC statistic {alias}")
                    raw = attrs[alias]
                    if raw is None and count == 0 and alias in sum_aliases:
                        raw = 0
                    populated = _validated_provider_count(raw, label=f"road GAC {spec['field']} pair population", maximum=count)
                    field = spec["field"]
                    road_unique_populated[field] = road_unique_populated.get(field, 0) + populated
                    for name in names:
                        entry = counties.setdefault(name, {"county_name": name, "county_code": None, "record_count": 0, "fields": {}})
                        value = entry["fields"].setdefault(field, {"populated": 0, "record_count": 0})
                        value["populated"] += populated
                        value["record_count"] += count
                for name in names:
                    previous = batch_denominators.get(name, (None, 0))[1]
                    batch_denominators[name] = (None, previous + count)
                    if road_pair_denominators is None:
                        entry = counties.setdefault(name, {"county_name": name, "county_code": None, "record_count": 0, "fields": {}})
                        entry["record_count"] += count
                        for side, included in (("left", name == left_name), ("right", name == right_name), ("both", name == left_name == right_name)):
                            key = side + "_association_count"
                            entry[key] = entry.get(key, 0) + (count if included else 0)
                continue
            # Every standard, parcel included, joins on the canonical Minnesota
            # county: an alias or typo is never a separate county (fourth review Q06).
            county_name = canonical_minnesota_county(raw_county_name)
            if not county_name:
                count = _validated_provider_count(
                    attrs.get("record_count"), label=f"{standard_key} GAC unrepresented group row count")
                batch_excluded[raw_county_name] = batch_excluded.get(raw_county_name, 0) + count
                continue
            record_count = _validated_provider_count(
                attrs.get("record_count"),
                label=f"{county_name} GAC {standard_key} row count",
            )
            county_code = (str(attrs.get(code_field) or "").strip() or None) if code_field else None
            if county_name in batch_denominators:
                raise RuntimeError(f"duplicate GAC county group in statistics response: {county_name}")
            batch_denominators[county_name] = (county_code, record_count)
            entry = counties.setdefault(county_name, {
                "county_name": county_name,
                "county_code": county_code,
                "record_count": record_count,
                "fields": {},
            })
            for alias, spec in aliases.items():
                if alias not in attrs:
                    raise ValueError(f"missing GAC statistic {alias}")
                raw = attrs.get(alias)
                # SQL SUM may be null for an empty group, but a missing or
                # malformed count must never become a plausible percentage.
                if raw is None and record_count == 0 and alias in sum_aliases:
                    raw = 0
                populated = _validated_provider_count(
                    raw, label=f"{county_name} GAC {spec['field']} population",
                    maximum=record_count,
                )
                pct = None if record_count == 0 else round(populated / record_count * 100.0, 2)
                entry["fields"][spec["field"]] = {
                    "populated": populated,
                    "record_count": record_count,
                    "percent": pct,
                }
        if road:
            if road_pair_denominators is None:
                road_pair_denominators = road_pairs
                road_unique_records = road_batch_unique
            elif road_pair_denominators != road_pairs or road_unique_records != road_batch_unique:
                raise RuntimeError("Road GAC statistics batches returned inconsistent county pairs or record counts")
        if county_denominators is None:
            county_denominators = batch_denominators
            excluded_counts = batch_excluded
        elif batch_denominators != county_denominators or batch_excluded != excluded_counts:
            raise RuntimeError("GAC statistics batches returned inconsistent county groups or record counts")


    excluded_counts = excluded_counts or {}
    excluded_county_names = sorted(name for name in excluded_counts if name)
    all_field_count = len(specs)
    mandatory_fields = [x["field"] for x in specs if x.get("inclusion") == "Mandatory"]
    for entry in counties.values():
        record_count = int(entry.get("record_count") or 0)
        fields = entry["fields"]
        if road:
            for value in fields.values():
                if value["record_count"] != record_count:
                    raise RuntimeError("Road GAC population denominator disagrees with county association count")
                value["percent"] = None if not record_count else round(value["populated"] / record_count * 100.0, 2)
        scanned_populated_cells = sum(
            int((fields.get(field) or {}).get("populated") or 0) for field in scanned_fields
        )
        mandatory_populated = sum(
            int((fields.get(field) or {}).get("populated") or 0) for field in mandatory_fields
        )
        mandatory_possible = record_count * len(mandatory_fields)
        entry["field_count"] = all_field_count
        entry["scanned_field_count"] = len(scanned_fields)
        entry["population_scope"] = scope
        entry["scanned_fields_with_values"] = sum(
            1 for field in scanned_fields if int((fields.get(field) or {}).get("populated") or 0) > 0
        )
        if scope == "all":
            possible_cells = record_count * all_field_count
            entry["fields_with_values"] = entry["scanned_fields_with_values"]
            entry["field_population_percent"] = (
                None if not possible_cells else round(scanned_populated_cells / possible_cells * 100.0, 2)
            )
        else:
            entry["fields_with_values"] = None
            entry["field_population_percent"] = None
        entry["mandatory_population_percent"] = (
            None if not mandatory_possible else round(mandatory_populated / mandatory_possible * 100.0, 2)
        )
        entry["mandatory_fields_full"] = sum(
            1 for field in mandatory_fields
            if record_count > 0
            and int((fields.get(field) or {}).get("populated") or 0) == record_count
        )
        entry["mandatory_field_count"] = len(mandatory_fields)

    total_records = road_unique_records if road else sum(int(x.get("record_count") or 0) for x in counties.values())
    field_summaries: dict[str, dict] = {}
    for spec in specs:
        field = spec["field"]
        scanned = field in scanned_fields
        populated = (
            (road_unique_populated.get(field, 0) if road else
             sum(int((x["fields"].get(field) or {}).get("populated") or 0) for x in counties.values()))
            if scanned else None
        )
        percentages = (
            [
                (x["fields"].get(field) or {}).get("percent")
                for x in counties.values()
                if isinstance((x["fields"].get(field) or {}).get("percent"), (int, float))
            ]
            if scanned else []
        )
        field_summaries[field] = {
            "label": spec.get("label"),
            "section": spec.get("section"),
            "section_name": spec.get("section_name"),
            "inclusion": spec.get("inclusion"),
            "data_type": spec.get("data_type"),
            "present_in_source_schema": field not in missing_fields,
            "population_scanned": scanned,
            "populated": populated if scanned and field not in missing_fields else None,
            "record_count": total_records if scanned and field not in missing_fields else None,
            "percent": (
                None if not scanned or field in missing_fields or total_records == 0
                else round(int(populated or 0) / total_records * 100.0, 2)
            ),
            "counties_with_values": (
                sum(
                    1 for x in counties.values()
                    if int((x["fields"].get(field) or {}).get("populated") or 0) > 0
                ) if scanned else None
            ),
            "counties_covered": len(counties) if scanned else None,
            "county_median_percent": _median(percentages),
        }

    mandatory_populated_cells = (sum(road_unique_populated.get(field, 0) for field in mandatory_fields) if road else sum(
        int((entry["fields"].get(field) or {}).get("populated") or 0)
        for entry in counties.values() for field in mandatory_fields
    ))
    if standard_key == "parcel":
        method = (
            "ArcGIS grouped statistics; text blanks and nulls are unpopulated. "
            "Standard parcel tax/value fields that define 0 as No value and -9999 "
            "as No data treat both as unpopulated."
        )
    else:
        text_rule = (
            "NULL values are unpopulated; empty strings may count as populated"
            if text_mode == "non_null"
            else "NULL and empty-string text values are unpopulated"
        )
        method = (
            f"{scope.title()}-field population using bounded ArcGIS grouped counts; "
            f"{text_rule}. All standard fields remain schema-checked."
        )
    overall_population = None
    if scope == "all" and total_records and all_field_count:
        overall_population = round(
            (sum(road_unique_populated.values()) if road else sum(
                int((entry["fields"].get(spec["field"]) or {}).get("populated") or 0)
                for entry in counties.values() for spec in specs
            )) / (total_records * all_field_count) * 100.0,
            2,
        )
    return {
        "standard_key": standard_key,
        "standard": schema.get("standard") or {},
        "method": method,
        "population_scope": scope,
        "text_population_mode": text_mode,
        "county_grouping": {
            "name_field": county_field,
            "code_field": code_field,
            **({"right_name_field": right_field} if road else {}),
            "note": defaults["grouping_note"],
        },
        "covered_counties": len(counties),
        **({"road_attribution_basis": "either-side", "county_association_count": sum(c["record_count"] for c in counties.values())} if road else {}),
        "record_count": total_records,
        "field_count": all_field_count,
        "scanned_field_count": len(scanned_fields),
        "mandatory_field_count": len(mandatory_fields),
        "source_schema_missing_fields": missing_fields,
        "statistics_queries": query_count,
        "excluded_county_groups": len(excluded_county_names),
        "excluded_county_names": excluded_county_names,
        "unrepresented_group_record_count": sum(excluded_counts.values()),
        "field_population_percent": overall_population,
        "mandatory_population_percent": (
            None if not total_records or not mandatory_fields else round(
                mandatory_populated_cells / (total_records * len(mandatory_fields)) * 100.0, 2
            )
        ),
        "counties": counties,
        "fields": field_summaries,
        # "none": the schema was checked but no field population was scanned.
        "observation_status": "complete" if scanned_fields else "none",
    }


def _arcgis_mngac_completeness(
    url: str,
    field_names: list[str],
    object_id_field: str | None,
    timeout: int,
    *,
    prefer_curl: bool = False,
    batch_size: int = 12,
) -> dict:
    """Backward-compatible parcel completeness wrapper."""
    return _arcgis_gac_completeness(
        url,
        field_names,
        object_id_field,
        timeout,
        standard_key="parcel",
        prefer_curl=prefer_curl,
        batch_size=batch_size,
    )


def _gac_bool(value) -> bool | None:
    if type(value) is bool:
        return value
    if type(value) is int:
        # Numeric flags: 0 is an explicit false, not missing data.
        return {0: False, 1: True}.get(value)
    if value is None or not isinstance(value, str):
        return None
    text = value.strip().lower()
    if text in {"true", "yes", "y", "1"}:
        return True
    if text in {"false", "no", "n", "0"}:
        return False
    return None


def _gac_datetime(value) -> str | None:
    if value is None or type(value) is bool:
        return None
    try:
        if isinstance(value, (int, float)) or str(value).strip().isdigit():
            number = float(value)
            if number <= 0:
                return None
            if number > 10_000_000_000:
                number /= 1000.0
            return dt.datetime.fromtimestamp(number, tz=dt.timezone.utc).isoformat()
        parsed = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).isoformat()
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def _arcgis_gac_metadata(
    url: str,
    timeout: int,
    *,
    standard_key: str,
    prefer_curl: bool = False,
) -> dict:
    """Read bounded county participation/submission metadata from MnGeo's metadata layer."""
    standard_key = normalize_standard_key(standard_key)
    defaults = gac_defaults(standard_key)
    submission_field = defaults.get("metadata_submission_field")
    requested = [
        "agency_county", "county_name", "county_code", "county_fips",
        "gac_open", "ng911_upload",
    ]
    if submission_field:
        requested.append(str(submission_field))
    params = {
        "where": "1=1",
        "outFields": ",".join(requested),
        "returnGeometry": "false",
        "orderByFields": "county_name",
        "f": "json",
    }
    query_url = _arcgis_child_url(url, "query", params)
    data, _ = _json_request(query_url, timeout, prefer_curl=prefer_curl)
    if data.get("exceededTransferLimit") is True:
        raise RuntimeError("GAC participation metadata response exceeded the provider transfer limit")
    counties = {}
    for feature in _response_features(data, "GAC participation metadata"):
        attrs = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attrs, dict):
            raise RuntimeError("GAC participation metadata row has no attributes object")
        raw_county_name = attrs.get("county_name")
        if raw_county_name is None or raw_county_name == "":
            raw_county_name = attrs.get("agency_county")
        if raw_county_name is not None and not isinstance(raw_county_name, str):
            raise RuntimeError("GAC participation metadata has a non-text county identifier")
        raw_county_name = (raw_county_name or "").strip()
        if not raw_county_name:
            # A row without a county identifier may be any county: skipping it
            # would silently drop that county's participation (fifth review V07).
            raise RuntimeError("GAC participation metadata row has no county identifier")
        county_name = canonical_minnesota_county(raw_county_name)
        if not county_name:
            # A named non-county row (outside Minnesota's 87) is excluded.
            continue
        flags = {}
        for flag in ("gac_open", "ng911_upload"):
            if flag not in attrs:
                raise RuntimeError(f"GAC participation metadata is missing {flag} for {county_name}")
            value = attrs[flag]
            flags[flag] = _gac_bool(value)
            if flags[flag] is None and value is not None and not (isinstance(value, str) and not value.strip()):
                # A null flag is a genuine unknown; an unreadable one is malformed
                # and must not replace the county's last usable answer (V07).
                raise RuntimeError(f"GAC participation metadata has an unreadable {flag} value for {county_name}")
        row = {
            "county_name": county_name,
            "county_code": str(attrs.get("county_code") or "").strip() or None,
            "county_fips": str(attrs.get("county_fips") or "").strip() or None,
            "gac_open": flags["gac_open"],
            "ng911_upload": flags["ng911_upload"],
            "submitted_at": _gac_datetime(attrs.get(submission_field)) if submission_field else None,
        }
        if county_name in counties and counties[county_name] != row:
            # Conflicting rows for one county must not silently replace each
            # other; the last valid metadata is kept instead (fourth review Q07).
            raise RuntimeError(f"GAC participation metadata has conflicting rows for {county_name}")
        counties[county_name] = row
    if not counties:
        raise RuntimeError("GAC participation metadata returned no usable county rows")
    return counties


def _arcgis_geometry_sample(url: str, timeout: int, *, sample_size: int = 250, prefer_curl: bool = False) -> dict:
    """Retrieve a bounded geometry sample and calculate lightweight geometry signals."""
    query_url = _arcgis_child_url(url, "query", {
        "where": "1=1",
        "outFields": "",
        "returnGeometry": "true",
        "returnZ": "false",
        "returnM": "false",
        "resultRecordCount": str(max(1, min(int(sample_size), 1000))),
        "f": "json",
    })
    data, _ = _json_request(query_url, timeout, prefer_curl=prefer_curl)
    features = _response_features(data, "ArcGIS geometry sample")
    sampled = len(features)
    empty = 0
    multipart = 0
    rings_total = 0
    vertices_total = 0
    max_vertices = 0
    for feature in features:
        geometry = feature.get("geometry") or {}
        rings = geometry.get("rings")
        if not rings:
            empty += 1
            continue
        ring_count = len(rings)
        # Counts shapes with more than one ring: a second exterior part OR an
        # interior hole. The field names keep "multipart" for compatibility;
        # they are multiple-ring metrics (review 30, documented in configuration.md).
        multipart += 1 if ring_count > 1 else 0
        rings_total += ring_count
        vertices = sum(len(ring or []) for ring in rings)
        vertices_total += vertices
        max_vertices = max(max_vertices, vertices)
    return {
        "geometry_sample_size": sampled,
        "geometry_sample_empty": empty,
        "geometry_sample_multipart": multipart,
        "geometry_sample_multipart_percent": None if not sampled else round(multipart / sampled * 100.0, 2),
        "geometry_sample_avg_vertices": None if not sampled else round(vertices_total / sampled, 2),
        "geometry_sample_max_vertices": max_vertices,
        "geometry_sample_rings": rings_total,
    }


def _check_expected_layer_name(source: dict, actual: object) -> None:
    """Refuse a layer whose name differs from the registry's ``expected_layer_name``.

    Providers sometimes renumber layers inside a service (MnGeo swapped
    plan_parcels_open layers 0 and 1 in November 2026). The URL then still
    answers, but with a different dataset. Stopping on the layer definition
    names the real cause and avoids count or completeness queries against the
    wrong layer.
    """
    expected = source.get("expected_layer_name")
    if not isinstance(expected, str) or not expected.strip():
        return
    if str(actual or "").strip().casefold() != expected.strip().casefold():
        raise PermanentProviderError(
            200,
            f"layer name mismatch: expected {expected.strip()!r}, provider returned {actual!r}; "
            "the provider may have renumbered layers in this service, so check the source URL's layer id",
        )


def _arcgis_layer(source: dict, timeout: int) -> dict:
    data, meta = _json_request(_arcgis_url(source["url"]), timeout, prefer_curl=bool(source.get("prefer_curl")))
    _check_expected_layer_name(source, data.get("name"))
    fields = [
        {
            "name": f.get("name"),
            "type": f.get("type"),
            "length": f.get("length"),
            "nullable": f.get("nullable"),
        }
        for f in data.get("fields", [])
        if f.get("name")
    ]
    fields_sorted = sorted(fields, key=lambda x: x["name"].lower())
    schema_basis = {
        "geometryType": data.get("geometryType"),
        "wkid": _spatial_wkid(data),
        "objectIdField": data.get("objectIdField") or data.get("objectIdFieldName"),
        "fields": fields_sorted,
    }
    result = {
        "http_status": meta["status"],
        "transport": meta.get("transport"),
        "service_name": data.get("name"),
        "type": data.get("type"),
        "geometry_type": data.get("geometryType"),
        "wkid": _spatial_wkid(data),
        "object_id_field": data.get("objectIdField") or data.get("objectIdFieldName"),
        "field_count": len(fields_sorted),
        "field_names": [x["name"] for x in fields_sorted],
        "max_record_count": data.get("maxRecordCount"),
        "current_version": data.get("currentVersion"),
        "schema_hash": _hash_json(schema_basis),
        "spatial_extent": _extent_basis(data),
    }
    editing = data.get('editingInfo')
    if isinstance(editing, dict) and provider_edit_timestamp(editing.get('lastEditDate')) is not None:
        result['editing_info'] = {'lastEditDate': editing['lastEditDate']}
    if source.get("count"):
        result["feature_count"] = _arcgis_count_query(source["url"], "1=1", timeout, prefer_curl=bool(source.get("prefer_curl")))
    gac_settings = source.get("gac_completeness")
    legacy_mngac = source.get("mngac_completeness")
    if _gac_enabled(gac_settings) or _gac_enabled(legacy_mngac):
        modern = _gac_enabled(gac_settings)
        settings = gac_settings if modern else legacy_mngac
        if not isinstance(settings, dict):
            settings = {}
        standard_key = normalize_standard_key(settings.get("standard") if modern else "parcel")
        output_key = "gac_completeness" if modern else "mngac_completeness"
        gac_timeout = int(settings.get("timeout_seconds", max(timeout, 60)))
        try:
            if modern:
                completeness = _arcgis_gac_completeness(
                    source["url"],
                    result["field_names"],
                    result.get("object_id_field"),
                    gac_timeout,
                    standard_key=standard_key,
                    prefer_curl=bool(source.get("prefer_curl")),
                    batch_size=(
                        int(settings["batch_size"]) if "batch_size" in settings
                        else int(gac_defaults(standard_key)["routine_batch_size"])
                    ),
                    county_name_field=settings.get("county_name_field"),
                    county_code_field=settings.get("county_code_field"),
                    population_scope=settings.get("population_scope"),
                    text_population_mode=settings.get("text_population_mode"),
                )
            else:
                completeness = _arcgis_mngac_completeness(
                    source["url"],
                    result["field_names"],
                    result.get("object_id_field"),
                    gac_timeout,
                    prefer_curl=bool(source.get("prefer_curl")),
                    batch_size=int(settings.get("batch_size", 12)),
                )
            metadata_url = str(settings.get("metadata_url") or "").strip()
            if metadata_url:
                completeness["county_metadata"] = _arcgis_gac_metadata(
                    metadata_url,
                    gac_timeout,
                    standard_key=standard_key,
                    prefer_curl=bool(source.get("prefer_curl")),
                )
            if isinstance(result.get("feature_count"), int):
                grouped = int(completeness.get("record_count") or 0)
                returned = grouped + int(completeness.get("unrepresented_group_record_count") or 0)
                if returned > result["feature_count"] or (standard_key == "road" and returned != result["feature_count"]):
                    # Two requests disagree (a changing dataset or an inconsistent
                    # response): the denominators are incompatible (fourth review
                    # Q08). Every returned group counts, including null-county and
                    # non-Minnesota groups that no county represents (V08).
                    if standard_key == "road" and returned < result["feature_count"]:
                        raise RuntimeError(f"Road GAC grouped statistics count {returned} is below the layer count {result['feature_count']}")
                    raise RuntimeError(f"GAC grouped statistics count {returned} exceeds the layer count "
                                       f"{result['feature_count']}")
                completeness["source_feature_count"] = result["feature_count"]
                completeness["ungrouped_record_count"] = result["feature_count"] - grouped
            metadata = completeness.get("county_metadata") or {}
            represented = set(completeness.get("counties") or {})
            if isinstance(metadata, dict) and metadata:
                open_counties = {
                    name for name, row in metadata.items()
                    if isinstance(row, dict) and row.get("gac_open") is True
                }
                ng911_counties = {
                    name for name, row in metadata.items()
                    if isinstance(row, dict) and row.get("ng911_upload") is True
                }
                completeness["metadata_summary"] = {
                    "metadata_counties": len(metadata),
                    "ng911_participants": len(ng911_counties),
                    "gac_open_counties": len(open_counties),
                    "represented_without_gac_open": len(represented - open_counties),
                    "gac_open_without_representation": len(open_counties - represented),
                }
                if standard_key == "road":
                    closed = {name for name, row in metadata.items()
                              if isinstance(row, dict) and row.get("gac_open") is False}
                    completeness["metadata_summary"].update(
                        associated_non_opt_in_counties=len(represented & closed),
                        associated_unknown_opt_in_counties=len(represented - open_counties - closed),
                    )
            result[output_key] = completeness
            result[output_key]["observed_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        except (ProviderRateLimitError, PermanentProviderError):
            raise
        except Exception as exc:
            result["gac_check_status"] = "unsupported" if isinstance(exc, ValueError) else "error"
            result["gac_check_error"] = _safe_diagnostic(exc)
            result[output_key] = None
    if source.get("parcel_quality"):
        id_field, confidence = _parcel_id_candidate(result["field_names"])
        result["parcel_id_field"] = id_field
        result["parcel_id_confidence"] = confidence
        try:
            result["null_geometry_count"] = _arcgis_count_query(
                source["url"],
                "SHAPE IS NULL",
                timeout,
                prefer_curl=bool(source.get("prefer_curl")),
            )
        except (ProviderRateLimitError, PermanentProviderError):
            raise
        except Exception as exc:
            result["null_geometry_count"] = None
            result["null_geometry_check"] = "unsupported"
            result["null_geometry_check_error"] = _safe_diagnostic(exc)
        if id_field and confidence == "high":
            field_types = {f["name"]: f.get("type") for f in fields}
            id_failed = None
            try:
                null_count = _arcgis_count_query(source["url"], _missing_predicate(id_field, field_types.get(id_field)), timeout, prefer_curl=bool(source.get("prefer_curl")))
            except (ProviderRateLimitError, PermanentProviderError):
                raise
            except Exception as exc:
                # Optional quality metric: record it as unsupported, not as a source failure.
                null_count = None
                id_failed = _safe_diagnostic(exc)
                result["parcel_id_null_check"] = "unsupported"
                result["parcel_id_null_check_error"] = id_failed
            result["parcel_id_null_count"] = null_count
            profiles = {}
            name_role, name_field = direct_name_candidate(result["field_names"])
            site_address_field = _field_candidate(result["field_names"], ["site_address","property_address","prop_addr","site_addr","physical_address"], ["siteaddr","site_addr","propaddr","prop_addr"])
            mailing_address_field = _field_candidate(result["field_names"], ["ownraddr1","owner_address","mail_address","mail_addr","tax_add_l1"], ["ownraddr","owner_addr","mail_addr"])
            # The parcel-ID profile reuses the single count above: one query, one result.
            profiles["parcel_id"] = (
                {"field": id_field, "status": "unsupported", "error": id_failed}
                if id_failed is not None else _completeness_from_missing(_sql_identifier(id_field), result.get("feature_count"), null_count)
            )
            for label, field in ((name_role, name_field), ("site_address", site_address_field), ("mailing_address", mailing_address_field)):
                if field:
                    try:
                        profiles[label] = _field_completeness(source["url"], field, result.get("feature_count"), timeout,
                                                              prefer_curl=bool(source.get("prefer_curl")), field_type=field_types.get(field))
                    except (ProviderRateLimitError, PermanentProviderError):
                        raise
                    except Exception as exc:
                        profiles[label] = {"field": field, "status": "unsupported", "error": str(exc)[:160]}
            result["completeness_profiles"] = profiles
            if source.get("geometry_sample"):
                try:
                    result.update(_arcgis_geometry_sample(
                        source["url"], timeout,
                        sample_size=int(source.get("geometry_sample_size", 250)),
                        prefer_curl=bool(source.get("prefer_curl")),
                    ))
                except (ProviderRateLimitError, PermanentProviderError):
                    raise
                except Exception as exc:
                    result["geometry_sample_status"] = "unsupported"
                    result["geometry_sample_error"] = str(exc)[:180]
            try:
                result.update(_arcgis_duplicate_id_summary(source["url"], id_field, timeout, prefer_curl=bool(source.get("prefer_curl"))))
            except (ProviderRateLimitError, PermanentProviderError):
                raise
            except Exception as exc:
                result["duplicate_id_check"] = "unsupported"
                result["duplicate_id_check_error"] = str(exc)[:180]

    problems = []
    expected_geom = source.get("expected_geometry")
    if expected_geom and result["geometry_type"] != expected_geom:
        problems.append(f'geometry changed: expected {expected_geom}, got {result["geometry_type"]}')
    expected_wkid = source.get("expected_wkid")
    if expected_wkid and result["wkid"] not in (expected_wkid, None):
        problems.append(f'WKID changed: expected {expected_wkid}, got {result["wkid"]}')
    elif expected_wkid and result["wkid"] is None:
        # The expectation could not be evaluated; never report it as passing.
        result["quality_warnings"] = [f"WKID unavailable: expected {expected_wkid}, layer reported no spatial reference"]
    missing = sorted(set(source.get("required_fields", [])) - set(result["field_names"]))
    if missing:
        problems.append("required fields missing: " + ", ".join(missing))
    result["problems"] = problems
    return result

def _arcgis_service(source: dict, timeout: int) -> dict:
    data, meta = _json_request(_arcgis_url(source["url"]), timeout, prefer_curl=bool(source.get("prefer_curl")))
    layers = [{"id": x.get("id"), "name": x.get("name")} for x in data.get("layers", [])]
    result = {
        "http_status": meta["status"], "transport": meta.get("transport"),
        "service_name": data.get("mapName") or data.get("name"),
        "current_version": data.get("currentVersion"),
        "service_description": data.get("serviceDescription"),
        "layers": layers, "schema_hash": _hash_json(layers), "problems": [],
    }
    if source.get("discover_parcel_layer"):
        terms = [str(x).lower() for x in source.get("parcel_layer_terms", ["parcel", "tax"])]
        explicit_layer_id = source.get("parcel_layer_id")
        if explicit_layer_id is not None:
            candidates = [x for x in layers if str(x.get("id")) == str(explicit_layer_id)]
            if not candidates:
                result["problems"].append(f"configured parcel layer {explicit_layer_id} not found in service")
                return result
        else:
            candidates = [x for x in layers if any(term in str(x.get("name","")).lower() for term in terms)]
            if not candidates:
                result["problems"].append("no parcel-like layer found in service")
                return result
            if len(candidates) > 1:
                labels = ", ".join(f'{x.get("id")}:{x.get("name")}' for x in candidates)
                result["problems"].append(f"multiple parcel-like layers found; configure parcel_layer_id ({labels})")
                return result
        chosen = candidates[0]
        layer_source = dict(source)
        layer_source["url"] = _arcgis_child_url(source["url"], str(chosen["id"]))
        layer_source["count"] = True
        layer_source["parcel_quality"] = bool(source.get("parcel_quality"))
        layer_source.pop("discover_parcel_layer", None)
        layer = _arcgis_layer(layer_source, timeout)
        result.update({
            "parcel_layer_id": chosen["id"], "parcel_layer_name": chosen["name"],
            "geometry_type": layer.get("geometry_type"), "wkid": layer.get("wkid"),
            "field_count": layer.get("field_count"), "field_names": layer.get("field_names"),
            "feature_count": layer.get("feature_count"), "parcel_schema_hash": layer.get("schema_hash"),
            "parcel_id_field": layer.get("parcel_id_field"), "parcel_id_confidence": layer.get("parcel_id_confidence"),
            "parcel_id_null_count": layer.get("parcel_id_null_count"), "null_geometry_count": layer.get("null_geometry_count"),
            "duplicate_id_groups": layer.get("duplicate_id_groups"), "duplicate_id_extra_rows": layer.get("duplicate_id_extra_rows"),
            "duplicate_scan_capped": layer.get("duplicate_scan_capped"), "duplicate_id_check": layer.get("duplicate_id_check"),
            "spatial_extent": layer.get("spatial_extent"), "completeness_profiles": layer.get("completeness_profiles"),
            "geometry_sample_size": layer.get("geometry_sample_size"), "geometry_sample_empty": layer.get("geometry_sample_empty"),
            "geometry_sample_multipart": layer.get("geometry_sample_multipart"), "geometry_sample_multipart_percent": layer.get("geometry_sample_multipart_percent"),
            "geometry_sample_avg_vertices": layer.get("geometry_sample_avg_vertices"), "geometry_sample_max_vertices": layer.get("geometry_sample_max_vertices"),
            "geometry_sample_rings": layer.get("geometry_sample_rings"), "geometry_sample_status": layer.get("geometry_sample_status"),
        })
        result["problems"].extend(layer.get("problems", []))
        if layer.get("quality_warnings"):
            result["quality_warnings"] = list(layer["quality_warnings"])
        for key in ("editing_info", "gac_completeness", "mngac_completeness", "gac_check_status", "gac_check_error"):
            if key in layer:
                result[key] = layer[key]
    return result

def _arcgis_image(source: dict, timeout: int) -> dict:
    data, meta = _json_request(_arcgis_url(source["url"]), timeout, prefer_curl=bool(source.get("prefer_curl")))
    basis = {
        "service_name": data.get("name"),
        "pixelType": data.get("pixelType"),
        "pixelSizeX": data.get("pixelSizeX"),
        "pixelSizeY": data.get("pixelSizeY"),
        "bandCount": data.get("bandCount"),
        "wkid": _spatial_wkid(data),
        "capabilities": data.get("capabilities"),
    }
    return {
        "http_status": meta["status"],
        "transport": meta.get("transport"),
        **basis,
        "schema_hash": _hash_json(basis),
        "problems": [],
    }
def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]

def _capabilities_url(url: str, parameters: dict) -> str:
    parts = urllib.parse.urlsplit(url)
    overridden = {key.lower() for key in parameters}
    query = [(key, value) for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if key.lower() not in overridden]
    query.extend(parameters.items())
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path,
                                   urllib.parse.urlencode(query), ""))


_WMS_CAPABILITIES_ROOTS = frozenset({"WMS_Capabilities", "WMT_MS_Capabilities"})
_WFS_CAPABILITIES_ROOTS = frozenset({"WFS_Capabilities"})
_OGC_EXCEPTION_ROOTS = frozenset({"ServiceExceptionReport", "ExceptionReport"})


def _ogc_capabilities_root(body: bytes, service: str, accepted: frozenset[str]):
    """Parse a GetCapabilities reply, refusing OGC exception and unrelated documents.

    OGC services often return an exception document with HTTP 200. Treating
    that as an empty capabilities inventory would record a broken service as
    healthy, so it is raised as a source error with a bounded diagnostic.
    """
    root = ET.fromstring(body)
    name = _local_name(root.tag)
    if name in _OGC_EXCEPTION_ROOTS:
        messages = [(element.text or "").strip() for element in root.iter()
                    if _local_name(element.tag) in {"ServiceException", "ExceptionText"} and (element.text or "").strip()]
        codes = [element.get("exceptionCode") or element.get("code") for element in root.iter()
                 if _local_name(element.tag) in {"ServiceException", "Exception"}]
        detail = "; ".join([c for c in codes if c] + messages) or "no exception text"
        raise RuntimeError(f"{service} service exception: {_safe_diagnostic(detail, 200)}")
    if name not in accepted:
        raise RuntimeError(f"{service} GetCapabilities returned an unexpected document ({_safe_diagnostic(name, 60)})")
    return root


def _wms(source: dict, timeout: int) -> dict:
    query = {
        "service": "WMS",
        "request": "GetCapabilities",
    }
    body, meta = _request(_capabilities_url(source["url"], query), timeout, prefer_curl=bool(source.get("prefer_curl")))
    root = _ogc_capabilities_root(body, "WMS", _WMS_CAPABILITIES_ROOTS)
    # Only a Name that is a direct child of a Layer names a map layer;
    # Service/Name ("WMS") and Style/Name are not layers.
    names = sorted({
        (child.text or "").strip()
        for element in root.iter()
        if _local_name(element.tag) == "Layer"
        for child in element
        if _local_name(child.tag) == "Name" and (child.text or "").strip()
    })
    expected = source.get("expected_layers", [])
    missing = [x for x in expected if x not in names]
    problems = ["expected WMS layers missing: " + ", ".join(missing)] if missing else []
    if not names:
        problems.append("WMS capabilities list no named layers")
    return {
        "http_status": meta["status"],
        "transport": meta.get("transport"),
        "layer_count": len(names),
        "expected_layers": expected,
        "missing_layers": missing,
        "schema_hash": _hash_json(names),
        "problems": problems,
    }

def _wfs(source: dict, timeout: int) -> dict:
    query = {
        "SERVICE": "WFS",
        "VERSION": source.get("version", "1.1.0"),
        "REQUEST": "GetCapabilities",
    }
    body, meta = _request(
        _capabilities_url(source["url"], query),
        timeout,
        prefer_curl=bool(source.get("prefer_curl")),
    )
    root = _ogc_capabilities_root(body, "WFS", _WFS_CAPABILITIES_ROOTS)
    feature_types = []
    for element in root.iter():
        if _local_name(element.tag) != "FeatureType":
            continue
        for child in element:
            if _local_name(child.tag) == "Name" and (child.text or "").strip():
                feature_types.append((child.text or "").strip())
                break
    feature_types = sorted(set(feature_types))
    expected = source.get("expected_feature_types", [])
    missing = [x for x in expected if x not in feature_types]
    problems = (
        ["expected WFS feature types missing: " + ", ".join(missing)]
        if missing else []
    )
    if not feature_types:
        problems.append("WFS capabilities list no feature types")
    return {
        "http_status": meta["status"],
        "transport": meta.get("transport"),
        "feature_type_count": len(feature_types),
        "feature_types": feature_types,
        "expected_feature_types": expected,
        "missing_feature_types": missing,
        "schema_hash": _hash_json(feature_types),
        "problems": problems,
    }

_PLAIN_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


def _coerce_scalar(value):
    """Convert plain decimal strings to numbers; keep everything else as text.

    Leading-zero codes (FIPS, ZIP) stay strings, and nan/inf/1e5/"1_000"
    are never treated as numbers.
    """
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not _PLAIN_NUMBER.fullmatch(stripped):
        return value
    if "." not in stripped:
        return int(stripped) if len(stripped) <= 4000 else value  # int() refuses huge digit strings
    number = float(stripped)
    return number if math.isfinite(number) else None

def _sda_query(source: dict, timeout: int) -> dict:
    payload = {
        "query": source["query"],
        "format": source.get("format", "JSON+COLUMNNAME"),
    }
    data, meta = _post_json(source["url"], payload, timeout)
    table = data.get("Table")
    if not isinstance(table, list) or not table or not isinstance(table[0], list):
        raise RuntimeError("Soil Data Access returned no tabular result")
    columns = [str(x) for x in table[0]]
    expected = source.get("expected_columns", [])
    missing = [x for x in expected if x not in columns]
    values = {}
    if len(table) > 1 and isinstance(table[1], list):
        values = {
            columns[i]: _coerce_scalar(table[1][i])
            for i in range(min(len(columns), len(table[1])))
        }
    problems = (
        ["expected SDA columns missing: " + ", ".join(missing)]
        if missing else []
    )
    return {
        "http_status": meta["status"],
        "transport": meta.get("transport"),
        "columns": columns,
        "values": values,
        "row_count": max(0, len(table) - 1),
        "schema_hash": _hash_json(columns),
        "tracked_values": {
            key: values.get(key)
            for key in source.get("tracked_values", [])
            if key in values
        },
        "problems": problems,
    }

def _arcgis_county_catalog(source: dict, timeout: int) -> dict:
    """Query a small ArcGIS metadata layer and retain county-level catalog observations."""
    from .county_participation import SOURCE_ID, SOURCE_URL, OUT_FIELDS, FLAGS, parse_rows, secondary_fips_mismatches
    participation = source.get("id") == SOURCE_ID
    if participation and (source.get("url") != SOURCE_URL or source.get("item_metadata") is True):
        raise PermanentProviderError(200, "Participation source identity or request options invalid")
    params = {
        "where": "1=1" if participation else source.get("where", "1=1"),
        "outFields": ",".join(OUT_FIELDS if participation else source.get("out_fields") or ["countyname", "rundate", "acqdate", "data_url", "viewer_url", "gac_open_approval"]),
        "returnGeometry": "false",
        "f": "json",
    }
    url = _arcgis_child_url(source["url"], "query", params)
    data, meta = _json_request(url, timeout, prefer_curl=bool(source.get("prefer_curl")))
    if data.get("exceededTransferLimit") is True:
        # One page of a larger result is not the catalog. Fail this source
        # without a retry or more pages; the last complete catalog is kept.
        raise PermanentProviderError(200, "ArcGIS county catalog response exceeded the provider transfer limit; "
                                     "county records would be incomplete. If this layer was a small catalog before, "
                                     "the provider may have renumbered layers in this service; check the source URL's layer id")
    county_field = source.get("county_field", "countyname")
    minnesota = source.get("county_membership") == "minnesota" or source.get("id") == "mn-parcel-county-catalog"
    features = _response_features(data, "ArcGIS county catalog")
    membership_error = None
    if participation:
        try:
            records = parse_rows(features)
        except ValueError as exc:
            raise PermanentProviderError(200, str(exc)) from exc
    elif minnesota:
        records, membership_error = _minnesota_catalog_records(features, county_field)
    else:
        records = {}
        for feature in features:
            attrs = feature.get("attributes") or {}
            county = attrs.get(county_field)
            if county:
                records[str(county)] = attrs
    if membership_error:
        raise PermanentProviderError(200, membership_error)
    problems = []
    expected = source.get("expected_count")
    if expected is not None and len(records) != int(expected):
        # A catalog missing counties is not the catalog: fail this run and keep
        # the last complete county records, as for a truncated page.
        raise PermanentProviderError(200, f"ArcGIS county catalog returned {len(records)} county records; "
                                     f"expected {expected}. The last complete catalog is kept")
    stable = {name: records[name] for name in sorted(records)}
    result = {
        "http_status": meta.get("status"),
        "transport": meta.get("transport"),
        "county_record_count": len(records),
        "county_records": records,
        "schema_hash": _hash_json(sorted({k for row in records.values() for k in row.keys()})),
        "catalog_hash": _hash_json(stable),
        "problems": problems,
    }
    if participation:
        result["tracked_values"] = {f"{county}: {field}": row[field] for county, row in records.items() for field in (*FLAGS, "County_FIPS")}
        mismatches = secondary_fips_mismatches(records)
        if mismatches:
            result["quality_warnings"] = [f'{len(mismatches)} secondary county FIPS codes disagree with validated primary FIPS/name']
    if source.get("item_metadata") is True:
        # Hashes above cover only MnGeo's catalog fields; item metadata is display context.
        signal = _attach_item_metadata(records, source, timeout)
        if signal:
            result["_auxiliary_rate_limit"] = signal
    return result


def _minnesota_catalog_records(features: list[dict], county_field: str) -> tuple[dict, str | None]:
    """County rows keyed by canonical name; every Minnesota county exactly once.

    Each raw row is checked before keying, so a duplicate cannot silently
    replace an earlier row, an alias is stored under the name the dashboard
    reads, and completeness never depends on an optional ``expected_count``
    (third review T05). Returns the rows and, on any violation, the error
    that fails the source and keeps the last complete catalog.
    """
    from clearparcel.datawatch.gac_standards import minnesota_county_names
    records: dict[str, dict] = {}
    unknown, duplicates = [], []
    for feature in features:
        attrs = feature.get("attributes") or {}
        raw = attrs.get(county_field)
        canonical = canonical_minnesota_county(raw)
        if canonical is None:
            unknown.append(str(raw))
        elif canonical in records:
            duplicates.append(canonical)
        else:
            records[canonical] = {**attrs, county_field: canonical} if raw != canonical else attrs
    missing = sorted(minnesota_county_names() - set(records))
    if not (unknown or duplicates or missing):
        return records, None

    def names(values):
        return ", ".join(_safe_diagnostic(x)[:40] for x in sorted(values)[:5]) or "none"
    return records, (f"ArcGIS county catalog membership is not the Minnesota county list "
                     f"(unrecognized: {names(unknown)}; duplicated: {names(duplicates)}; missing: {len(missing)}; "
                     f"distinct counties: {len(records)}). The last complete catalog is kept")


# A county's own ArcGIS item, as linked from MnGeo's catalog (hub, opendata or
# arcgis.com dataset pages). Its metadata record carries the county's stated
# publication/content dates, which differ from MnGeo's acquisition date.
_CATALOG_URL = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
# Hub/opendata dataset pages name a layer item; generic ?id= item links may be web apps.
_CATALOG_ITEM = re.compile(r"/datasets/([0-9a-f]{32})(?:_\d+)?(?:[/?&#]|$)", re.IGNORECASE)
ITEM_METADATA_URL = "https://www.arcgis.com/sharing/rest/content/items/{}/info/metadata/metadata.xml"
_ITEM_METADATA_TEXT = 80


def catalog_item_id(value: object) -> str | None:
    """The ArcGIS item id behind a catalog data_url, only for arcgis.com hosts."""
    if not isinstance(value, str):
        return None
    for match in _CATALOG_URL.finditer(value):
        url = match.group(0)
        host = _hostname(url)
        if not host or not (host == "arcgis.com" or host.endswith(".arcgis.com")):
            continue
        item = _CATALOG_ITEM.search(urllib.parse.urlsplit(url)._replace(fragment="").geturl())
        if item:
            return item.group(1).lower()
    return None


def _metadata_day(value: object) -> str | None:
    """YYYY-MM-DD from FGDC (YYYYMMDD) or ISO/ArcGIS (YYYY-MM-DD[Thh:mm:ss]) dates."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", text) or re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[T ][0-9:.]+(?:Z|[+-]\d{2}:?\d{2})?)?", text)
    if not match:
        return None
    try:
        return dt.date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
    except ValueError:
        return None


def _refuse_dtd(*_args):
    raise ValueError("metadata XML declares a DTD or entity")


def item_metadata_dates(body: bytes) -> dict:
    """Publication, content and metadata dates from an FGDC, ArcGIS or ISO metadata record."""
    # Refuse any DTD or entity declaration at the parser level, whatever the
    # encoding or position, before building a tree.
    scan = xml.parsers.expat.ParserCreate()
    scan.StartDoctypeDeclHandler = _refuse_dtd
    scan.EntityDeclHandler = _refuse_dtd
    scan.UnparsedEntityDeclHandler = _refuse_dtd
    scan.Parse(body, True)
    root = ET.fromstring(body)

    def first(*paths):
        for path in paths:
            nodes = [root]
            for name in path:
                nodes = [child for node in nodes for child in node.iter() if _local_name(child.tag).lower() == name]
                if not nodes:
                    break
            for node in nodes:
                text = "".join(node.itertext()).strip()
                if text:
                    return text
        return None

    found = {
        "publication_date": _metadata_day(first(("idinfo", "citation", "citeinfo", "pubdate"),
                                                ("dataidinfo", "idcitation", "date", "pubdate"))),
        "revision_date": _metadata_day(first(("dataidinfo", "idcitation", "date", "revisedate"))),
        "content_date": _metadata_day(first(("idinfo", "timeperd", "timeinfo", "sngdate", "caldate"),
                                            ("idinfo", "timeperd", "timeinfo", "rngdates", "enddate"))),
        "metadata_date": _metadata_day(first(("metainfo", "metd"), ("mddatest",), ("esri", "moddate"),
                                             ("datestamp",))),
    }
    current = first(("idinfo", "timeperd", "current"))
    update = first(("idinfo", "status", "update"), ("resmaint", "maintfreq", "maintfreqcd"))
    if current:
        found["currentness_reference"] = " ".join(current.split())[:_ITEM_METADATA_TEXT]
    if update:
        found["update_frequency"] = " ".join(update.split())[:_ITEM_METADATA_TEXT]
    return {key: value for key, value in found.items() if value}


def _attach_item_metadata(records: dict, source: dict, timeout: int) -> dict | None:
    """Bounded, read-only metadata reads for catalog counties hosted as ArcGIS items.

    Returns a rate-limit signal when the metadata host answered HTTP 429; the
    caller persists that host's backoff while keeping the catalog observation.
    """
    limit = max(0, min(int(source.get("item_metadata_max_items", 100)), 200))
    budget = max(1.0, min(float(source.get("item_metadata_budget_seconds", 90)), 300.0))
    per_request = max(1, min(int(source.get("item_metadata_timeout_seconds", 10)), int(timeout)))
    metadata_host = _hostname(ITEM_METADATA_URL)
    started = time.monotonic()
    fetched: dict[str, dict] = {}
    signal = None
    held = _held_county_slugs()
    for county in sorted(records):
        record = records[county]
        item = catalog_item_id(record.get("data_url"))
        if not item:
            continue
        canonical = canonical_minnesota_county(county) or county
        if _county_slug(canonical) in held:
            # Hold-for-terms counties get no unattended county-direct reads (AGENTS.md).
            # Item metadata on ArcGIS Online is not a county-server query, so the
            # permission and stop gates do not apply here.
            record["item_metadata"] = {"item_id": item, "status": "held"}
            continue
        if item not in fetched:
            if signal or metadata_host in _RUN_BLOCKED_HOSTS.get(()):
                entry = {"status": "deferred"}  # The metadata host asked us to back off.
            elif len(fetched) >= limit or time.monotonic() - started > budget:
                entry = {"status": "skipped"}
            else:
                try:
                    body, _ = _request(ITEM_METADATA_URL.format(item), per_request)
                    entry = {"status": "ok", **item_metadata_dates(body)}
                except ProviderRateLimitError as exc:
                    # Stop contacting the host; the caller persists its backoff.
                    signal = {"host": exc.host or metadata_host, "retry_after": exc.retry_after}
                    _block_hosts({signal["host"]})
                    entry = {"status": "deferred"}
                except Exception:  # noqa: BLE001 - optional display context, never a source failure
                    entry = {"status": "unavailable"}
            fetched[item] = {"item_id": item, "observed_at": dt.datetime.now(dt.timezone.utc).isoformat(), **entry}
        record["item_metadata"] = dict(fetched[item])
    return signal


def _adapter_name(source: dict) -> str:
    """Return the canonical adapter name while preserving v0.1 kind compatibility."""
    raw = source.get("adapter") or source.get("kind")
    if not raw:
        raise ValueError("Source must define 'adapter' (preferred) or legacy 'kind'")
    aliases = {
        "arcgis-feature-layer": "arcgis_layer",
        "arcgis-feature-service": "arcgis_layer",
        "arcgis-map-service": "arcgis_service",
        "arcgis-image-service": "arcgis_image",
        "soil-data-access": "sda_query",
        "http-file": "http_file",
    }
    return aliases.get(str(raw).strip().lower(), str(raw).strip().lower().replace("-", "_"))


def _observation_fingerprint(details: dict) -> str:
    """Fingerprint stable observations, excluding transport/timing/error chatter."""
    volatile = {
        "http_status", "transport", "problems", "elapsed_ms", "attempts",
        "checked_at", "changes", "error", "observation_fingerprint",
        "gac_check_status", "gac_check_error",
        # Optional-metric diagnostics can flap without any dataset change.
        "null_geometry_check_error", "parcel_id_null_check_error",
    }
    stable = {k: v for k, v in details.items() if k not in volatile}
    # County item metadata is display context read separately from MnGeo's
    # catalog; a transient metadata read must not register as a catalog change.
    if isinstance(stable.get("county_records"), dict):
        stable["county_records"] = {
            county: ({k: v for k, v in row.items() if k != "item_metadata"} if isinstance(row, dict) else row)
            for county, row in stable["county_records"].items()}
    # Nested metric blocks (e.g. gac_completeness) carry their own observation
    # time; it changes every run and must not register as a dataset change.
    for key, value in list(stable.items()):
        if isinstance(value, dict) and "observed_at" in value:
            stable[key] = {k: v for k, v in value.items() if k != "observed_at"}
    return _hash_json(stable)


def _record_rate_limit(rate_limits: dict, host, retry_after, source_id, default_backoff: int) -> None:
    """Persist a per-host HTTP 429 backoff and block the host for the rest of the run."""
    if host:
        observed = dt.datetime.now(dt.timezone.utc)
        wait = _retry_after_seconds(retry_after, observed, default_backoff)
        rate_limits[host] = {"not_before": (observed + dt.timedelta(seconds=wait)).isoformat(),
                             "recorded_at": observed.isoformat(), "source_id": source_id}
        if wait > _RATE_LIMIT_REVIEW_SECONDS:
            rate_limits[host]["operator_review"] = True
        if wait >= _RATE_LIMIT_MAX_SECONDS:
            rate_limits[host]["hold_until_cleared"] = True
    _block_hosts(rate_limits)


class RateLimitPersistenceError(RuntimeError):
    """A provider backoff could not be saved; the run stops instead of polling on."""


def _checkpoint_rate_limits(state_path: Path, previous_state: dict, rate_limits: dict) -> None:
    """Save a 429 backoff as soon as it is signaled, before any other source runs.

    The checkpoint is the previous saved state plus the current backoffs, so a
    run that later fails or is killed still leaves the embargo on disk for the
    next invocation. Observations from this run are saved only at the end.
    """
    checkpoint = {key: value for key, value in previous_state.items() if key != "_state_recovered_from_backup"}
    checkpoint.setdefault("schema_version", 1)
    checkpoint.setdefault("sources", {})
    checkpoint["rate_limits"] = rate_limits
    try:
        _save_json(state_path, checkpoint)
    except (OSError, TypeError, ValueError) as exc:
        # Fail closed: without a durable backoff, the next run could poll the host again.
        raise RateLimitPersistenceError(
            f"could not persist a provider 429 backoff to {state_path}; stopping this run") from exc
    sink = _RATE_LIMIT_SINK.get()
    if sink is not None:
        try:
            sink(dict(rate_limits))
        except Exception as exc:  # noqa: BLE001 - fail closed on any sink failure
            raise RateLimitPersistenceError(
                "could not persist a provider 429 backoff to the shared embargo; stopping this run") from exc


_RETAINABLE = frozenset({"unavailable", "deferred", "skipped"})  # never "held"
_RETAIN_FOR = dt.timedelta(days=30)


def _recent(value) -> bool:
    try:
        moment = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return False
    return moment.tzinfo is not None and dt.datetime.now(dt.timezone.utc) - moment <= _RETAIN_FOR


def _retain_item_metadata(details: dict, previous: dict | None) -> None:
    """Keep the last good county metadata dates when this run's read did not succeed."""
    old = (previous or {}).get("county_records") if isinstance(previous, dict) else None
    new = details.get("county_records")
    if not isinstance(old, dict) or not isinstance(new, dict):
        return
    for county, record in new.items():
        current = record.get("item_metadata") if isinstance(record, dict) else None
        prior = (old.get(county) or {}).get("item_metadata") if isinstance(old.get(county), dict) else None
        if (isinstance(current, dict) and current.get("status") in _RETAINABLE and isinstance(prior, dict)
                and prior.get("status") == "ok" and prior.get("item_id") == current.get("item_id")
                and _recent(prior.get("observed_at"))):
            record["item_metadata"] = {**{k: v for k, v in prior.items() if k != "latest_attempt"},
                                       "retained": True, "latest_attempt": current.get("status")}


def _source_check(source: dict, timeout: int) -> dict:
    token = _PUBLIC_SOURCE_REQUESTS.set(bool(source.get("_county_monitoring_revision")))
    try:
        return _dispatch_source_check(source, timeout)
    finally:
        _PUBLIC_SOURCE_REQUESTS.reset(token)


def _dispatch_source_check(source: dict, timeout: int) -> dict:
    kind = _adapter_name(source)
    if kind == "arcgis_county_catalog":
        return _arcgis_county_catalog(source, timeout)
    if kind == "arcgis_layer":
        return _arcgis_layer(source, timeout)
    if kind == "arcgis_service":
        return _arcgis_service(source, timeout)
    if kind == "arcgis_image":
        return _arcgis_image(source, timeout)
    if kind == "wms":
        return _wms(source, timeout)
    if kind == "wfs":
        return _wfs(source, timeout)
    if kind == "sda_query":
        return _sda_query(source, timeout)
    if kind == "http_file":
        return _http_file(source, timeout)
    raise ValueError(f"Unsupported source adapter: {kind}")
# Observation fields change detection compares. A failed check keeps them in
# ``comparison_baseline`` so a change made during an outage is still detected.
_BASELINE_KEYS = ("schema_hash", "parcel_schema_hash", "parcel_layer_id", "feature_count", "tracked_values",
                  "spatial_extent", "observation_fingerprint")


# Which baseline field each change type compares.
_CHANGE_BASELINE_KEY = {"schema": "schema_hash", "parcel_schema": "parcel_schema_hash",
                        "parcel_layer": "parcel_layer_id", "feature_count": "feature_count",
                        "tracked_value": "tracked_values", "spatial_extent": "spatial_extent",
                        "spatial_reference": "spatial_extent",
                        "observation": "observation_fingerprint"}


def _is_observation(record: object) -> bool:
    # A 429 record carries the previous observation's fields for display, but
    # it observed nothing itself; its comparison_baseline holds the real times.
    return (isinstance(record, dict) and record.get("rate_limited") is not True
            and any(key in record for key in _BASELINE_KEYS))


# Baseline fields whose explicit null means "not measured": a layer response
# without a usable extent must not discard the last valid bounds (fourth review Q09).
_NULL_IS_UNMEASURED = frozenset({"spatial_extent"})


def _measured(record: dict, key: str) -> bool:
    return key in record and not (key in _NULL_IS_UNMEASURED and record[key] is None)


def _comparison_baseline(previous: object) -> dict | None:
    """The last usable value of each compared field behind ``previous``.

    A partial observation (for example a service listing whose parcel layer
    could not be read) replaces only the fields it measured; the others keep
    their last valid value and when it was observed (``field_observed_at``).
    """
    if not isinstance(previous, dict):
        return None
    carried = previous.get("comparison_baseline")
    carried = dict(carried) if isinstance(carried, dict) else None
    if not _is_observation(previous):
        # A failed check observed nothing: keep whatever baseline it carried.
        return carried
    baseline = carried or {}
    times = dict(baseline.get("field_observed_at") or {})
    for key in _BASELINE_KEYS:
        if key in baseline and key not in times:
            times[key] = baseline.get("observed_at")
    carried_tracked = baseline.get("tracked_values") if isinstance(baseline.get("tracked_values"), dict) else {}
    for key in _BASELINE_KEYS:
        if _measured(previous, key):
            baseline[key] = previous[key]
            times[key] = previous.get("checked_at")
    previous_tracked = previous.get("tracked_values")
    if isinstance(previous_tracked, dict):
        # Tracked values are compared key by key: a key this observation could
        # not measure keeps its last value and time (third review T07).
        for name in carried_tracked:
            times.setdefault(_tracked_time_key(name), times.get("tracked_values"))
        for name in previous_tracked:
            times[_tracked_time_key(name)] = previous.get("checked_at")
        baseline["tracked_values"] = {**carried_tracked, **previous_tracked}
    baseline["observed_at"] = previous.get("checked_at")
    baseline["field_observed_at"] = times
    return baseline


def _carried_baseline(baseline: dict | None, details: dict) -> dict | None:
    """Baseline fields this observation did not measure, kept for the next check."""
    if not baseline:
        return None
    times = baseline.get("field_observed_at") or {}
    kept = {key: baseline[key] for key in _BASELINE_KEYS if key in baseline and not _measured(details, key)}
    tracked_times = {}
    if isinstance(baseline.get("tracked_values"), dict) and isinstance(details.get("tracked_values"), dict):
        unmeasured = {name: value for name, value in baseline["tracked_values"].items()
                      if name not in details["tracked_values"]}
        if unmeasured:
            kept["tracked_values"] = unmeasured
            tracked_times = {_tracked_time_key(name): times.get(_tracked_time_key(name),
                                                                times.get("tracked_values", baseline.get("observed_at")))
                             for name in unmeasured}
    if not kept:
        return None
    kept["field_observed_at"] = {key: times.get(key, baseline.get("observed_at")) for key in kept} | tracked_times
    kept["observed_at"] = baseline.get("observed_at")
    return kept


def _tracked_time_key(name: object) -> str:
    return f"tracked_values.{name}"


def _compare(previous: dict | None, current: dict, source: dict | None = None) -> list[dict]:
    changes = []
    if not previous:
        return changes
    source = source or {}
    thresholds = source.get("thresholds") or {}

    if previous.get("schema_hash") and current.get("schema_hash") != previous.get("schema_hash"):
        changes.append({
            "severity": thresholds.get("schema_change_severity", "warn"),
            "type": "schema",
            "message": "schema/capability fingerprint changed",
            "previous": previous.get("schema_hash"),
            "current": current.get("schema_hash"),
        })

    # A service check fingerprints only its layer listing; the selected parcel
    # sublayer keeps its own schema hash.
    # Only a check that read the parcel layer measured its schema: a listing
    # without a selectable layer carries no new evidence (third review T07).
    if (previous.get("parcel_schema_hash") and "parcel_schema_hash" in current
            and current.get("parcel_schema_hash") != previous.get("parcel_schema_hash")):
        layer_note = ("" if current.get("parcel_layer_id") == previous.get("parcel_layer_id")
                      else f" (layer {previous.get('parcel_layer_id')} -> {current.get('parcel_layer_id')})")
        changes.append({
            "severity": thresholds.get("schema_change_severity", "warn"),
            "type": "parcel_schema",
            "message": "parcel layer schema fingerprint changed" + layer_note,
            "previous": previous.get("parcel_schema_hash"),
            "current": current.get("parcel_schema_hash"),
        })

    if "feature_count" in current and previous.get("feature_count") is not None:
        previous_count = previous.get("feature_count")
        current_count = current.get("feature_count")
        if current_count != previous_count:
            delta = current_count - previous_count
            delta_percent = None
            if previous_count:
                delta_percent = (delta / previous_count) * 100.0
            warn_percent = thresholds.get("feature_count_change_percent")
            severity = "info"
            if (
                warn_percent is not None
                and delta_percent is not None
                and abs(delta_percent) >= float(warn_percent)
            ):
                severity = "warn"
            changes.append({
                "severity": severity,
                "type": "feature_count",
                "message": (
                    f"feature count changed {previous_count} -> {current_count} "
                    f"({delta:+d}{'' if delta_percent is None else f', {delta_percent:+.2f}%'})"
                ),
                "previous": previous_count,
                "current": current_count,
                "delta": delta,
                "delta_percent": delta_percent,
            })

    previous_values = previous.get("tracked_values", {}) or {}
    current_values = current.get("tracked_values", {}) or {}
    for key, value in current_values.items():
        if key in previous_values and previous_values[key] != value:
            changes.append({
                "severity": "info",
                "type": "tracked_value",
                "key": key,
                "message": f'{key} changed {previous_values[key]} -> {value}',
                "previous": previous_values[key],
                "current": value,
            })

    extent_delta = _extent_change(previous.get("spatial_extent"), current.get("spatial_extent"))
    extent_limit = thresholds.get("extent_shift_percent")
    extent_limit = 0.5 if extent_limit is None else float(extent_limit)
    if extent_delta and extent_delta.get("incomparable"):
        changes.append({
            "severity": "info",
            "type": "spatial_reference",
            "message": (f"published extent spatial reference changed {extent_delta['previous_wkid']} -> "
                        f"{extent_delta['current_wkid']}; extents not compared"),
            "previous": extent_delta["previous_wkid"],
            "current": extent_delta["current_wkid"],
        })
    elif extent_delta and extent_delta["max_extent_shift_percent"] > extent_limit:
        changes.append({
            "severity": thresholds.get("extent_change_severity", "info"),
            "type": "spatial_extent",
            "message": f"published spatial extent shifted by up to {extent_delta['max_extent_shift_percent']:.3f}% of prior extent",
            **extent_delta,
        })

    previous_fingerprint = previous.get("observation_fingerprint")
    current_fingerprint = current.get("observation_fingerprint")
    if previous_fingerprint and current_fingerprint and previous_fingerprint != current_fingerprint:
        if not changes:
            changes.append({
                "severity": "info",
                "type": "observation",
                "message": "observed dataset/service fingerprint changed",
                "previous": previous_fingerprint,
                "current": current_fingerprint,
            })
    return changes

def _build_alerts(
    previous_sources: dict,
    current_sources: dict,
    checked_ids: set[str],
    now: str,
) -> tuple[list[dict], list[dict]]:
    active = []
    events = []
    for sid, current in current_sources.items():
        status = current.get("status", "unknown")
        if status == "error":
            message = _safe_diagnostic(current.get("error") or "; ".join(str(x) for x in current.get("problems", [])) or "source check failed")
            active.append({
                "severity": "error",
                "source": sid,
                "name": current.get("name"),
                "type": "source_error",
                "message": message,
                "checked_at": current.get("checked_at", now),
            })
        elif status == "warn":
            warning_changes = [
                change for change in current.get("changes", [])
                if change.get("severity") == "warn"
            ]
            message = _safe_diagnostic(
                "; ".join(str(change.get("message", "source warning")) for change in warning_changes)
                or "; ".join(str(x) for x in current.get("quality_warnings") or [])
                or "; ".join(str(x) for x in current.get("problems", []))
                or (_DEFERRED_MESSAGE if current.get("deferred") else "")
                or "source warning"
            )
            active.append({
                "severity": "warn",
                "source": sid,
                "name": current.get("name"),
                "type": "source_warning",
                "message": message,
                "checked_at": current.get("checked_at") or now,
            })

        if sid not in checked_ids:
            continue
        previous = previous_sources.get(sid, {})
        if previous.get("status") in ("warn", "error") and status == "ok":
            events.append({
                "severity": "info",
                "source": sid,
                "name": current.get("name"),
                "type": "recovered",
                "message": _safe_diagnostic(f"source recovered from {previous.get('status')} to ok"),
                "checked_at": now,
            })
        for change in current.get("changes", []):
            if change.get("severity") == "info":
                events.append({
                    "severity": "info",
                    "source": sid,
                    "name": current.get("name"),
                    "type": change.get("type", "change"),
                    "message": _safe_diagnostic(change.get("message", "source value changed")),
                    "checked_at": now,
                })
    return active, events

def _write_alert_text(path: Path, document: dict) -> None:
    lines = [
        f"{PRODUCT_NAME} Alerts - {document.get('generated_at')}",
        f"Active alerts: {len(document.get('active', []))}",
        "",
    ]
    if not document.get("active"):
        lines.append("No active GIS data-source alerts.")
    else:
        for alert in document["active"]:
            lines.append(
                f"[{_safe_diagnostic(alert.get('severity', 'info')).upper()}] "
                f"{_safe_diagnostic(alert.get('name') or alert.get('source'))}: {_safe_diagnostic(alert.get('message'))}"
            )
    if document.get("events"):
        lines.extend(["", "Recent informational events:"])
        for event in document["events"]:
            lines.append(
                f"[INFO] {_safe_diagnostic(event.get('name') or event.get('source'))}: {_safe_diagnostic(event.get('message'))}"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

_DEFERRED_MESSAGE = "provider requested backoff (HTTP 429); not polled this run"
_RATE_LIMITED_MESSAGE = "provider rate limit (HTTP 429); backoff recorded"
_OBSERVATION_CARRY_EXCLUDE = {"error", "changes", "deferred", "problems", "status", "checked_at", "elapsed_ms",
                              "attempts", "provenance", "gac_check_status", "gac_check_error"}


def _deferred_record(source: dict, previous: dict | None, now: str) -> dict:
    """Record a source skipped because its host is under an HTTP 429 backoff.

    The previous observation is retained, including its checked_at and
    provenance, so provider-check freshness does not advance without a check.
    """
    previous = previous if isinstance(previous, dict) else {}
    record = {k: v for k, v in previous.items() if k not in {"error", "changes", "deferred", "problems"}}
    record.update({
        "id": source["id"],
        "name": source["name"],
        "provider": source.get("provider"),
        "category": source.get("category"),
        "county_slug": source.get("county_slug"),
        "kind": source.get("kind") or _adapter_name(source),
        "adapter": _adapter_name(source),
        "url": source["url"],
        # Never report healthier than the last real observation.
        "status": "error" if previous.get("status") == "error" else "warn",
        "checked_at": previous.get("checked_at"),
        "elapsed_ms": 0,
        "attempts": 0,
        # Timing and host stay in private worker state (rate_limits), not in
        # records that flow into worker reports and the shared aggregate.
        "deferred": {"reason": "provider-rate-limit"},
        # Keep the original failure reason visible while an error is deferred.
        "error": (previous.get("error") or _DEFERRED_MESSAGE) if previous.get("status") == "error" else _DEFERRED_MESSAGE,
        "changes": [],
    })
    return record


class WatchtowerRunLockedError(RuntimeError):
    pass


# How long a new run waits for the run lock before reporting contention.
# Windows releases a killed process's byte-range lock asynchronously, so a
# restart right after the owner exits can briefly find it still held (review
# finding 07). A live owner still holds the lock past this wait, so exclusion
# is unchanged; only a lock that frees up within the bound is acquired.
_RUN_LOCK_WAIT_SECONDS = 5.0


def _acquire_run_lock(state_path: Path, stale_seconds: int = 7200, *,
                      wait_seconds: float | None = None) -> FileLock:
    # Retain the configuration argument for compatibility; age never transfers
    # ownership. The OS releases the lock when the owning process exits.
    lock = state_path.with_suffix(state_path.suffix + ".lock")
    wait = _RUN_LOCK_WAIT_SECONDS if wait_seconds is None else wait_seconds
    try:
        return FileLock(lock, timeout=max(0.0, float(wait))).acquire()
    except TimeoutError as exc:
        raise WatchtowerRunLockedError(f"another Watchtower check is already running: {lock}") from exc


def _release_run_lock(lock: FileLock | None) -> None:
    if lock is not None:
        lock.close()


def _check_sources_unlocked(
    config: dict,
    *,
    source_filter: str | None = None,
    save: bool = True,
    execution_profile: str | None = None,
) -> dict:
    timeout = int(config.get("timeout_seconds", 20))
    run_started_perf = time.perf_counter()
    run_started_cpu = time.process_time()
    tracemalloc.start()
    state_path = Path(config["state_file"])
    previous_state = load_state(state_path)
    previous_sources = previous_state.get("sources", {})
    for previous in previous_sources.values():
        if previous.get("monitoring_review"):
            registry_revision = config.get("_county_monitoring_counties", {}).get(previous.get("county_slug"))
            if registry_revision is None or registry_revision < previous.get("county_monitoring_revision", 0):
                # An absent/rolled-back registry is not an administrator's
                # removal. Refuse a fleet report that could retire those rows.
                raise ValueError("county monitoring registry is missing or older than the saved enrollment")
    run_started = dt.datetime.now(dt.timezone.utc)
    now = run_started.isoformat()
    records = {}
    skipped_sources = {}
    filtered = source_filter.lower() if source_filter else None
    execution_profile = _resolve_execution_profile(execution_profile)
    # Per-host HTTP 429 backoffs persist across runs; expired entries drop out.
    rate_limits = _active_rate_limits(previous_state.get("rate_limits"), run_started)
    default_backoff = int(config.get("rate_limit_default_backoff_seconds", _RATE_LIMIT_DEFAULT_SECONDS))
    _block_hosts(rate_limits)
    from clearparcel.datawatch.parcel_access import CountyPermission
    permissions = _permissions_by_slug()

    for source in config.get("sources", []):
        if filtered and filtered not in source["id"].lower() and filtered not in str(source.get("name") or "").lower():
            continue
        skip_reason = _profile_skip_reason(source, execution_profile) or _permission_skip_reason(source, permissions)
        if skip_reason:
            skipped_sources[str(source.get("id") or "<missing-id>")] = skip_reason
            continue
        slug = str(source.get("county_slug") or "").strip().lower()
        source_to_check = CountyPermission.constrain(source, permissions.get(slug) if slug else None)
        hosts = _source_hosts(source)
        if any(host in rate_limits for host in hosts):
            # A provider asked us to back off: make no request to that host.
            records[source["id"]] = _deferred_record(source, previous_sources.get(source["id"]), now)
            if review := CountyPermission.public_review(source):
                records[source["id"]]["monitoring_review"] = review
                records[source["id"]]["county_monitoring_revision"] = source["_county_monitoring_revision"]
            continue
        rate_limited = False
        started = dt.datetime.now(dt.timezone.utc)
        # When this source's check began; long runs no longer stamp every source with the run start.
        source_checked_at = started.isoformat()
        source_timeout = int(source.get("timeout_seconds", timeout))
        retries = int(source.get("retries", config.get("retries", 1)))
        details = None
        last_error = None
        attempts = 0
        for attempt in range(retries + 1):
            attempts = attempt + 1
            try:
                details = _source_check(source_to_check, source_timeout)
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                if isinstance(exc, ProviderRateLimitError):
                    # Treat 429 as a stop signal for the whole host, for this
                    # run and (persisted) for later runs until Retry-After.
                    _record_rate_limit(rate_limits, exc.host or (hosts[0] if hosts else None),
                                       exc.retry_after, source["id"], default_backoff)
                    if save:
                        _checkpoint_rate_limits(state_path, previous_state, rate_limits)
                    rate_limited = True
                    break
                if isinstance(exc, PermanentProviderError):
                    break
                if attempt < retries:
                    time.sleep(float(config.get("retry_delay_seconds", 1)))

        elapsed_ms = int((dt.datetime.now(dt.timezone.utc) - started).total_seconds() * 1000)
        if details is not None and isinstance(details.get("_auxiliary_rate_limit"), dict):
            # An optional auxiliary host (e.g. item metadata) asked us to stop; the
            # source's own observation stands and that host's backoff is persisted.
            signal = details.pop("_auxiliary_rate_limit")
            _record_rate_limit(rate_limits, signal.get("host"), signal.get("retry_after"), source["id"], default_backoff)
            if save:
                _checkpoint_rate_limits(state_path, previous_state, rate_limits)
        if details is not None and source["id"] == "mn-parcel-county-catalog":
            try:
                _retain_item_metadata(details, previous_sources.get(source["id"]))
            except Exception:  # noqa: BLE001 - display-only carry-forward never fails a source
                pass
        if details is not None:
            try:
                if details.get("gac_check_status"):
                    previous = previous_sources.get(source["id"], {})
                    for quality_key in ("gac_completeness", "mngac_completeness"):
                        if quality_key in details and isinstance(previous.get(quality_key), dict):
                            details[quality_key] = previous[quality_key]
                details["observation_fingerprint"] = _observation_fingerprint(details)
                if source["id"] in {"mn-parcel-county-catalog", "mn-county-data-participation"} and isinstance(details.get("county_records"), dict):
                    details["catalog_observed_at"] = source_checked_at
                    details["catalog_retained"] = False
                    details["catalog_time_inferred"] = False
                previous_observation = previous_sources.get(source["id"])
                baseline = _comparison_baseline(previous_observation)
                changes = _compare(baseline, details, source)
                if baseline is not None:
                    # A value compared across failed or partial checks names the
                    # observation it came from, field by field.
                    immediate = (previous_observation.get("checked_at")
                                 if _is_observation(previous_observation) else None)
                    times = baseline.get("field_observed_at") or {}
                    for change in changes:
                        key = _CHANGE_BASELINE_KEY.get(change.get("type"))
                        if change.get("type") == "tracked_value":
                            key = _tracked_time_key(change.get("key")) if _tracked_time_key(change.get("key")) in times else key
                        observed = times.get(key, baseline.get("observed_at"))
                        if observed != immediate:
                            change["previous_observed_at"] = observed
                carried_baseline = _carried_baseline(baseline, details)
                problems = list(details.get("problems", []))
                # A change configured as an error fails the source, its alert and the exit code.
                problems += [change["message"] for change in changes if change.get("severity") == "error"]
                gac_failures = ([details.get("gac_check_error") or "configured GAC quality check failed"]
                                if details.get("gac_check_status") in {"error", "unsupported"} else [])
                quality_warnings = [str(x) for x in details.get("quality_warnings") or []]
                status = "error" if problems else ("warn" if gac_failures or quality_warnings
                                                   or any(x["severity"] == "warn" for x in changes) else "ok")
                records[source["id"]] = {
                    "id": source["id"],
                    "name": source["name"],
                    "provider": source.get("provider"),
                    "category": source.get("category"),
                    "county_slug": source.get("county_slug"),
                    "kind": source.get("kind") or _adapter_name(source),
                    "adapter": _adapter_name(source),
                    "url": source["url"],
                    "provenance": {
                        "source_url": source["url"],
                        "adapter": _adapter_name(source),
                        "observed_at": source_checked_at,
                        "publisher_modified": details.get("last_modified") or details.get("modified") or details.get("editing_info"),
                    },
                    "status": status,
                    "checked_at": source_checked_at,
                    "elapsed_ms": elapsed_ms,
                    "attempts": attempts,
                    **details,
                    "changes": changes,
                }
                if carried_baseline:
                    records[source["id"]]["comparison_baseline"] = carried_baseline
                if problems or gac_failures:
                    records[source["id"]]["problems"] = problems + gac_failures
            except Exception as exc:
                # Malformed provider-derived values must fail only this source;
                # they must never abort later sources or fleet publication.
                last_error = exc
                details = None
        if details is None:
            records[source["id"]] = {
                "id": source["id"],
                "name": source["name"],
                "provider": source.get("provider"),
                "category": source.get("category"),
                "county_slug": source.get("county_slug"),
                "kind": source.get("kind") or _adapter_name(source),
                "adapter": _adapter_name(source),
                "url": source["url"],
                "provenance": {
                    "source_url": source["url"],
                    "adapter": _adapter_name(source),
                    "observed_at": source_checked_at,
                    "publisher_modified": None,
                },
                "status": "error",
                "checked_at": source_checked_at,
                "elapsed_ms": elapsed_ms,
                "attempts": attempts,
                "error": _safe_diagnostic(f"{type(last_error).__name__}: {last_error}"),
                "changes": [],
            }
            baseline = _comparison_baseline(previous_sources.get(source["id"]))
            if baseline is not None:
                records[source["id"]]["comparison_baseline"] = baseline
            quality_key = "gac_completeness" if _gac_enabled(source.get("gac_completeness")) else (
                "mngac_completeness" if _gac_enabled(source.get("mngac_completeness")) else None
            )
            if source["id"] in {"mn-parcel-county-catalog", "mn-county-data-participation"}:
                previous_catalog = previous_sources.get(source["id"], {})
                if isinstance(previous_catalog.get("county_records"), dict):
                    records[source["id"]]["county_records"] = previous_catalog["county_records"]
                    records[source["id"]]["catalog_retained"] = True
                    observed = previous_catalog.get("catalog_observed_at")
                    inferred = previous_catalog.get("catalog_time_inferred") is True
                    if not observed:
                        observed = previous_catalog.get("last_success_at") or (
                            previous_catalog.get("checked_at") if previous_catalog.get("status") == "ok" else None
                        )
                        inferred = bool(observed)
                    if observed:
                        records[source["id"]]["catalog_observed_at"] = observed
                    records[source["id"]]["catalog_time_inferred"] = inferred
            if quality_key:
                previous_quality = previous_sources.get(source["id"], {}).get(quality_key)
                if isinstance(previous_quality, dict):
                    records[source["id"]][quality_key] = previous_quality
                records[source["id"]]["gac_check_status"] = "error"
                records[source["id"]]["gac_check_error"] = records[source["id"]]["error"]
        if rate_limited:
            # Keep the last good observation so change detection survives the backoff.
            previous_observation = previous_sources.get(source["id"])
            if isinstance(previous_observation, dict):
                carried = {k: v for k, v in previous_observation.items() if k not in _OBSERVATION_CARRY_EXCLUDE}
                records[source["id"]] = {**carried, **records[source["id"]]}
            records[source["id"]]["rate_limited"] = True
            # Fixed text: the raw Retry-After value is backoff timing and stays private.
            records[source["id"]]["error"] = _RATE_LIMITED_MESSAGE
            if "gac_check_error" in records[source["id"]]:
                records[source["id"]]["gac_check_error"] = _RATE_LIMITED_MESSAGE
        if review := CountyPermission.public_review(source):
            records[source["id"]]["monitoring_review"] = review
            records[source["id"]]["county_monitoring_revision"] = source["_county_monitoring_revision"]
    if not filtered and execution_profile:
        configured_ids = {source.get("id") for source in config.get("sources", []) if isinstance(source, dict)}
        for source_id, previous in previous_sources.items():
            registry_revision = config.get("_county_monitoring_counties", {}).get(previous.get("county_slug"))
            if (previous.get("monitoring_review") and source_id not in configured_ids
                    and registry_revision is not None
                    and registry_revision >= previous.get("county_monitoring_revision", 0)):
                # The county editor removed or reassigned this private registry
                # entry. Tell the worker aggregate this specific retirement was intentional.
                skipped_sources.setdefault(source_id, "disabled")
    counts = {
        status: sum(1 for x in records.values() if x["status"] == status)
        for status in ("ok", "warn", "error")
    }
    active_alerts, events = _build_alerts(
        previous_sources,
        records,
        set(records),
        now,
    )
    run_wall_ms = int((time.perf_counter() - run_started_perf) * 1000)
    run_cpu_ms = int((time.process_time() - run_started_cpu) * 1000)
    try:
        _, peak_memory_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    telemetry = {
        "wall_ms": run_wall_ms,
        "cpu_ms": run_cpu_ms,
        "peak_python_memory_kb": int(peak_memory_bytes / 1024),
        "sources_checked": len(records),
        "total_source_elapsed_ms": sum(int(x.get("elapsed_ms") or 0) for x in records.values()),
    }
    from .hybrid_validation import runtime_identity
    identity = runtime_identity(config)
    # An operator may deliberately drain a worker's inventory (worker
    # migration/retirement); otherwise an empty run is an error.
    enrollment_drain = (bool(execution_profile) and not filtered and not records and bool(previous_sources)
                        and all(previous.get("monitoring_review") and skipped_sources.get(sid) == "disabled"
                                for sid, previous in previous_sources.items()))
    allow_shrink = os.environ.get("WATCHTOWER_ALLOW_INVENTORY_SHRINK") == "1" or enrollment_drain
    # A filter that matched nothing is an empty run too; only an explicit
    # fleet drain may report no sources.
    empty_run = not records and not (allow_shrink and not source_filter)
    if empty_run:
        scope = {"type": "empty"}
    elif source_filter:
        scope = {"type": "source", "source_id": source_filter}
    else:
        scope = {"type": "fleet"}
    result = {
        "schema_version": 2,
        "runtime_identity": identity,
        "generated_at": now,
        "scope": scope,
        "telemetry": telemetry,
        "overall": "error" if counts["error"] or empty_run else "warn" if counts["warn"] else "ok",
        "counts": counts,
        "sources": records,
        "skipped_sources": skipped_sources,
        "active_alerts": active_alerts,
        "events": events,
    }
    if empty_run:
        # Nothing was checked (for example a profile typo or no assigned
        # sources). Report an error and leave saved state untouched.
        result["error"] = (f"no configured sources matched source filter {source_filter!r}" if source_filter
                           else f"no configured sources matched execution profile {execution_profile!r}"
                           if execution_profile else "no configured sources were eligible to run")
        return result
    if allow_shrink:
        result["allow_inventory_shrink"] = True
    if save:
        state_records = dict(previous_sources) if filtered else {}
        if not filtered:
            # An ad-hoc run without a profile must not erase assigned sources'
            # previous observations from a shared private state file.
            for sid, reason in skipped_sources.items():
                if reason == "execution-profile-unresolved" and sid in previous_sources:
                    state_records[sid] = previous_sources[sid]
        state_records.update(records)
        state_counts = {
            status: sum(1 for x in state_records.values() if x.get("status") == status)
            for status in ("ok", "warn", "error")
        }
        state_active_alerts, state_events = _build_alerts(
            previous_sources,
            state_records,
            set(records),
            now,
        )
        state_result = {
            "schema_version": 2,
            "runtime_identity": identity,
            "generated_at": now,
            "telemetry": telemetry,
            "overall": "error" if state_counts["error"] else "warn" if state_counts["warn"] else "ok",
            "counts": state_counts,
            "sources": state_records,
            "active_alerts": state_active_alerts,
            "events": state_events,
            # Private worker state only; never part of worker reports or the aggregate.
            "rate_limits": rate_limits,
        }
        _save_json(state_path, state_result)
        alerts_document = {
            "schema_version": 2,
            "generated_at": now,
            "active": state_active_alerts,
            "events": state_events,
        }
        alerts_file = config.get("alerts_file")
        if alerts_file:
            _save_json(Path(alerts_file), alerts_document)
        alerts_text_file = config.get("alerts_text_file")
        if alerts_text_file:
            _write_alert_text(Path(alerts_text_file), alerts_document)
        history_path = Path(config["history_file"])
        history_path.parent.mkdir(parents=True, exist_ok=True)
        history_limit = int(config.get("history_max_mb", 10)) * 1024 * 1024
        if history_path.exists() and history_path.stat().st_size >= history_limit:
            rotated = history_path.with_suffix(history_path.suffix + ".1")
            try:
                rotated.unlink()
            except FileNotFoundError:
                pass
            history_path.replace(rotated)
        summary = {
            "generated_at": now,
            "overall": result["overall"],
            "telemetry": telemetry,
            "counts": counts,
            "source_filter": source_filter,
            "active_alert_count": len(state_active_alerts),
            "event_count": len(state_events),
            "sources": {
                sid: {
                    "name": rec.get("name"),
                    "status": rec.get("status"),
                    # The provider-check time (a deferred record keeps the previous
                    # check's time) and why a source was not checked this run.
                    "checked_at": rec.get("checked_at"),
                    "rate_limited": rec.get("rate_limited") is True,
                    "deferred": bool(rec.get("deferred")),
                    # When the publisher last changed the data (learns update intervals).
                    "data_updated_at": _publisher_updated_at(rec),
                    "elapsed_ms": rec.get("elapsed_ms"),
                    "attempts": rec.get("attempts"),
                    "feature_count": rec.get("feature_count"),
                    "tracked_values": rec.get("tracked_values", {}),
                    "schema_hash": rec.get("schema_hash"),
                    "error": rec.get("error"),
                    "changes": rec.get("changes", []),
                }
                for sid, rec in records.items()
            },
            "changes": [
                {"source": sid, **change}
                for sid, rec in records.items()
                for change in rec.get("changes", [])
            ],
        }
        with history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(summary, separators=(",", ":")) + "\n")
    return result


def has_selected_sources(config: dict, *, source_filter: str | None, execution_profile: str | None) -> bool:
    """Whether a check with this filter and profile would select any source.

    Uses the same filter, profile and permission rules as a check, without a
    request, so a selection mistake never claims the provider-run slot.
    """
    filtered = source_filter.lower() if source_filter else None
    profile = _resolve_execution_profile(execution_profile)
    permissions = _permissions_by_slug()
    for source in config.get("sources", []):
        if filtered and filtered not in source["id"].lower() and filtered not in str(source.get("name") or "").lower():
            continue
        if not (_profile_skip_reason(source, profile) or _permission_skip_reason(source, permissions)):
            return True
    return False


class InvalidSourceRegistryError(ValueError):
    """The source registry cannot be checked as a whole; nothing was polled or saved."""


def validate_source_registry(sources: object) -> None:
    """Reject a registry whose source IDs are missing or collide.

    Results, state and history are keyed by source ID, so a second entry with
    the same ID would silently replace the first one's observation. IDs are
    compared case-insensitively because source filters already match that way.
    Every entry counts, whether or not it is enabled or assigned to this profile.
    Entries that are not disabled must also carry a name, a URL and an adapter;
    a disabled entry may stay minimal.
    """
    if not isinstance(sources, list):
        raise InvalidSourceRegistryError("source registry 'sources' must be a list")
    seen: dict[str, tuple[int, str]] = {}
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise InvalidSourceRegistryError(f"source entry {index} is not an object")
        source_id = source.get("id")
        if not isinstance(source_id, str) or not source_id.strip() or source_id != source_id.strip():
            raise InvalidSourceRegistryError(f"source entry {index} has a missing or blank id")
        key = source_id.casefold()
        if key in seen:
            first_index, first_id = seen[key]
            raise InvalidSourceRegistryError(
                f"duplicate source id: entry {first_index} ({first_id!r}) and entry {index} ({source_id!r})"
            )
        seen[key] = (index, source_id)
        if "enabled" in source and type(source["enabled"]) is not bool:
            # A stringified or numeric flag must never be read as "not disabled".
            raise InvalidSourceRegistryError(f"source {source_id!r} enabled must be true or false")
        if source.get("enabled") is not False:
            # Every runnable entry needs the identity fields used to record a
            # result or a failure; reject a malformed entry before any request
            # instead of failing mid-run and discarding earlier observations.
            for field in ("name", "url"):
                value = source.get(field)
                if not isinstance(value, str) or not value.strip():
                    raise InvalidSourceRegistryError(f"source {source_id!r} has a missing or blank {field}")
            adapter = source.get("adapter") or source.get("kind")
            if not isinstance(adapter, str) or not adapter.strip():
                raise InvalidSourceRegistryError(f"source {source_id!r} must define 'adapter' (preferred) or legacy 'kind'")
        _validate_dispatch_options(source, f"source {source_id!r}")
        for key in _REQUEST_FLAG_OPTIONS:
            # Truthiness would read "false" as on and add provider requests.
            if source.get(key) is not None and type(source[key]) is not bool:
                raise InvalidSourceRegistryError(f"source {source_id!r} {key} must be true or false")
        for key in _GAC_SETTING_OPTIONS:
            # Each adds grouped-statistics requests when on (fourth review Q05).
            if source.get(key) is not None and type(source[key]) is not bool and not isinstance(source[key], dict):
                raise InvalidSourceRegistryError(
                    f"source {source_id!r} {key} must be true, false or a settings object")
            if isinstance(source.get(key), dict):
                _validate_gac_settings(source[key], key, f"source {source_id!r} {key}")
        if "execution_profiles" in source:
            profiles = source["execution_profiles"]
            # A string would match profiles by substring; require exact names.
            if profiles is not None and (not isinstance(profiles, list) or not all(
                    isinstance(name, str) and name in _EXECUTION_PROFILES | {"any"} for name in profiles)):
                raise InvalidSourceRegistryError(
                    f"source {source_id!r} execution_profiles must be a list of: any, cloud, local")
        if "expected_layer_name" in source and (
                not isinstance(source["expected_layer_name"], str) or not source["expected_layer_name"].strip()):
            raise InvalidSourceRegistryError(f"source {source_id!r} expected_layer_name must be a non-blank string")
        if "expected_layer_name" in source:
            # Only layer checks read the layer definition; elsewhere the guard
            # would be ignored. Judge the canonical adapter (legacy aliases
            # included), and a service only when it selects a parcel layer.
            try:
                adapter_name = _adapter_name(source)
            except ValueError:
                adapter_name = None
            if adapter_name not in _LAYER_NAME_ADAPTERS or (
                    adapter_name == "arcgis_service" and source.get("discover_parcel_layer") is not True):
                raise InvalidSourceRegistryError(
                    f"source {source_id!r} expected_layer_name is only supported on arcgis_layer sources and "
                    "arcgis_service sources with discover_parcel_layer")
        thresholds = source.get("thresholds")
        if thresholds is not None and not isinstance(thresholds, dict):
            raise InvalidSourceRegistryError(f"source {source_id!r} thresholds must be an object")
        if isinstance(thresholds, dict):
            # Numeric thresholds are read during comparison; a NaN or text value
            # would silently disable the warning, so refuse it up front.
            if "extent_shift_percent" in thresholds and thresholds["extent_shift_percent"] is None:
                # Read on every comparable extent; null would fail a healthy source later.
                raise InvalidSourceRegistryError(
                    f"source {source_id!r} thresholds extent_shift_percent must be a number; omit it for the default")
            _validate_dispatch_options({key: value for key, value in thresholds.items() if value is not None},
                                       f"source {source_id!r} thresholds", _THRESHOLD_OPTIONS)
        for key in ("schema_change_severity", "extent_change_severity"):
            if isinstance(thresholds, dict) and key in thresholds and thresholds[key] not in _CHANGE_SEVERITIES:
                raise InvalidSourceRegistryError(
                    f"source {source_id!r} {key} must be one of {', '.join(sorted(_CHANGE_SEVERITIES))}")
        if "expected_update_days" in source and not _valid_expected_days(source["expected_update_days"]):
            raise InvalidSourceRegistryError(
                f"source {source_id!r} expected_update_days must be a whole number of days from 1 to 3650")


def _validate_gac_settings(settings: dict, key: str, label: str) -> None:
    """Recognized completeness settings must be usable before any request (fifth review V09).

    Otherwise an unknown standard or a null timeout fails the whole source
    after its metadata request, and a text batch size reads as unsupported.
    """
    modern = key == "gac_completeness"
    standard = "parcel"
    if modern and settings.get("standard") is not None:
        try:
            if not isinstance(settings["standard"], str):
                raise ValueError
            standard = normalize_standard_key(settings["standard"])
        except ValueError:
            raise InvalidSourceRegistryError(f"{label} has an unsupported standard: {settings['standard']!r}") from None
    for name in ("timeout_seconds", "batch_size"):
        if name not in settings:
            continue
        value = settings[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                or value < 1 or value != int(value):
            raise InvalidSourceRegistryError(f"{label} {name} must be a whole number of at least 1: {value!r}")
    for name in ("metadata_url", "county_name_field", "county_code_field"):
        if settings.get(name) is not None and not isinstance(settings[name], str):
            raise InvalidSourceRegistryError(f"{label} {name} must be text")
    if not modern:
        return
    choices = {"population_scope": {"all"} if standard == "parcel" else {"mandatory", "all"},
               "text_population_mode": {"non_null", "nonblank"}}
    for name, allowed in choices.items():
        value = settings.get(name)
        if value in (None, ""):
            continue
        if not isinstance(value, str) or value.strip().lower() not in allowed:
            raise InvalidSourceRegistryError(f"{label} {name} must be one of {', '.join(sorted(allowed))}")


_CHANGE_SEVERITIES = frozenset({"info", "warn", "error"})
_THRESHOLD_OPTIONS = {"feature_count_change_percent": float, "extent_shift_percent": float}
# Source options that add provider requests when on.
_REQUEST_FLAG_OPTIONS = ("count", "discover_parcel_layer", "parcel_quality", "geometry_sample", "item_metadata",
                         "prefer_curl")
# Completeness settings: true (defaults), false, or a settings object.
_GAC_SETTING_OPTIONS = ("gac_completeness", "mngac_completeness")
_LAYER_NAME_ADAPTERS = frozenset({"arcgis_layer", "arcgis_service"})
_MAX_RETRY_DELAY_SECONDS = 3600
_DISPATCH_INT_OPTIONS = ("timeout_seconds", "retries")
_CONFIG_DISPATCH_OPTIONS = {"timeout_seconds": int, "retries": int, "retry_delay_seconds": float,
                            "rate_limit_default_backoff_seconds": int}


def _validate_dispatch_options(values: dict, label: str, options: dict | None = None) -> None:
    """Options read during dispatch must convert before any request is made.

    A value that would raise mid-run (for example a non-numeric timeout on a
    later entry) would abort the run after an earlier host had already
    signaled a 429; it is refused up front instead.
    """
    for key, kind in (options or {name: int for name in _DISPATCH_INT_OPTIONS}).items():
        if key not in values:
            continue
        value = values[key]
        try:
            if isinstance(value, bool):
                raise ValueError
            converted = kind(value)
            if converted < 0 or not math.isfinite(converted):
                raise ValueError
            if key == "retry_delay_seconds" and converted > _MAX_RETRY_DELAY_SECONDS:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise InvalidSourceRegistryError(f"{label} has an invalid {key}: {value!r}") from None


def check_sources(
    config: dict,
    *,
    source_filter: str | None = None,
    save: bool = True,
    execution_profile: str | None = None,
    rate_limit_sink=None,
) -> dict:
    config = prepare_check_config(config)
    # Before any lock, provider request or state write.
    validate_source_registry(config.get("sources", []))
    _validate_dispatch_options(config, "configuration", _CONFIG_DISPATCH_OPTIONS)
    # A fresh set of 429-blocked hosts for this run only.
    token = _RUN_BLOCKED_HOSTS.set(set())
    sink_token = _RATE_LIMIT_SINK.set(rate_limit_sink)
    try:
        return _check_sources(config, source_filter=source_filter, save=save, execution_profile=execution_profile)
    finally:
        _RATE_LIMIT_SINK.reset(sink_token)
        _RUN_BLOCKED_HOSTS.reset(token)


_COUNTY_MONITORING_SNAPSHOT = object()


def prepare_check_config(config: dict) -> dict:
    """Validate one private registry snapshot before dispatch claims its run slot."""
    if config.get("_county_monitoring_snapshot") is _COUNTY_MONITORING_SNAPSHOT:
        return config
    loaded = _load_county_monitoring_sources(config)
    validate_source_registry(loaded.get("sources", []))
    _validate_dispatch_options(loaded, "configuration", _CONFIG_DISPATCH_OPTIONS)
    if "_county_monitoring_counties" in loaded:
        loaded["_county_monitoring_snapshot"] = _COUNTY_MONITORING_SNAPSHOT
    return loaded


def _load_county_monitoring_sources(config: dict) -> dict:
    """Load the separate private admin registry before validating or checking sources."""
    bucket = os.environ.get("WATCHTOWER_COUNTY_MONITORING_BUCKET", "").strip()
    root = os.environ.get("WATCHTOWER_COUNTY_MONITORING_ROOT", "").strip()
    if bucket and root:
        raise ValueError("configure only one county monitoring registry location")
    enrolled, counties = [], {}
    if bucket or root:
        from clearparcel.datawatch.county_monitoring import CountyMonitoringStore
        from clearparcel.datawatch.storage import GCSStorage, LocalStorage
        storage = GCSStorage(bucket) if bucket else LocalStorage(root)
        enrolled, counties = CountyMonitoringStore(storage).read_registry()
    configured = config.get("sources", [])
    if not isinstance(configured, list):
        raise InvalidSourceRegistryError("source registry 'sources' must be a list")
    # Only the validated private enrollment object can grant source permission.
    # JSON configuration and observed state cannot imitate its approval leaves.
    ordinary = [{key: value for key, value in source.items()
                 if key not in {"monitoring_approval", "monitoring_review", "_county_monitoring_revision"}}
                if isinstance(source, dict) else source for source in configured]
    loaded = {**config, "sources": [*ordinary, *enrolled]}
    loaded.pop("_county_monitoring_counties", None)
    loaded.pop("_county_monitoring_original_sources", None)
    if bucket or root:
        loaded["_county_monitoring_counties"] = counties
        loaded["_county_monitoring_original_sources"] = ordinary
    return loaded


def _check_sources(
    config: dict,
    *,
    source_filter: str | None,
    save: bool,
    execution_profile: str | None,
) -> dict:
    if not save:
        try:
            return _check_sources_unlocked(
                config, source_filter=source_filter, save=False, execution_profile=execution_profile
            )
        finally:
            if tracemalloc.is_tracing():
                tracemalloc.stop()

    state_path = Path(config["state_file"])
    run_lock = _acquire_run_lock(state_path, int(config.get("run_lock_stale_seconds", 7200)))
    try:
        return _check_sources_unlocked(config, source_filter=source_filter, save=True, execution_profile=execution_profile)
    finally:
        if tracemalloc.is_tracing():
            tracemalloc.stop()
        _release_run_lock(run_lock)


def _history_rows(config: dict) -> list[dict]:
    """Parse the rotated then active history files once, oldest first."""
    history_path = Path(config["history_file"])
    paths = [
        history_path.with_suffix(history_path.suffix + ".1"),
        history_path,
    ]
    rows = []
    for path in paths:
        if not path.is_file():
            continue
        with path.open("r", encoding="utf-8-sig") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = strict_json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    rows.append(item)
    return rows


def _history_entry(item: dict, sid: str, rec) -> dict:
    rec = rec if isinstance(rec, dict) else {}
    return {
        "generated_at": item.get("generated_at"),
        "source": sid,
        "name": rec.get("name"),
        "status": rec.get("status"),
        # Absent (None) in rows written before these fields were recorded.
        "checked_at": rec.get("checked_at"),
        "rate_limited": rec.get("rate_limited"),
        "deferred": rec.get("deferred"),
        "data_updated_at": rec.get("data_updated_at"),
        "elapsed_ms": rec.get("elapsed_ms"),
        "attempts": rec.get("attempts"),
        "feature_count": rec.get("feature_count"),
        "tracked_values": rec.get("tracked_values", {}),
        "schema_hash": rec.get("schema_hash"),
        "error": rec.get("error"),
        "changes": rec.get("changes", []),
    }


def _history_sources(item: dict) -> dict:
    sources = item.get("sources")
    return sources if isinstance(sources, dict) else {}


def _history_limit(limit: int) -> int:
    return max(1, min(int(limit), 1000))


def load_history(
    config: dict,
    *,
    source_filter: str | None = None,
    limit: int = 50,
    exact: bool = False,
) -> dict:
    """Return recent history; ``exact`` matches one source ID only.

    Without ``exact`` the filter is the CLI's fuzzy search over IDs and names.
    Dashboard per-source metrics must use ``exact=True`` (or
    :func:`load_history_index`) so ``feed`` never includes ``feed-extra``.
    """
    history_path = Path(config["history_file"])
    rows = _history_rows(config)
    needle = source_filter.lower() if source_filter and not exact else None
    if exact and source_filter is not None:
        rows = [_history_entry(item, source_filter, _history_sources(item)[source_filter])
                for item in rows if source_filter in _history_sources(item)]
    elif needle:
        filtered = []
        for item in rows:
            for sid, rec in _history_sources(item).items():
                if needle in sid.lower() or needle in str((rec or {}).get("name", "")).lower():
                    filtered.append(_history_entry(item, sid, rec))
        rows = filtered
    rows = rows[-_history_limit(limit):]
    return {
        "history_file": str(history_path),
        "source_filter": source_filter,
        "entry_count": len(rows),
        "entries": rows,
    }


def load_history_index(config: dict, source_ids, *, limit: int = 50) -> tuple[list[dict], dict[str, list[dict]]]:
    """Read history once: recent run records plus exact-ID per-source entries.

    Equivalent to ``load_history(config, limit=limit)["entries"]`` and
    ``load_history(config, source_filter=sid, exact=True, limit=limit)["entries"]``
    for every requested ID, without re-parsing the files per source.
    """
    limit = _history_limit(limit)
    wanted = {sid: [] for sid in source_ids}
    rows = _history_rows(config)
    for item in rows:
        for sid, rec in _history_sources(item).items():
            if sid in wanted:
                wanted[sid].append(_history_entry(item, sid, rec))
    return rows[-limit:], {sid: entries[-limit:] for sid, entries in wanted.items()}


def __getattr__(name: str):
    """Resolve names that v0.2.3 exposed here (see clearparcel.datawatch._compat)."""
    from clearparcel.datawatch import _compat
    return _compat.resolve(__name__, name)
