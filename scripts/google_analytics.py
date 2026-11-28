#!/usr/bin/env python3
"""Maestro Google Analytics GA4 CLI (Luipy / google-luipy).

Read-only. Reuses Maestro Google Cloud service-account credentials with
``analytics.readonly``. Never prints credentials or tokens.

Hard rules: Luipy only, no real spend, no API spam (stop on hard failure),
never modify GA4/GTM/events/conversions/settings.
"""

from __future__ import annotations

import argparse
import json
import os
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

ADMIN_BASE = "https://analyticsadmin.googleapis.com/v1beta"
DATA_BASE = "https://analyticsdata.googleapis.com/v1beta"
SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
REGISTRY_PATH = Path("/root/bots/maestro/config/google/ga4_properties.json")
CACHE_DIR = gc.CACHE_DIR / "analytics"
MAX_RETRIES = gc.MAX_RETRIES
BACKOFF_BASE_SEC = gc.BACKOFF_BASE_SEC
PROPS_CACHE_TTL = 300
REPORT_CACHE_TTL = 300

# Preset report shapes (dimensions + metrics)
PRESETS: dict[str, dict[str, list[str]]] = {
    "traffic": {
        "dimensions": ["date"],
        "metrics": ["sessions", "totalUsers", "newUsers", "engagedSessions", "bounceRate"],
    },
    "acquisition": {
        "dimensions": ["sessionDefaultChannelGroup", "sessionSource", "sessionMedium"],
        "metrics": ["sessions", "totalUsers", "engagedSessions"],
    },
    "pages": {
        "dimensions": ["pagePath", "pageTitle"],
        "metrics": ["screenPageViews", "sessions", "averageSessionDuration"],
    },
    "events": {
        "dimensions": ["eventName"],
        "metrics": ["eventCount", "totalUsers"],
    },
    "ecommerce": {
        # item-scoped metrics only (purchaseRevenue is incompatible with itemName)
        "dimensions": ["itemName"],
        "metrics": [
            "itemsViewed",
            "itemsAddedToCart",
            "itemsPurchased",
            "itemRevenue",
        ],
    },
    "realtime": {
        "dimensions": ["unifiedScreenName", "country"],
        "metrics": ["activeUsers"],
    },
}


def _ensure_cache() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(gc.SECRETS_DIR, 0o700)
        os.chmod(gc.CACHE_DIR, 0o700)
        os.chmod(CACHE_DIR, 0o700)
    except OSError:
        pass


def _sa_info() -> dict[str, Any]:
    env = gc.runtime_env()
    path = Path(env["GOOGLE_APPLICATION_CREDENTIALS"])
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("type") != "service_account":
        raise SystemExit("Credentials are not a service-account JSON")
    return data


def access_token(*, force_refresh: bool = False) -> str:
    _ensure_cache()
    path = CACHE_DIR / "analytics_readonly_token.json"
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


def _hint(status: int, body: str) -> str | None:
    low = body.lower()
    if status in (401, 403) or "permission" in low:
        return (
            "GA4 access missing for the service account. In GA Admin → Property "
            "access management, add maestro@maestro-agent-516111.iam.gserviceaccount.com "
            "as Viewer (property or account). Then re-run `properties`."
        )
    if "billing" in low:
        return "Billing-related failure. Do not enable billing (no real spend)."
    return None


def api_request(
    method: str,
    url: str,
    *,
    body: dict[str, Any] | None = None,
    retries: int = MAX_RETRIES,
) -> tuple[int, Any]:
    token = access_token()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    last_status = 0
    last_body = ""
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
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
            hint = _hint(exc.code, last_body)
            msg = f"GA HTTP {exc.code} {method} {url}: {last_body[:500]}"
            if hint:
                raise SystemExit(f"{msg}\nHint: {hint}") from exc
            raise SystemExit(msg) from exc
    raise SystemExit(f"GA API failed after retries: HTTP {last_status}")


def _cache_get(key: str, ttl: int) -> Any | None:
    _ensure_cache()
    path = CACHE_DIR / f"{key}.json"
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
    path = CACHE_DIR / f"{key}.json"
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


def load_registry() -> list[dict[str, Any]]:
    if not REGISTRY_PATH.is_file():
        return []
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    props = raw.get("properties") if isinstance(raw, dict) else []
    return [p for p in props if isinstance(p, dict)]


def normalize_property_id(value: str) -> str:
    v = value.strip()
    if not v:
        return ""
    if v.startswith("properties/"):
        return v
    if v.isdigit():
        return f"properties/{v}"
    return v


