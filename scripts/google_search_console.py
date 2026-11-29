#!/usr/bin/env python3
"""Maestro Google Search Console CLI.

Reuses Maestro Google Cloud service-account credentials with Webmasters
OAuth scopes. Prefer official Search Console / Webmasters REST APIs.
Never prints credentials, private keys, or access tokens.

Default validation properties (Luipy grants):
  sc-domain:ldeluipy.es
  sc-domain:serralleriasolidaria.cat

Safety:
  - Reads use scope webmasters.readonly.
  - Mutations (sitemap submit/delete, site add/delete) require --yes and
    the write scope; protected properties (serralleria) refuse mutations.
  - Never take actions that create real economic cost (no billing / paid APIs).
  - Do not spam quotas (cache + bounded retries).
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

WEBMASTERS_BASE = "https://www.googleapis.com/webmasters/v3"
INSPECT_URL = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
SCOPE_READONLY = "https://www.googleapis.com/auth/webmasters.readonly"
SCOPE_WRITE = "https://www.googleapis.com/auth/webmasters"
CACHE_DIR = gc.CACHE_DIR / "searchconsole"
MAX_RETRIES = gc.MAX_RETRIES
BACKOFF_BASE_SEC = gc.BACKOFF_BASE_SEC
SITES_CACHE_TTL_SEC = 300
ANALYTICS_CACHE_TTL_SEC = 600

# Never mutate these during normal ops (Luipy hard ask).
PROTECTED_SITE_MARKERS = (
    "serralleriasolidaria.cat",
    "serralleria",
)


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
    if "private_key" not in data or "client_email" not in data:
        raise SystemExit("Service-account JSON missing private_key/client_email")
    return data


def _token_cache_path(scope: str) -> Path:
    tag = "readonly" if "readonly" in scope else "write"
    return CACHE_DIR / f"webmasters_{tag}_token.json"


def access_token(scope: str, *, force_refresh: bool = False) -> str:
    """JWT bearer token for Webmasters / Search Console. Never print/log."""
    _ensure_cache()
    path = _token_cache_path(scope)
    if not force_refresh and path.is_file():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            exp = float(cached.get("expires_at", 0))
            tok = cached.get("access_token")
            if tok and time.time() < exp - 60:
                return str(tok)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass

    sa = _sa_info()
    now = int(time.time())
    assertion = jwt.encode(
        {
            "iss": sa["client_email"],
            "scope": scope,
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
    expires_in = int(payload.get("expires_in") or 3600)
    path.write_text(
        json.dumps(
            {
                "expires_at": time.time() + expires_in,
                "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
                "scope": scope,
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


def _permission_hint(status: int, body: str) -> str | None:
    low = body.lower()
    if status in (401, 403) or "insufficient" in low or "permission" in low:
        return (
            "Search Console permission missing for this service account / property. "
            "In Search Console → Settings → Users, add "
            "maestro@maestro-agent-516111.iam.gserviceaccount.com "
            "(Full or Restricted as needed)."
        )
    if "access_token_scope_insufficient" in low:
        return "Token lacks webmasters scope (use readonly for reads, write for mutations)."
    return None


def api_request(
    method: str,
    url: str,
    *,
    scope: str = SCOPE_READONLY,
    body: dict[str, Any] | None = None,
    retries: int = MAX_RETRIES,
) -> tuple[int, Any]:
    token = access_token(scope)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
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
                if not raw.strip():
                    return resp.status, None
                return resp.status, json.loads(raw)
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            last_body = exc.read().decode("utf-8", errors="replace")
            if attempt < retries and _is_transient(exc.code, last_body):
                time.sleep(BACKOFF_BASE_SEC * (2**attempt))
                if exc.code == 401:
                    access_token(scope, force_refresh=True)
                    token = access_token(scope)
                    headers["Authorization"] = f"Bearer {token}"
                continue
            hint = _permission_hint(exc.code, last_body)
            msg = f"Search Console HTTP {exc.code} {method} {url}: {last_body[:500]}"
            if hint:
                raise SystemExit(f"{msg}\nHint: {hint}") from exc
            raise SystemExit(msg) from exc
    raise SystemExit(f"Search Console failed after retries: HTTP {last_status}")


def enc_site(site_url: str) -> str:
    return urllib.parse.quote(site_url, safe="")


def is_protected_site(site_url: str) -> bool:
    low = site_url.lower()
    return any(m in low for m in PROTECTED_SITE_MARKERS)


def assert_mutable(site_url: str) -> None:
    if is_protected_site(site_url):
        raise SystemExit(
            f"Refusing mutation on protected property {site_url!r}. "
            "Luipy locked serralleria against sitemap/property changes."
        )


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


def _default_date_range(days: int = 7) -> tuple[str, str]:
    # Search Console data often lags ~2-3 days
    end = date.today() - timedelta(days=3)
    start = end - timedelta(days=max(1, days) - 1)
    return start.isoformat(), end.isoformat()


def resolve_site(args: argparse.Namespace) -> str:
    site = (getattr(args, "site", None) or "").strip()
    if site:
        return site
    raise SystemExit(
        "Missing --site (e.g. sc-domain:ldeluipy.es or sc-domain:serralleriasolidaria.cat). "
        "Run `sites` to list accessible properties."
    )


def cmd_whoami(_: argparse.Namespace) -> int:
    sa = _sa_info()
    print(f"account\t{sa['client_email']}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"scope_read\t{SCOPE_READONLY}")
    print(f"scope_write\t{SCOPE_WRITE}")
    access_token(SCOPE_READONLY)
    print("webmasters_readonly_token\tobtained")
    print("credentials\tset")
    return 0


def cmd_sites(args: argparse.Namespace) -> int:
    if not args.refresh:
        cached = _cache_get("sites", SITES_CACHE_TTL_SEC)
        if cached is not None:
            _print_json(cached)
            return 0
    _, data = api_request("GET", f"{WEBMASTERS_BASE}/sites")
    _cache_set("sites", data)
    _print_json(data)
    return 0


def cmd_site(args: argparse.Namespace) -> int:
    site = resolve_site(args)
    _, data = api_request("GET", f"{WEBMASTERS_BASE}/sites/{enc_site(site)}")
    _print_json(data)
    return 0


def cmd_sitemaps_list(args: argparse.Namespace) -> int:
    site = resolve_site(args)
    cache_key = f"sitemaps_{enc_site(site)}"
    if not args.refresh:
        cached = _cache_get(cache_key, SITES_CACHE_TTL_SEC)
        if cached is not None:
            _print_json(cached)
            return 0
    url = f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/sitemaps"
    if args.sitemap_index:
        url += f"?sitemapIndex={urllib.parse.quote(args.sitemap_index, safe='')}"
    _, data = api_request("GET", url)
    _cache_set(cache_key, data)
    _print_json(data)
    return 0


def cmd_sitemaps_get(args: argparse.Namespace) -> int:
    site = resolve_site(args)
    feed = args.feed.strip()
    if not feed:
        raise SystemExit("Missing --feed (sitemap URL)")
    path = (
        f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/sitemaps/"
        f"{urllib.parse.quote(feed, safe='')}"
    )
    _, data = api_request("GET", path)
    _print_json(data)
    return 0


def cmd_sitemaps_submit(args: argparse.Namespace) -> int:
    site = resolve_site(args)
    assert_mutable(site)
    if not args.yes:
        raise SystemExit("Refusing sitemap submit without --yes")
    feed = args.feed.strip()
    if not feed:
        raise SystemExit("Missing --feed (sitemap URL)")
    path = (
        f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/sitemaps/"
        f"{urllib.parse.quote(feed, safe='')}"
    )
    status, data = api_request("PUT", path, scope=SCOPE_WRITE)
    print(f"submitted\t{feed}\tHTTP_{status}")
    if data is not None:
        _print_json(data)
    # invalidate list cache
    cache = CACHE_DIR / f"sitemaps_{enc_site(site)}.json"
    if cache.exists():
        cache.unlink()
    return 0


def cmd_sitemaps_delete(args: argparse.Namespace) -> int:
    site = resolve_site(args)
    assert_mutable(site)
    if not args.yes:
        raise SystemExit("Refusing sitemap delete without --yes")
    feed = args.feed.strip()
    if not feed:
        raise SystemExit("Missing --feed (sitemap URL)")
    path = (
        f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/sitemaps/"
        f"{urllib.parse.quote(feed, safe='')}"
    )
    status, _ = api_request("DELETE", path, scope=SCOPE_WRITE)
    print(f"deleted\t{feed}\tHTTP_{status}")
    cache = CACHE_DIR / f"sitemaps_{enc_site(site)}.json"
    if cache.exists():
        cache.unlink()
    return 0


def cmd_analytics(args: argparse.Namespace) -> int:
    site = resolve_site(args)
    start = args.start or ""
    end = args.end or ""
    if not start or not end:
        start, end = _default_date_range(args.days)
    dimensions = [d.strip() for d in (args.dimensions or "query").split(",") if d.strip()]
    body: dict[str, Any] = {
        "startDate": start,
        "endDate": end,
        "dimensions": dimensions,
        "rowLimit": max(1, min(args.limit, 25000)),
        "startRow": max(0, args.start_row),
        "type": args.type,
    }
    if args.data_state:
        body["dataState"] = args.data_state

    cache_key = (
        f"analytics_{enc_site(site)}_{start}_{end}_{'-'.join(dimensions)}_"
        f"{args.type}_{body['rowLimit']}_{body['startRow']}"
    )
    if not args.refresh:
        cached = _cache_get(cache_key, ANALYTICS_CACHE_TTL_SEC)
        if cached is not None:
            _print_json(cached)
            return 0

    url = f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/searchAnalytics/query"
    _, data = api_request("POST", url, body=body)
    if data is None:
        data = {"rows": []}
    _cache_set(cache_key, data)
    _print_json(data)
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    site = resolve_site(args)
    inspection_url = args.url.strip()
    if not inspection_url:
        raise SystemExit("Missing --url to inspect")
    body = {
        "inspectionUrl": inspection_url,
        "siteUrl": site,
        "languageCode": args.lang or "en-US",
    }
    _, data = api_request("POST", INSPECT_URL, body=body)
    _print_json(data)
    return 0


# Hard cap: never bulk-inspect (GSC ban risk).
AUDIT_INSPECT_HARD_CAP = 10
AUDIT_FETCH_TIMEOUT_SEC = 20
AUDIT_UA = "MaestroGSCAudit/1.0"


def _http_get_bytes(url: str, *, timeout: int = AUDIT_FETCH_TIMEOUT_SEC) -> tuple[str, int, bytes, dict[str, str]]:
    req = urllib.request.Request(url, headers={"User-Agent": AUDIT_UA}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        headers = {k: v for k, v in resp.headers.items()}
        return resp.geturl(), int(resp.status), resp.read(), headers


def _extract_sitemap_locs(xml_text: str) -> list[str]:
    # Minimal parse; sitemap XML is flat enough for <loc>.
    import re

    return [u.strip() for u in re.findall(r"<loc>\s*([^<]+)\s*</loc>", xml_text) if u.strip()]


def _parse_html_signals(html: str) -> dict[str, Any]:
    import re

    head = html[:120000]
    robots: list[str] = []
    for m in re.finditer(
        r'<meta[^>]+name=["\'](robots|googlebot)["\'][^>]*content=["\']([^"\']*)["\']',
        head,
        re.I,
    ):
        robots.append(f"{m.group(1).lower()}={m.group(2)}")
    for m in re.finditer(
        r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*name=["\'](robots|googlebot)["\']',
        head,
        re.I,
    ):
        robots.append(f"{m.group(2).lower()}={m.group(1)}")
    canons = re.findall(
        r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
        head,
        re.I,
    )
    if not canons:
        canons = re.findall(
            r'<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\']canonical["\']',
            head,
            re.I,
        )
    noindex = any("noindex" in r.lower() for r in robots)
    return {
        "robots_meta": robots,
        "canonical": canons[0] if canons else "",
        "noindex_meta": noindex,
    }


def _norm_url(u: str) -> str:
    return (u or "").strip().rstrip("/")


def _audit_classify(row: dict[str, Any]) -> tuple[str, str]:
    """Return (action, reason_code). action: KEEP|FIX|IGNORE|CHECK."""
    if row.get("error"):
        return "CHECK", "fetch_error"
    if row.get("noindex_meta") or row.get("noindex_header"):
        # Intentional for app/utility paths is common; still surface.
        path = urllib.parse.urlparse(row.get("final") or row.get("url") or "").path
        if path.rstrip("/").endswith("/play") or path.rstrip("/").endswith("404"):
            return "IGNORE", "noindex_intentional_likely"
        return "FIX", "excluded_by_noindex"
    if not row.get("canonical"):
        return "FIX", "missing_canonical"
    canon = _norm_url(str(row.get("canonical")))
    final = _norm_url(str(row.get("final") or row.get("url") or ""))
    if canon and final and canon != final:
        # Alternate with canonical pointing elsewhere = often healthy.
        return "IGNORE", "alternate_with_canonical"
    return "KEEP", "ok"


def cmd_audit(args: argparse.Namespace) -> int:
    """Local sitemap/HTML audit (+ optional capped URL Inspection).

    Does **not** replace GSC Page-indexing report (Google has no API for that).
    """
    site = resolve_site(args)
    inspect_limit = max(0, min(int(args.inspect_limit), AUDIT_INSPECT_HARD_CAP))
    max_urls = max(1, min(int(args.max_urls), 200))

    # Discover sitemaps via API (1 call).
    sm_url = f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/sitemaps"
    _, sm_data = api_request("GET", sm_url)
    feeds = [
        str(s.get("path") or "").strip()
        for s in ((sm_data or {}).get("sitemap") or [])
        if str(s.get("path") or "").strip()
    ]
    if not feeds:
        raise SystemExit(f"No sitemaps listed for {site}")

    urls: list[str] = []
    seen: set[str] = set()
    for feed in feeds:
        try:
            _, _, raw, _ = _http_get_bytes(feed)
            for loc in _extract_sitemap_locs(raw.decode("utf-8", "replace")):
                if loc not in seen:
                    seen.add(loc)
                    urls.append(loc)
        except Exception as exc:  # noqa: BLE001 - report and continue other feeds
            print(f"warn\tsitemap_fetch\t{feed}\t{exc}", file=sys.stderr)

    urls = urls[:max_urls]
    rows: list[dict[str, Any]] = []
    for url in urls:
        row: dict[str, Any] = {"url": url}
        try:
            final, status, body, headers = _http_get_bytes(url)
            row.update({"final": final, "status": status})
            xrobots = headers.get("X-Robots-Tag") or headers.get("x-robots-tag") or ""
            row["noindex_header"] = "noindex" in xrobots.lower()
            if xrobots:
                row["x_robots_tag"] = xrobots
            ctype = (headers.get("Content-Type") or "").lower()
            sniff = body.lstrip()[:64].lower()
            looks_html = "html" in ctype or sniff.startswith((b"<!doctype", b"<html", b"<head"))
            if looks_html:
                signals = _parse_html_signals(body.decode("utf-8", "replace"))
                row.update(signals)
            else:
                row["canonical"] = ""
                row["robots_meta"] = []
                row["noindex_meta"] = False
            row["redirected"] = _norm_url(final) != _norm_url(url)
        except Exception as exc:  # noqa: BLE001
            row["error"] = str(exc)[:200]
        action, reason = _audit_classify(row)
        row["action"] = action
        row["reason"] = reason
        rows.append(row)

    # Optional capped inspect only for FIX/CHECK rows.
    to_inspect = [
        r for r in rows if r.get("action") in ("FIX", "CHECK") and not r.get("error")
    ][:inspect_limit]
    for r in to_inspect:
        target = r.get("final") or r.get("url")
        try:
            _, data = api_request(
                "POST",
                INSPECT_URL,
                body={
                    "inspectionUrl": target,
                    "siteUrl": site,
                    "languageCode": args.lang or "en-US",
                },
            )
            idx = ((data or {}).get("inspectionResult") or {}).get("indexStatusResult") or {}
            r["inspect"] = {
                "coverageState": idx.get("coverageState"),
                "verdict": idx.get("verdict"),
                "indexingState": idx.get("indexingState"),
                "robotsTxtState": idx.get("robotsTxtState"),
                "pageFetchState": idx.get("pageFetchState"),
            }
        except SystemExit as exc:
            r["inspect_error"] = str(exc)[:240]
            break  # stop further inspect on failure (no spam)

    summary: dict[str, int] = {}
    for r in rows:
        summary[r.get("reason") or "unknown"] = summary.get(r.get("reason") or "unknown", 0) + 1

    out = {
        "site": site,
        "sitemap_feeds": feeds,
        "url_count": len(rows),
        "inspect_attempted": len(to_inspect),
        "inspect_limit": inspect_limit,
        "summary": summary,
        "note": (
            "Local sitemap/HTML audit. Does not replace GSC Page-indexing UI. "
            "Google has no public API for reason→URL example lists."
        ),
        "rows": rows,
    }
    if args.json:
        _print_json(out)
    else:
        print(f"site\t{site}")
        print(f"urls\t{len(rows)}\tinspect\t{len(to_inspect)}/{inspect_limit}")
        for k, v in sorted(summary.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"summary\t{k}\t{v}")
        print("action\treason\turl\tdetail")
        for r in rows:
            if r.get("action") == "KEEP" and not args.verbose:
                continue
            detail = r.get("error") or r.get("canonical") or ";".join(r.get("robots_meta") or [])
            if r.get("inspect"):
                detail = f"{detail} | inspect={r['inspect'].get('coverageState')}"
            print(
                f"{r.get('action')}\t{r.get('reason')}\t{r.get('url')}\t{detail}"
            )
    return 0


def cmd_capabilities(_: argparse.Namespace) -> int:
    rows = [
        ("whoami", "yes", "SA + readonly token"),
        ("sites", "yes", "List accessible properties"),
        ("site", "yes", "Get one property permission"),
        ("analytics", "yes", "Search Analytics query (read)"),
        ("inspect", "yes", "URL Inspection index:inspect"),
        (
            "audit",
            "yes",
            "Sitemap/HTML audit + optional capped inspect (not Page-indexing report)",
        ),
        ("sitemaps list/get", "yes", "List/get submitted sitemaps"),
        ("sitemaps submit/delete", "gated", "Requires --yes; blocked on serralleria"),
        ("sites add/delete", "no", "Not implemented (avoid property churn)"),
        ("page-indexing report", "no", "Google UI only; no public API"),
    ]
    print("command\tsupported\tnotes")
    for a, b, c in rows:
        print(f"{a}\t{b}\t{c}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    errors: list[str] = []
    try:
        cmd_whoami(argparse.Namespace())
    except SystemExit as exc:
        errors.append(f"whoami: {exc}")

    try:
        proc = gc.run_gcloud(
            [
                "services",
                "list",
                "--enabled",
                f"--project={gc.project_id()}",
                "--filter=config.name:searchconsole.googleapis.com",
                "--format=value(config.name)",
            ]
        )
        enabled = "searchconsole.googleapis.com" in (proc.stdout or "")
        print(
            f"api\tsearchconsole.googleapis.com\t{'ENABLED' if enabled else 'MISSING'}"
        )
        if not enabled:
            errors.append("searchconsole API not enabled")
    except SystemExit as exc:
        errors.append(f"api: {exc}")

    try:
        _, data = api_request("GET", f"{WEBMASTERS_BASE}/sites")
        entries = (data or {}).get("siteEntry") or []
        print(f"sites\tcount={len(entries)}")
        for e in entries:
            print(f"site\t{e.get('siteUrl')}\t{e.get('permissionLevel')}")
        want = {
            "sc-domain:ldeluipy.es",
            "sc-domain:serralleriasolidaria.cat",
        }
        have = {e.get("siteUrl") for e in entries}
        missing = sorted(want - have)
        if missing:
            errors.append(f"expected properties missing: {missing}")
    except SystemExit as exc:
        errors.append(f"sites: {exc}")
        entries = []

    start, end = _default_date_range(7)
    for site in (
        "sc-domain:ldeluipy.es",
        "sc-domain:serralleriasolidaria.cat",
    ):
        try:
            url = f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/sitemaps"
            _, sm = api_request("GET", url)
            n = len((sm or {}).get("sitemap") or [])
            print(f"probe\tsitemaps\t{site}\tcount={n}")
        except SystemExit as exc:
            errors.append(f"sitemaps {site}: {exc}")
            print(f"probe\tsitemaps\t{site}\tFAIL")

        try:
            aurl = f"{WEBMASTERS_BASE}/sites/{enc_site(site)}/searchAnalytics/query"
            _, an = api_request(
                "POST",
                aurl,
                body={
                    "startDate": start,
                    "endDate": end,
                    "dimensions": ["query"],
                    "rowLimit": 3,
                    "type": "web",
                },
            )
            rows = (an or {}).get("rows") or []
            print(f"probe\tanalytics\t{site}\trows={len(rows)}")
        except SystemExit as exc:
            errors.append(f"analytics {site}: {exc}")
            print(f"probe\tanalytics\t{site}\tFAIL")

        try:
            domain = site.split(":", 1)[1]
            inspect_url = f"https://{domain}/"
            _, ir = api_request(
                "POST",
                INSPECT_URL,
                body={
                    "inspectionUrl": inspect_url,
                    "siteUrl": site,
                    "languageCode": "en-US",
                },
            )
            idx = ((ir or {}).get("inspectionResult") or {}).get("indexStatusResult") or {}
            print(
                f"probe\tinspect\t{site}\t"
                f"{idx.get('coverageState')}\t{idx.get('verdict')}"
            )
        except SystemExit as exc:
            errors.append(f"inspect {site}: {exc}")
            print(f"probe\tinspect\t{site}\tFAIL")

    print("limits\tread_validation_only\tno_sitemap_mutate\tserralleria_protected")
    print("protected\tserralleriasolidaria.cat\tmutations_refused")
    if errors:
        print("doctor\tFAIL")
        for e in errors:
            print(f"error\t{e}")
        return 1
    print("doctor\tOK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="google_search_console.py",
        description="Maestro Google Search Console CLI",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami", help="SA + token check").set_defaults(func=cmd_whoami)
    sub.add_parser("doctor", help="Validate API + both known properties").set_defaults(
        func=cmd_doctor
    )
    sub.add_parser("capabilities", help="Supported operations").set_defaults(
        func=cmd_capabilities
    )

    sites = sub.add_parser("sites", help="List accessible properties")
    sites.add_argument("--refresh", action="store_true")
    sites.set_defaults(func=cmd_sites)

    site = sub.add_parser("site", help="Get one property")
    site.add_argument("--site", required=True)
    site.set_defaults(func=cmd_site)

    analytics = sub.add_parser("analytics", help="Search Analytics query")
    analytics.add_argument("--site", required=True)
    analytics.add_argument("--start", default="", help="YYYY-MM-DD")
    analytics.add_argument("--end", default="", help="YYYY-MM-DD")
    analytics.add_argument("--days", type=int, default=7, help="Window if start/end omitted")
    analytics.add_argument(
        "--dimensions",
        default="query",
        help="Comma list: query,page,country,device,date",
    )
    analytics.add_argument("--limit", type=int, default=25)
    analytics.add_argument("--start-row", type=int, default=0)
    analytics.add_argument("--type", default="web", help="web|image|video|news|discover|googleNews")
    analytics.add_argument("--data-state", default="", help="all|final (optional)")
    analytics.add_argument("--refresh", action="store_true")
    analytics.set_defaults(func=cmd_analytics)

    inspect = sub.add_parser("inspect", help="URL Inspection")
    inspect.add_argument("--site", required=True)
    inspect.add_argument("--url", required=True, help="Fully-qualified URL under the property")
    inspect.add_argument("--lang", default="en-US")
    inspect.set_defaults(func=cmd_inspect)

    audit = sub.add_parser(
        "audit",
        help="Sitemap/HTML audit (+ optional capped inspect). Not Page-indexing report.",
    )
    audit.add_argument("--site", required=True)
    audit.add_argument(
        "--max-urls",
        type=int,
        default=80,
        help="Max sitemap URLs to fetch locally (cap 200)",
    )
    audit.add_argument(
        "--inspect-limit",
        type=int,
        default=0,
        help=f"Optional URL Inspection for FIX/CHECK rows only (cap {AUDIT_INSPECT_HARD_CAP})",
    )
    audit.add_argument("--lang", default="en-US")
    audit.add_argument("--json", action="store_true", help="Full JSON dump")
    audit.add_argument(
        "--verbose",
        action="store_true",
        help="Include KEEP rows in text output",
    )
    audit.set_defaults(func=cmd_audit)

    sm = sub.add_parser("sitemaps", help="Sitemap list/get/submit/delete")
    sm_sub = sm.add_subparsers(dest="sitemaps_cmd", required=True)

    sml = sm_sub.add_parser("list", help="List sitemaps (read)")
    sml.add_argument("--site", required=True)
    sml.add_argument("--sitemap-index", default="")
    sml.add_argument("--refresh", action="store_true")
    sml.set_defaults(func=cmd_sitemaps_list)

    smg = sm_sub.add_parser("get", help="Get one sitemap (read)")
    smg.add_argument("--site", required=True)
    smg.add_argument("--feed", required=True)
    smg.set_defaults(func=cmd_sitemaps_get)

    sms = sm_sub.add_parser("submit", help="Submit sitemap (write; blocked on serralleria)")
    sms.add_argument("--site", required=True)
    sms.add_argument("--feed", required=True)
    sms.add_argument("--yes", action="store_true")
    sms.set_defaults(func=cmd_sitemaps_submit)

    smd = sm_sub.add_parser("delete", help="Delete sitemap (write; blocked on serralleria)")
    smd.add_argument("--site", required=True)
    smd.add_argument("--feed", required=True)
    smd.add_argument("--yes", action="store_true")
    smd.set_defaults(func=cmd_sitemaps_delete)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
