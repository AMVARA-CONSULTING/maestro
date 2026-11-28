#!/usr/bin/env python3
"""Maestro Google Play Developer Reporting CLI (Luipy / google-luipy).

Read-only Android Vitals via ``playdeveloperreporting`` v1beta1.
Reuses Maestro Google Cloud SA (same Play Console link as google-play).
Scope: ``https://www.googleapis.com/auth/playdeveloperreporting``.

Hard rules: Luipy only, no real spend, no API spam (stop on hard failure),
never mutate Play Console / releases / listings.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import google_cloud as gc  # noqa: E402
import jwt  # noqa: E402

API_BASE = "https://playdeveloperreporting.googleapis.com/v1beta1"
SCOPE = "https://www.googleapis.com/auth/playdeveloperreporting"
DEFAULT_PACKAGE = "es.ldeluipy.helio3"
CACHE_DIR = gc.CACHE_DIR / "play_reporting"
MAX_RETRIES = gc.MAX_RETRIES
BACKOFF_BASE_SEC = gc.BACKOFF_BASE_SEC
CACHE_TTL = 300

# Logical metric-set id → API resource suffix
METRIC_SETS: dict[str, dict[str, Any]] = {
    "crash": {
        "resource": "crashRateMetricSet",
        "defaults": ["crashRate", "userPerceivedCrashRate"],
        "label": "Crash rate",
    },
    "anr": {
        "resource": "anrRateMetricSet",
        "defaults": ["anrRate", "userPerceivedAnrRate"],
        "label": "ANR rate",
    },
    "slow_start": {
        "resource": "slowStartRateMetricSet",
        "defaults": ["slowStartRate"],
        "label": "Slow start rate",
    },
    "lmk": {
        "resource": "lmkRateMetricSet",
        "defaults": ["lmkRate"],
        "label": "LMK rate",
    },
    "excessive_wakeup": {
        "resource": "excessiveWakeupRateMetricSet",
        "defaults": ["excessiveWakeupRate"],
        "label": "Excessive wakeup rate",
    },
    "stuck_wakelock": {
        "resource": "stuckBackgroundWakelockRateMetricSet",
        "defaults": ["stuckBackgroundWakelockRate"],
        "label": "Stuck background wakelock rate",
    },
    "slow_rendering": {
        "resource": "slowRenderingRateMetricSet",
        "defaults": ["slowRenderingRate"],
        "label": "Slow rendering rate",
    },
    "error_counts": {
        "resource": "errorCountMetricSet",
        "defaults": ["errorReportCount", "distinctUsers"],
        # API requires reportType dimension; HOURLY is the documented combo.
        "required_dimensions": ["reportType"],
        "default_aggregation": "HOURLY",
        "label": "Error counts",
    },
    "anon_rss": {
        "resource": "anonRssAndSwapMemoryUsageMetricSet",
        "defaults": [],
        "label": "Anon RSS + swap memory",
    },
    "bitmap_memory": {
        "resource": "bitmapMemoryUsageMetricSet",
        "defaults": [],
        "label": "Bitmap memory usage",
    },
}

DIMENSION_ALIASES = {
    "version": "versionCode",
    "app_version": "versionCode",
    "version_code": "versionCode",
    "android": "apiLevel",
    "api_level": "apiLevel",
    "device": "deviceModel",
    "device_model": "deviceModel",
    "country": "countryCode",
    "device_type": "deviceType",
}


class ApiError(Exception):
    """Structured API failure for doctor / callers."""

    def __init__(self, kind: str, message: str, *, status: int | None = None):
        super().__init__(message)
        self.kind = kind  # permission | unsupported | missing | transient | other
        self.status = status
        self.message = message


def _ensure_cache() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(gc.SECRETS_DIR, 0o700)
        os.chmod(gc.CACHE_DIR, 0o700)
        os.chmod(CACHE_DIR, 0o700)
    except OSError:
        pass


def default_package() -> str:
    env = gc.load_env() if hasattr(gc, "load_env") else gc.runtime_env()
    return (
        env.get("GOOGLE_PLAY_DEFAULT_PACKAGE")
        or os.environ.get("GOOGLE_PLAY_DEFAULT_PACKAGE")
        or DEFAULT_PACKAGE
    ).strip()


def _sa_info() -> dict[str, Any]:
    env = gc.runtime_env()
    path = Path(env["GOOGLE_APPLICATION_CREDENTIALS"])
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("type") != "service_account":
        raise SystemExit("Credentials are not a service-account JSON")
    return data


def access_token(*, force_refresh: bool = False) -> str:
    _ensure_cache()
    path = CACHE_DIR / "playdeveloperreporting_token.json"
    if not force_refresh and path.is_file():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if time.time() < float(cached.get("expires_at", 0)) - 60:
                tok = cached.get("access_token")
                if tok:
                    return str(tok)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass
    sa = _sa_info()
    now = int(time.time())
    assertion = jwt.encode(
        {
            "iss": sa["client_email"],
            "scope": SCOPE,
            "aud": sa["token_uri"],
            "iat": now,
            "exp": now + 3600,
        },
        sa["private_key"],
        algorithm="RS256",
    )
    body = urllib.parse.urlencode(
        {
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        }
    ).encode()
    req = urllib.request.Request(sa["token_uri"], data=body, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")[:400]
        raise SystemExit(f"Token exchange HTTP {exc.code}: {err}") from exc
    token = payload.get("access_token")
    if not token:
        raise SystemExit("Token exchange returned no access_token")
    path.write_text(
        json.dumps(
            {
                "expires_at": time.time() + int(payload.get("expires_in") or 3600),
                "scope": SCOPE,
                "access_token": token,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    gc._harden_secret_tree()
    return str(token)


def _is_transient(code: int, body: str) -> bool:
    if code in (429, 500, 502, 503, 504):
        return True
    low = body.lower()
    return any(m in low for m in ("rate limit", "quota", "unavailable", "timeout"))


def _classify_error(status: int, body: str) -> tuple[str, str]:
    low = body.lower()
    if status in (401, 403) or "permission" in low or "insufficient" in low:
        hint = (
            "Play Developer Reporting access missing. Confirm the SA is linked in "
            "Play Console → Users and permissions, and that Vitals / reporting is "
            "visible for the app. Scope must be playdeveloperreporting (not only "
            "androidpublisher)."
        )
        return "permission", hint
    if status == 404 or "not found" in low or "unsupported" in low:
        return "unsupported", "Metric set or resource not found / unsupported for this app."
    if status == 400 and (
        "do not match any possible combination" in low
        or "required dimensions" in low
        or "invalid" in low
    ):
        return (
            "unsupported",
            "Unsupported metrics/dimensions/aggregation combination for this metric set.",
        )
    if "billing" in low:
        return "other", "Billing-related failure. Do not enable billing (no real spend)."
    return "other", body[:300]


def api_request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    retries: int = MAX_RETRIES,
) -> tuple[int, Any]:
    method_u = method.upper()
    if method_u not in ("GET", "HEAD", "POST"):
        raise SystemExit(
            f"Refused HTTP {method_u} — google-play-reporting is read-only "
            "(POST allowed only for metric queries)"
        )
    if method_u == "POST" and ":query" not in path:
        raise SystemExit(
            f"Refused POST to {path} — only vitals *:query endpoints may POST"
        )
    token = access_token()
    url = path if path.startswith("http") else f"{API_BASE}/{path.lstrip('/')}"
    if query:
        # flatten nested interval keys already provided as dotted names
        qs = urllib.parse.urlencode(
            {k: str(v) for k, v in query.items() if v is not None and v != ""},
            doseq=True,
        )
        url = f"{url}?{qs}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    last_status = 0
    last_body = ""
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method=method_u)
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw.strip() else {})
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            last_body = exc.read().decode("utf-8", errors="replace")
            if attempt < retries and _is_transient(exc.code, last_body):
                time.sleep(BACKOFF_BASE_SEC * (2**attempt))
                if exc.code == 401:
                    access_token(force_refresh=True)
                    token = access_token()
                    headers["Authorization"] = f"Bearer {token}"
                continue
            kind, hint = _classify_error(exc.code, last_body)
            raise ApiError(
                kind,
                f"Play Reporting HTTP {exc.code} {method_u} {url}: {last_body[:500]}"
                + (f"\nHint: {hint}" if hint else ""),
                status=exc.code,
            ) from exc
    raise ApiError("transient", f"Play Reporting failed after retries: HTTP {last_status}")


def _cache_get(key: str, ttl: int) -> Any | None:
    _ensure_cache()
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", key)[:180]
    path = CACHE_DIR / f"{safe}.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - float(raw.get("fetched_at", 0)) > ttl:
            return None
        return raw.get("data")
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _cache_set(key: str, data: Any) -> None:
    _ensure_cache()
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", key)[:180]
    path = CACHE_DIR / f"{safe}.json"
    path.write_text(
        json.dumps(
            {
                "fetched_at": time.time(),
                "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
                "data": data,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True))


def _resolve_package(value: str = "") -> str:
    pkg = (value or "").strip() or default_package()
    if pkg.startswith("apps/"):
        pkg = pkg.split("/", 1)[1]
    return pkg


def _parse_ymd(value: str) -> date:
    return date.fromisoformat(value.strip()[:10])


def _date_dict(d: date) -> dict[str, int]:
    return {"year": d.year, "month": d.month, "day": d.day}


def resolve_range(args: argparse.Namespace) -> tuple[date, date]:
    end = _parse_ymd(args.end) if getattr(args, "end", "") else date.today()
    if getattr(args, "start", ""):
        start = _parse_ymd(args.start)
    else:
        days = int(getattr(args, "days", 28) or 28)
        start = end - timedelta(days=max(1, days))
    if start > end:
        raise SystemExit("start date must be <= end date")
    return start, end


def normalize_dimensions(raw: str) -> list[str]:
    if not raw.strip():
        return []
    out: list[str] = []
    for part in raw.split(","):
        p = part.strip()
        if not p:
            continue
        key = DIMENSION_ALIASES.get(p.lower().replace("-", "_"), p)
        # camelCase passthrough if already versionCode etc.
        if key not in (
            "versionCode",
            "apiLevel",
            "deviceModel",
            "countryCode",
            "deviceType",
            "deviceRamBucket",
            "reportType",
        ):
            # allow as-is for forward compat
            pass
        out.append(key)
    return out


def build_filter(
    *,
    version_code: str = "",
    api_level: str = "",
    device_model: str = "",
    extra: str = "",
) -> str:
    parts: list[str] = []
    if version_code:
        parts.append(f"versionCode = {version_code.strip()}")
    if api_level:
        parts.append(f"apiLevel = {api_level.strip()}")
    if device_model:
        # string dimension
        dm = device_model.strip().replace('"', '\\"')
        parts.append(f'deviceModel = "{dm}"')
    if extra.strip():
        parts.append(extra.strip())
    return " AND ".join(parts)


def search_apps(*, refresh: bool = False) -> list[dict[str, Any]]:
    if not refresh:
        cached = _cache_get("apps_search", CACHE_TTL)
        if cached is not None:
            return list(cached)
    _, data = api_request("GET", "apps:search")
    apps = list(data.get("apps") or [])
    _cache_set("apps_search", apps)
    return apps


def fetch_release_filters(package: str, *, refresh: bool = False) -> dict[str, Any]:
    pkg = _resolve_package(package)
    key = f"releases_{pkg}"
    if not refresh:
        cached = _cache_get(key, CACHE_TTL)
        if cached is not None:
            return dict(cached)
    _, data = api_request("GET", f"apps/{urllib.parse.quote(pkg, safe='')}:fetchReleaseFilterOptions")
    _cache_set(key, data or {})
    return data or {}


def get_metric_set(package: str, metric_set: str, *, refresh: bool = False) -> dict[str, Any]:
    pkg = _resolve_package(package)
    if metric_set not in METRIC_SETS:
        raise SystemExit(
            f"Unknown metric-set {metric_set!r}. Choose from: {', '.join(METRIC_SETS)}"
        )
    resource = METRIC_SETS[metric_set]["resource"]
    key = f"meta_{pkg}_{resource}"
    if not refresh:
        cached = _cache_get(key, CACHE_TTL)
        if cached is not None:
            return dict(cached)
    try:
        _, data = api_request(
            "GET", f"apps/{urllib.parse.quote(pkg, safe='')}/{resource}"
        )
    except ApiError as exc:
        raise SystemExit(f"{exc.kind.upper()}: {exc.message}") from exc
    _cache_set(key, data or {})
    return data or {}


def query_metric_set(
    package: str,
    metric_set: str,
    *,
    start: date,
    end: date,
    metrics: list[str] | None = None,
    dimensions: list[str] | None = None,
    filter_expr: str = "",
    page_size: int = 100,
    aggregation: str = "DAILY",
    refresh: bool = False,
) -> dict[str, Any]:
    pkg = _resolve_package(package)
    if metric_set not in METRIC_SETS:
        raise SystemExit(
            f"Unknown metric-set {metric_set!r}. Choose from: {', '.join(METRIC_SETS)}"
        )
    meta = METRIC_SETS[metric_set]
    resource = meta["resource"]
    mets = metrics if metrics else list(meta["defaults"])
    dims = list(dimensions or [])
    for req_dim in meta.get("required_dimensions") or []:
        if req_dim not in dims:
            dims.append(req_dim)
    agg = aggregation
    if not dimensions and meta.get("default_aggregation"):
        # Only auto-switch aggregation when caller did not force dimensions
        # and used the CLI default DAILY for sets that require HOURLY.
        if aggregation == "DAILY" and meta.get("default_aggregation") == "HOURLY":
            agg = "HOURLY"
    body: dict[str, Any] = {
        "timelineSpec": {
            "aggregationPeriod": agg,
            "startTime": _date_dict(start),
            "endTime": _date_dict(end),
        },
    }
    if mets:
        body["metrics"] = mets
    if dims:
        body["dimensions"] = dims
    if filter_expr:
        body["filter"] = filter_expr
    if page_size:
        body["pageSize"] = page_size

    cache_key = (
        f"query_{pkg}_{resource}_{start}_{end}_{agg}_"
        f"{','.join(mets)}_{','.join(dims)}_{filter_expr}_{page_size}"
    )
    if not refresh:
        cached = _cache_get(cache_key, CACHE_TTL)
        if cached is not None:
            return dict(cached)

    rows: list[Any] = []
    page_token = ""
    pages = 0
    max_pages = 20
    try:
        while pages < max_pages:
            pages += 1
            req_body = dict(body)
            if page_token:
                req_body["pageToken"] = page_token
            _, data = api_request(
                "POST",
                f"apps/{urllib.parse.quote(pkg, safe='')}/{resource}:query",
                body=req_body,
            )
            rows.extend(data.get("rows") or [])
            page_token = str(data.get("nextPageToken") or "")
            if not page_token:
                break
    except ApiError as exc:
        raise SystemExit(f"{exc.kind.upper()}: {exc.message}") from exc

    result = {
        "package": pkg,
        "metric_set": metric_set,
        "resource": resource,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "aggregation": agg,
        "metrics": mets,
        "dimensions": dims,
        "filter": filter_expr or None,
        "row_count": len(rows),
        "data_status": "ok" if rows else "empty",
        "rows": rows,
    }
    _cache_set(cache_key, result)
    return result


def search_error_issues(
    package: str,
    *,
    start: date,
    end: date,
    filter_expr: str = "",
    page_size: int = 25,
    refresh: bool = False,
) -> dict[str, Any]:
    pkg = _resolve_package(package)
    query: dict[str, Any] = {
        "pageSize": page_size,
        "interval.startTime.year": start.year,
        "interval.startTime.month": start.month,
        "interval.startTime.day": start.day,
        "interval.endTime.year": end.year,
        "interval.endTime.month": end.month,
        "interval.endTime.day": end.day,
    }
    if filter_expr:
        query["filter"] = filter_expr
    cache_key = f"issues_{pkg}_{start}_{end}_{filter_expr}_{page_size}"
    if not refresh:
        cached = _cache_get(cache_key, CACHE_TTL)
        if cached is not None:
            return dict(cached)
    try:
        _, data = api_request(
            "GET",
            f"apps/{urllib.parse.quote(pkg, safe='')}/errorIssues:search",
            query=query,
        )
    except ApiError as exc:
        raise SystemExit(f"{exc.kind.upper()}: {exc.message}") from exc
    issues = list(data.get("errorIssues") or [])
    result = {
        "package": pkg,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "filter": filter_expr or None,
        "count": len(issues),
        "data_status": "ok" if issues else "empty",
        "errorIssues": issues,
        "nextPageToken": data.get("nextPageToken"),
    }
    _cache_set(cache_key, result)
    return result


def search_error_reports(
    package: str,
    *,
    start: date,
    end: date,
    filter_expr: str = "",
    page_size: int = 10,
    refresh: bool = False,
) -> dict[str, Any]:
    """Error reports include stack-trace text (reportText)."""
    pkg = _resolve_package(package)
    query: dict[str, Any] = {
        "pageSize": page_size,
        "interval.startTime.year": start.year,
        "interval.startTime.month": start.month,
        "interval.startTime.day": start.day,
        "interval.endTime.year": end.year,
        "interval.endTime.month": end.month,
        "interval.endTime.day": end.day,
    }
    if filter_expr:
        query["filter"] = filter_expr
    cache_key = f"reports_{pkg}_{start}_{end}_{filter_expr}_{page_size}"
    if not refresh:
        cached = _cache_get(cache_key, CACHE_TTL)
        if cached is not None:
            return dict(cached)
    try:
        _, data = api_request(
            "GET",
            f"apps/{urllib.parse.quote(pkg, safe='')}/errorReports:search",
            query=query,
        )
    except ApiError as exc:
        raise SystemExit(f"{exc.kind.upper()}: {exc.message}") from exc
    reports = list(data.get("errorReports") or [])
    # Truncate huge stacks in summary mode later; store as returned
    result = {
        "package": pkg,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "filter": filter_expr or None,
        "count": len(reports),
        "data_status": "ok" if reports else "empty",
        "errorReports": reports,
        "nextPageToken": data.get("nextPageToken"),
    }
    _cache_set(cache_key, result)
    return result


def list_anomalies(package: str, *, refresh: bool = False) -> dict[str, Any]:
    pkg = _resolve_package(package)
    key = f"anomalies_{pkg}"
    if not refresh:
        cached = _cache_get(key, CACHE_TTL)
        if cached is not None:
            return dict(cached)
    try:
        _, data = api_request(
            "GET", f"apps/{urllib.parse.quote(pkg, safe='')}/anomalies"
        )
    except ApiError as exc:
        raise SystemExit(f"{exc.kind.upper()}: {exc.message}") from exc
    anomalies = list(data.get("anomalies") or [])
    result = {
        "package": pkg,
        "count": len(anomalies),
        "data_status": "ok" if anomalies else "empty",
        "anomalies": anomalies,
    }
    _cache_set(key, result)
    return result


def compare_versions(
    package: str,
    version_a: str,
    version_b: str,
    *,
    metric_set: str,
    start: date,
    end: date,
    refresh: bool = False,
) -> dict[str, Any]:
    a = query_metric_set(
        package,
        metric_set,
        start=start,
        end=end,
        filter_expr=f"versionCode = {version_a.strip()}",
        refresh=refresh,
    )
    b = query_metric_set(
        package,
        metric_set,
        start=start,
        end=end,
        filter_expr=f"versionCode = {version_b.strip()}",
        refresh=refresh,
    )
    return {
        "package": _resolve_package(package),
        "metric_set": metric_set,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "version_a": version_a,
        "version_b": version_b,
        "a": {"row_count": a["row_count"], "data_status": a["data_status"], "rows": a["rows"]},
        "b": {"row_count": b["row_count"], "data_status": b["data_status"], "rows": b["rows"]},
    }


def cmd_whoami(_: argparse.Namespace) -> int:
    sa = _sa_info()
    print(f"account\t{sa.get('client_email')}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"scope\t{SCOPE}")
    tok = access_token()
    print(f"playdeveloperreporting_token\t{'obtained' if tok else 'MISSING'}")
    print(f"default_package\t{default_package()}")
    print("mode\tread_only")
    print("ownership\tLuipy_only\tgoogle-luipy")
    print("limits\tno_real_spend\tno_api_spam\tno_play_mutate")
    return 0


def cmd_capabilities(_: argparse.Namespace) -> int:
    rows = [
        ("apps", "yes", "apps:search accessible apps"),
        ("releases", "yes", "fetchReleaseFilterOptions"),
        ("crash/anr/+vitals query", "yes", "POST *:query metric sets"),
        ("issues", "yes", "errorIssues:search"),
        ("reports", "yes", "errorReports:search (stack traces)"),
        ("anomalies", "yes", "List anomalies"),
        ("compare", "yes", "Two versionCode filters same window"),
        ("filters", "yes", "versionCode / apiLevel / deviceModel / raw --filter"),
        ("write/mutate Play", "no", "Hard refuse"),
    ]
    print("command\tsupported\tnotes")
    for a, b, c in rows:
        print(f"{a}\t{b}\t{c}")
    print("metric_sets\t" + ",".join(METRIC_SETS.keys()))
    return 0


def cmd_apps(args: argparse.Namespace) -> int:
    try:
        apps = search_apps(refresh=args.refresh)
    except ApiError as exc:
        print(f"ERROR\t{exc.kind}\t{exc.message}")
        return 1
    _print_json({"apps": apps, "count": len(apps), "data_status": "ok" if apps else "empty"})
    return 0


def cmd_releases(args: argparse.Namespace) -> int:
    try:
        data = fetch_release_filters(args.package, refresh=args.refresh)
    except ApiError as exc:
        print(f"ERROR\t{exc.kind}\t{exc.message}")
        return 1
    tracks = data.get("tracks") or []
    _print_json(
        {
            "package": _resolve_package(args.package),
            "tracks": tracks,
            "data_status": "ok" if tracks else "empty",
        }
    )
    return 0


def cmd_metric_meta(args: argparse.Namespace) -> int:
    try:
        data = get_metric_set(args.package, args.metric_set, refresh=args.refresh)
    except SystemExit as exc:
        print(exc)
        return 1
    _print_json(
        {
            "package": _resolve_package(args.package),
            "metric_set": args.metric_set,
            "meta": data,
        }
    )
    return 0


def _common_filter(args: argparse.Namespace) -> str:
    return build_filter(
        version_code=getattr(args, "version_code", "") or "",
        api_level=getattr(args, "api_level", "") or "",
        device_model=getattr(args, "device_model", "") or "",
        extra=getattr(args, "filter", "") or "",
    )


def cmd_query(args: argparse.Namespace) -> int:
    start, end = resolve_range(args)
    metrics = [m.strip() for m in (args.metrics or "").split(",") if m.strip()] or None
    dims = normalize_dimensions(args.dimensions or "")
    filt = _common_filter(args)
    try:
        result = query_metric_set(
            args.package,
            args.metric_set,
            start=start,
            end=end,
            metrics=metrics,
            dimensions=dims,
            filter_expr=filt,
            page_size=args.limit,
            aggregation=args.aggregation,
            refresh=args.refresh,
        )
    except SystemExit as exc:
        print(exc)
        return 1
    _print_json(result)
    return 0


def cmd_issues(args: argparse.Namespace) -> int:
    start, end = resolve_range(args)
    filt = _common_filter(args)
    try:
        result = search_error_issues(
            args.package,
            start=start,
            end=end,
            filter_expr=filt,
            page_size=args.limit,
            refresh=args.refresh,
        )
    except SystemExit as exc:
        print(exc)
        return 1
    _print_json(result)
    return 0


def cmd_reports(args: argparse.Namespace) -> int:
    start, end = resolve_range(args)
    filt = _common_filter(args)
    try:
        result = search_error_reports(
            args.package,
            start=start,
            end=end,
            filter_expr=filt,
            page_size=args.limit,
            refresh=args.refresh,
        )
    except SystemExit as exc:
        print(exc)
        return 1
    if args.summary:
        slim = []
        for r in result.get("errorReports") or []:
            text = r.get("reportText") or ""
            slim.append(
                {
                    "name": r.get("name"),
                    "type": r.get("type"),
                    "appVersion": r.get("appVersion"),
                    "osVersion": r.get("osVersion"),
                    "deviceModel": r.get("deviceModel"),
                    "eventTime": r.get("eventTime"),
                    "reportTextPreview": (text[:500] + ("…" if len(text) > 500 else "")),
                }
            )
        _print_json(
            {
                "package": result["package"],
                "count": result["count"],
                "data_status": result["data_status"],
                "errorReports": slim,
            }
        )
    else:
        _print_json(result)
    return 0


def cmd_anomalies(args: argparse.Namespace) -> int:
    try:
        result = list_anomalies(args.package, refresh=args.refresh)
    except SystemExit as exc:
        print(exc)
        return 1
    _print_json(result)
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    start, end = resolve_range(args)
    if not args.version_a or not args.version_b:
        raise SystemExit("compare requires --version-a and --version-b (versionCode)")
    try:
        result = compare_versions(
            args.package,
            args.version_a,
            args.version_b,
            metric_set=args.metric_set,
            start=start,
            end=end,
            refresh=args.refresh,
        )
    except SystemExit as exc:
        print(exc)
        return 1
    _print_json(result)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    errors: list[str] = []
    warnings: list[str] = []
    sa = _sa_info()
    print(f"account\t{sa.get('client_email')}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"scope\t{SCOPE}")
    try:
        tok = access_token()
        print(f"playdeveloperreporting_token\t{'obtained' if tok else 'MISSING'}")
    except SystemExit as exc:
        print(f"playdeveloperreporting_token\tFAIL\t{exc}")
        errors.append(f"token: {exc}")

    print("mode\tread_only")
    print("ownership\tLuipy_only\tgoogle-luipy")
    print("limits\tno_real_spend\tno_api_spam\tno_play_mutate")

    api = "playdeveloperreporting.googleapis.com"
    try:
        proc = gc.run_gcloud(
            [
                "services",
                "list",
                "--enabled",
                f"--project={gc.project_id()}",
                f"--filter=config.name:{api}",
                "--format=value(config.name)",
            ]
        )
        ok = api in (proc.stdout or "")
        print(f"api\t{api}\t{'ENABLED' if ok else 'MISSING'}")
        if not ok:
            errors.append(f"API missing: {api}")
    except SystemExit as exc:
        errors.append(f"api {api}: {exc}")

    pkg = _resolve_package(args.package)
    print(f"package\t{pkg}")

    try:
        apps = search_apps(refresh=True)
        names = [a.get("packageName") for a in apps]
        print(f"apps\tdiscovered={len(apps)}\t{','.join(str(n) for n in names) or '-'}")
        if pkg not in names:
            errors.append(
                f"PERMISSION or link: package {pkg} not in apps:search "
                f"(accessible={names})"
            )
        else:
            print(f"probe\tapps:search\t{pkg}\tOK")
    except ApiError as exc:
        print(f"apps\tFAIL\t{exc.kind}")
        errors.append(f"apps:search {exc.kind}: {exc.message}")

    try:
        rel = fetch_release_filters(pkg, refresh=True)
        tracks = rel.get("tracks") or []
        print(f"probe\treleases\ttracks={len(tracks)}")
        for t in tracks:
            serving = t.get("servingReleases") or []
            codes = []
            for s in serving:
                codes.extend(s.get("versionCodes") or [])
            print(
                f"track\t{t.get('type') or t.get('displayName')}\t"
                f"codes={','.join(codes) or '-'}"
            )
    except ApiError as exc:
        print(f"probe\treleases\tFAIL\t{exc.kind}")
        errors.append(f"releases {exc.kind}: {exc.message}")

    # Vitals probes — distinguish empty vs permission
    end = date.today()
    start = end - timedelta(days=28)
    for ms in ("crash", "anr", "error_counts"):
        try:
            meta = get_metric_set(pkg, ms, refresh=True)
            fresh = (meta.get("freshnessInfo") or {}).get("freshnesses") or []
            print(f"probe\t{ms}.get\tOK\tfreshness_periods={len(fresh)}")
            q = query_metric_set(pkg, ms, start=start, end=end, refresh=True)
            print(
                f"probe\t{ms}.query\t{q['data_status']}\trows={q['row_count']}"
            )
            if q["data_status"] == "empty":
                warnings.append(
                    f"{ms}: access OK but no rows in last 28d (missing data / low traffic)"
                )
        except SystemExit as exc:
            msg = str(exc)
            kind = "permission" if msg.startswith("PERMISSION") else (
                "unsupported" if msg.startswith("UNSUPPORTED") else "other"
            )
            print(f"probe\t{ms}\tFAIL\t{kind}")
            errors.append(f"{ms}: {msg}")

    try:
        issues = search_error_issues(pkg, start=start, end=end, page_size=5, refresh=True)
        print(f"probe\terrorIssues\t{issues['data_status']}\tcount={issues['count']}")
        if issues["data_status"] == "empty":
            warnings.append("errorIssues empty (no crashes/ANRs reported or not yet available)")
    except SystemExit as exc:
        errors.append(f"errorIssues: {exc}")

    try:
        anoms = list_anomalies(pkg, refresh=True)
        print(f"probe\tanomalies\t{anoms['data_status']}\tcount={anoms['count']}")
    except SystemExit as exc:
        errors.append(f"anomalies: {exc}")

    print("limits\tread_only\tno_play_mutate\tno_real_spend\tno_api_spam")
    for w in warnings:
        print(f"warning\t{w}")
    if errors:
        print("doctor\tFAIL")
        for e in errors:
            print(f"error\t{e}")
        return 1
    print("doctor\tOK")
    if warnings:
        print("note\tEMPTY_DATA_IS_NOT_A_PERMISSION_ERROR")
    return 0


def _add_package(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--package", default="", help="Package name (default Helio-3)")


def _add_range(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--start", default="", help="YYYY-MM-DD")
    sp.add_argument("--end", default="", help="YYYY-MM-DD")
    sp.add_argument("--days", type=int, default=28)


def _add_filters(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--version-code", default="", help="Filter versionCode=")
    sp.add_argument("--api-level", default="", help="Filter apiLevel=")
    sp.add_argument("--device-model", default="", help="Filter deviceModel=")
    sp.add_argument("--filter", default="", help="Raw AIP filter expression")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="google_play_reporting.py",
        description="Maestro Play Developer Reporting (read-only, Luipy).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami").set_defaults(func=cmd_whoami)
    sub.add_parser("capabilities").set_defaults(func=cmd_capabilities)

    d = sub.add_parser("doctor", help="Validate API + Helio-3 access")
    _add_package(d)
    d.set_defaults(func=cmd_doctor)

    apps = sub.add_parser("apps", help="List accessible apps")
    apps.add_argument("--refresh", action="store_true")
    apps.set_defaults(func=cmd_apps)

    rel = sub.add_parser("releases", help="Release filter options / serving versionCodes")
    _add_package(rel)
    rel.add_argument("--refresh", action="store_true")
    rel.set_defaults(func=cmd_releases)

    meta = sub.add_parser("metric-set", help="GET metric-set metadata + freshness")
    _add_package(meta)
    meta.add_argument(
        "--metric-set",
        required=True,
        choices=sorted(METRIC_SETS.keys()),
    )
    meta.add_argument("--refresh", action="store_true")
    meta.set_defaults(func=cmd_metric_meta)

    q = sub.add_parser("query", help="Query a vitals metric set")
    _add_package(q)
    _add_range(q)
    _add_filters(q)
    q.add_argument("--metric-set", required=True, choices=sorted(METRIC_SETS.keys()))
    q.add_argument("--metrics", default="", help="Comma list override")
    q.add_argument(
        "--dimensions",
        default="",
        help="Comma list: versionCode,apiLevel,deviceModel,…",
    )
    q.add_argument(
        "--aggregation",
        default="DAILY",
        choices=("DAILY", "HOURLY"),
    )
    q.add_argument("--limit", type=int, default=100, help="pageSize")
    q.add_argument("--refresh", action="store_true")
    q.set_defaults(func=cmd_query)

    # Convenience aliases
    for alias, ms in (("crash", "crash"), ("anr", "anr")):
        sp = sub.add_parser(alias, help=f"Alias for query --metric-set {ms}")
        _add_package(sp)
        _add_range(sp)
        _add_filters(sp)
        sp.add_argument("--metrics", default="")
        sp.add_argument("--dimensions", default="")
        sp.add_argument("--aggregation", default="DAILY", choices=("DAILY", "HOURLY"))
        sp.add_argument("--limit", type=int, default=100)
        sp.add_argument("--refresh", action="store_true")
        sp.set_defaults(func=cmd_query, metric_set=ms)

    iss = sub.add_parser("issues", help="Search error issues")
    _add_package(iss)
    _add_range(iss)
    _add_filters(iss)
    iss.add_argument("--limit", type=int, default=25)
    iss.add_argument("--refresh", action="store_true")
    iss.set_defaults(func=cmd_issues)

    rep = sub.add_parser("reports", help="Search error reports (stack traces)")
    _add_package(rep)
    _add_range(rep)
    _add_filters(rep)
    rep.add_argument("--limit", type=int, default=10)
    rep.add_argument("--summary", action="store_true", help="Truncate reportText")
    rep.add_argument("--refresh", action="store_true")
    rep.set_defaults(func=cmd_reports)

    an = sub.add_parser("anomalies", help="List vitals anomalies")
    _add_package(an)
    an.add_argument("--refresh", action="store_true")
    an.set_defaults(func=cmd_anomalies)

    cmp_ = sub.add_parser("compare", help="Compare two versionCodes for a metric set")
    _add_package(cmp_)
    _add_range(cmp_)
    cmp_.add_argument("--metric-set", default="crash", choices=sorted(METRIC_SETS.keys()))
    cmp_.add_argument("--version-a", required=True)
    cmp_.add_argument("--version-b", required=True)
    cmp_.add_argument("--refresh", action="store_true")
    cmp_.set_defaults(func=cmd_compare)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ApiError as exc:
        print(f"ERROR\t{exc.kind}\t{exc.message}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