def fetch_account_summaries(*, refresh: bool = False) -> dict[str, Any]:
    if not refresh:
        cached = _cache_get("account_summaries", PROPS_CACHE_TTL)
        if cached is not None:
            return cached
    _, data = api_request("GET", f"{ADMIN_BASE}/accountSummaries?pageSize=200")
    _cache_set("account_summaries", data or {})
    return data or {}


def discovered_properties(*, refresh: bool = False) -> list[dict[str, Any]]:
    summaries = fetch_account_summaries(refresh=refresh)
    out: list[dict[str, Any]] = []
    for acc in summaries.get("accountSummaries") or []:
        account = acc.get("account")
        account_name = acc.get("displayName")
        for p in acc.get("propertySummaries") or []:
            out.append(
                {
                    "property": p.get("property"),
                    "display_name": p.get("displayName"),
                    "property_type": p.get("propertyType"),
                    "account": account,
                    "account_name": account_name,
                    "source": "accountSummaries",
                }
            )
    return out


def merged_property_catalog(*, refresh: bool = False) -> list[dict[str, Any]]:
    """API discovery + local registry (measurement_id / aliases)."""
    by_key: dict[str, dict[str, Any]] = {}
    for p in discovered_properties(refresh=refresh):
        key = normalize_property_id(str(p.get("property") or ""))
        if key:
            by_key[key] = dict(p)
    for p in load_registry():
        key = normalize_property_id(str(p.get("property") or ""))
        entry = {
            "property": key or None,
            "display_name": p.get("display_name"),
            "measurement_id": p.get("measurement_id"),
            "aliases": p.get("aliases") or [],
            "notes": p.get("notes"),
            "source": "registry",
        }
        if key and key in by_key:
            by_key[key].update({k: v for k, v in entry.items() if v})
            by_key[key]["source"] = "accountSummaries+registry"
        elif key:
            by_key[key] = entry
        else:
            # registry stub without numeric id
            stub_key = f"measurement:{(p.get('measurement_id') or p.get('display_name') or 'unknown')}"
            by_key[stub_key] = entry
    return list(by_key.values())


def resolve_property(ref: str, *, refresh: bool = False) -> str:
    """Resolve --property id/name/alias/measurement to properties/N."""
    env = gc.load_env()
    ref = (ref or "").strip() or (
        env.get("GOOGLE_ANALYTICS_PROPERTY_ID")
        or os.environ.get("GOOGLE_ANALYTICS_PROPERTY_ID")
        or ""
    ).strip()
    if not ref:
        # default: first discovered, else serralleria registry if id known
        catalog = merged_property_catalog(refresh=refresh)
        for p in catalog:
            pid = normalize_property_id(str(p.get("property") or ""))
            if pid.startswith("properties/"):
                name = (p.get("display_name") or "").lower()
                if "serrall" in name or "solid" in name:
                    return pid
        for p in catalog:
            pid = normalize_property_id(str(p.get("property") or ""))
            if pid.startswith("properties/"):
                return pid
        raise SystemExit(
            "No GA4 property id. Pass --property properties/NNNN, set "
            "GOOGLE_ANALYTICS_PROPERTY_ID, or fix SA Viewer so `properties` lists "
            "accountSummaries. Serralleria measurement id G-TS9QP8HY4H is known "
            "but Admin discovery returned empty."
        )

    norm = normalize_property_id(ref)
    if norm.startswith("properties/") and norm.split("/", 1)[1].isdigit():
        return norm

    blob = ref.casefold()
    for p in merged_property_catalog(refresh=refresh):
        pid = normalize_property_id(str(p.get("property") or ""))
        names = [
            str(p.get("display_name") or ""),
            str(p.get("measurement_id") or ""),
            *(p.get("aliases") or []),
        ]
        if any(blob == n.casefold() or blob in n.casefold() for n in names if n):
            if pid.startswith("properties/"):
                return pid
            raise SystemExit(
                f"Matched {p.get('display_name')!r} / {p.get('measurement_id')} but "
                f"numeric property id is missing. Set config/google/ga4_properties.json "
                f"`property` to properties/NNNN (from GA Admin URL …/pNNNN/…) or "
                f"GOOGLE_ANALYTICS_PROPERTY_ID."
            )
    raise SystemExit(f"Unknown GA4 property ref: {ref!r}. Run `properties` first.")


def default_dates(days: int = 7) -> tuple[str, str]:
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=max(1, days) - 1)
    return start.isoformat(), end.isoformat()


def run_report(
    property_id: str,
    *,
    start: str,
    end: str,
    dimensions: list[str],
    metrics: list[str],
    limit: int = 25,
    compare_start: str = "",
    compare_end: str = "",
    refresh: bool = False,
) -> dict[str, Any]:
    ranges = [{"startDate": start, "endDate": end, "name": "current"}]
    if compare_start and compare_end:
        ranges.append(
            {"startDate": compare_start, "endDate": compare_end, "name": "previous"}
        )
    body: dict[str, Any] = {
        "dateRanges": ranges,
        "dimensions": [{"name": d} for d in dimensions],
        "metrics": [{"name": m} for m in metrics],
        "limit": max(1, min(limit, 100000)),
    }
    cache_key = (
        f"report_{property_id.replace('/', '_')}_{start}_{end}_"
        f"{'-'.join(dimensions)}_{'-'.join(metrics)}_{limit}"
    )
    if compare_start:
        cache_key += f"_{compare_start}_{compare_end}"
    if not refresh:
        cached = _cache_get(cache_key, REPORT_CACHE_TTL)
        if cached is not None:
            return cached
    url = f"{DATA_BASE}/{property_id}:runReport"
    _, data = api_request("POST", url, body=body)
    _cache_set(cache_key, data or {})
    return data or {}


def run_realtime(
    property_id: str,
    *,
    dimensions: list[str],
    metrics: list[str],
    limit: int = 25,
) -> dict[str, Any]:
    # Realtime: do not cache aggressively (short TTL still ok 30s)
    cache_key = f"rt_{property_id.replace('/', '_')}_{'-'.join(dimensions)}"
    cached = _cache_get(cache_key, 30)
    if cached is not None:
        return cached
    body = {
        "dimensions": [{"name": d} for d in dimensions],
        "metrics": [{"name": m} for m in metrics],
        "limit": max(1, min(limit, 10000)),
    }
    url = f"{DATA_BASE}/{property_id}:runRealtimeReport"
    _, data = api_request("POST", url, body=body)
    _cache_set(cache_key, data or {})
    return data or {}


def cmd_whoami(_: argparse.Namespace) -> int:
    sa = _sa_info()
    print(f"account\t{sa['client_email']}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"scope\t{SCOPE}")
    access_token()
    print("analytics_readonly_token\tobtained")
    print("mode\tread_only")
    print("ownership\tLuipy_only\tgoogle-luipy")
    print("limits\tno_real_spend\tno_api_spam\tno_ga4_mutate")
    return 0


def cmd_properties(args: argparse.Namespace) -> int:
    data = {
        "account_summaries": fetch_account_summaries(refresh=bool(args.refresh)),
        "catalog": merged_property_catalog(refresh=bool(args.refresh)),
    }
    _print_json(data)
    return 0


def cmd_metadata(args: argparse.Namespace) -> int:
    prop = resolve_property(args.property, refresh=False)
    _, data = api_request("GET", f"{DATA_BASE}/{prop}/metadata")
    _print_json(data)
    return 0


def _parse_dim_metric(args: argparse.Namespace, preset: str) -> tuple[list[str], list[str]]:
    base = PRESETS[preset]
    dims = (
        [d.strip() for d in args.dimensions.split(",") if d.strip()]
        if getattr(args, "dimensions", "")
        else list(base["dimensions"])
    )
    mets = (
        [m.strip() for m in args.metrics.split(",") if m.strip()]
        if getattr(args, "metrics", "")
        else list(base["metrics"])
    )
    return dims, mets


def _date_args(args: argparse.Namespace) -> tuple[str, str, str, str]:
    start = args.start or ""
    end = args.end or ""
    if not start or not end:
        start, end = default_dates(args.days)
    c_start = c_end = ""
    if args.compare:
        # previous equal-length window ending day before start
        s = date.fromisoformat(start)
        e = date.fromisoformat(end)
        length = (e - s).days + 1
        c_end = (s - timedelta(days=1)).isoformat()
        c_start = (s - timedelta(days=length)).isoformat()
    return start, end, c_start, c_end


def _run_preset(args: argparse.Namespace, preset: str) -> int:
    prop = resolve_property(args.property)
    dims, mets = _parse_dim_metric(args, preset)
    start, end, c_start, c_end = _date_args(args)
    if preset == "realtime":
        data = run_realtime(prop, dimensions=dims, metrics=mets, limit=args.limit)
    else:
        data = run_report(
            prop,
            start=start,
            end=end,
            dimensions=dims,
            metrics=mets,
            limit=args.limit,
            compare_start=c_start,
            compare_end=c_end,
            refresh=bool(args.refresh),
        )
    _print_json(data)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    return _run_preset(args, args.preset)


def cmd_doctor(args: argparse.Namespace) -> int:
    errors: list[str] = []
    try:
        cmd_whoami(argparse.Namespace())
    except SystemExit as exc:
        errors.append(f"whoami: {exc}")

    for api in ("analyticsdata.googleapis.com", "analyticsadmin.googleapis.com"):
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

    try:
        catalog = merged_property_catalog(refresh=True)
        discovered = [p for p in catalog if (p.get("source") or "").startswith("account")]
        print(f"properties\tdiscovered={len(discovered)}\tcatalog={len(catalog)}")
        for p in catalog:
            print(
                f"prop\t{p.get('property') or '-'}\t"
                f"{p.get('display_name')}\t"
                f"{p.get('measurement_id') or '-'}\t"
                f"{p.get('source')}"
            )
        if not discovered:
            errors.append(
                "accountSummaries empty — SA may lack Admin visibility; "
                "confirm Viewer on the GA4 property/account"
            )
    except SystemExit as exc:
        errors.append(f"properties: {exc}")

    # Try Serralleria report if resolvable
    try:
        prop = resolve_property(args.property or "serralleria")
        start, end = default_dates(7)
        data = run_report(
            prop,
            start=start,
            end=end,
            dimensions=["date"],
            metrics=["sessions", "totalUsers"],
            limit=7,
            refresh=True,
        )
        rows = data.get("rows") or []
        print(f"probe\trunReport\t{prop}\trows={len(rows)}")
        rt = run_realtime(
            prop,
            dimensions=["country"],
            metrics=["activeUsers"],
            limit=5,
        )
        print(f"probe\trealtime\trows={len(rt.get('rows') or [])}")
    except SystemExit as exc:
        print(f"probe\tserralleria\tBLOCKED\t{exc}")
        errors.append(f"serralleria validate: {exc}")

    print("limits\tread_only\tno_ga4_mutate\tno_real_spend\tno_api_spam")
    if errors:
        print("doctor\tFAIL")
        for e in errors:
            print(f"error\t{e}")
        return 1
    print("doctor\tOK")
    return 0


def cmd_capabilities(_: argparse.Namespace) -> int:
    rows = [
        ("whoami", "yes", "SA + readonly token"),
        ("properties", "yes", "Admin accountSummaries + local registry"),
        ("metadata", "yes", "Compatible dims/metrics for a property"),
        ("traffic/acquisition/pages/events/ecommerce", "yes", "runReport presets"),
        ("realtime", "yes", "runRealtimeReport"),
        ("report --compare", "yes", "Previous equal window"),
        ("custom --dimensions/--metrics", "yes", "On any preset command"),
        ("write/mutate GA4/GTM", "no", "Hard refuse — read-only skill"),
    ]
    print("command\tsupported\tnotes")
    for a, b, c in rows:
        print(f"{a}\t{b}\t{c}")
    return 0


def _add_report_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--property", default="", help="properties/N | name | alias | G-XXX")
    sp.add_argument("--start", default="", help="YYYY-MM-DD")
    sp.add_argument("--end", default="", help="YYYY-MM-DD")
    sp.add_argument("--days", type=int, default=7)
    sp.add_argument("--compare", action="store_true", help="Add previous equal range")
    sp.add_argument("--dimensions", default="", help="Comma list override")
    sp.add_argument("--metrics", default="", help="Comma list override")
    sp.add_argument("--limit", type=int, default=25)
    sp.add_argument("--refresh", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="google_analytics.py",
        description="Maestro GA4 CLI (read-only, Luipy google-luipy).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami").set_defaults(func=cmd_whoami)
    sub.add_parser("capabilities").set_defaults(func=cmd_capabilities)

    d = sub.add_parser("doctor", help="Read-only validation")
    d.add_argument("--property", default="")
    d.set_defaults(func=cmd_doctor)

    props = sub.add_parser("properties", help="List accessible + registry properties")
    props.add_argument("--refresh", action="store_true")
    props.set_defaults(func=cmd_properties)

    meta = sub.add_parser("metadata", help="Property metadata (dims/metrics)")
    meta.add_argument("--property", default="")
    meta.set_defaults(func=cmd_metadata)

    for name in ("traffic", "acquisition", "pages", "events", "ecommerce", "realtime"):
        sp = sub.add_parser(name, help=f"Preset report: {name}")
        _add_report_args(sp)
        sp.set_defaults(func=cmd_report, preset=name)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
