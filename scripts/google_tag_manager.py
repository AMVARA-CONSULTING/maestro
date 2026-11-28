#!/usr/bin/env python3
"""Maestro Google Tag Manager CLI (Luipy / google-luipy).

Read-only. Reuses Maestro Google Cloud service-account credentials with
``tagmanager.readonly``. Never prints credentials or tokens.

Hard rules: Luipy only, no real spend, no API spam (stop on hard failure),
never create/update/publish GTM entities.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import google_cloud as gc  # noqa: E402
import jwt  # noqa: E402

API_BASE = "https://tagmanager.googleapis.com/tagmanager/v2"
SCOPE = "https://www.googleapis.com/auth/tagmanager.readonly"
REGISTRY_PATH = Path("/root/bots/maestro/config/google/gtm_containers.json")
CACHE_DIR = gc.CACHE_DIR / "tagmanager"
MAX_RETRIES = gc.MAX_RETRIES
BACKOFF_BASE_SEC = gc.BACKOFF_BASE_SEC
LIST_CACHE_TTL = 300
ENTITY_CACHE_TTL = 300

GA4_TAG_TYPES = frozenset({"gaawe", "googtag", "awct", "sp", "html"})
CONSENT_KEY_HINTS = ("consent", "ad_storage", "analytics_storage", "ad_user_data", "ad_personalization")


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
    path = CACHE_DIR / "tagmanager_readonly_token.json"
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
            "GTM access missing for the service account. In Tag Manager Admin → "
            "User Management, add maestro@maestro-agent-516111.iam.gserviceaccount.com "
            "with read access to the account/container. Then re-run `containers`."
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
    if method.upper() not in ("GET", "HEAD"):
        raise SystemExit(
            f"Refused non-read HTTP method {method!r} — google-tag-manager is read-only"
        )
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
            msg = f"GTM HTTP {exc.code} {method} {url}: {last_body[:500]}"
            if hint:
                raise SystemExit(f"{msg}\nHint: {hint}") from exc
            raise SystemExit(msg) from exc
    raise SystemExit(f"GTM API failed after retries: HTTP {last_status}")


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


def load_registry() -> list[dict[str, Any]]:
    if not REGISTRY_PATH.is_file():
        return []
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    items = raw.get("containers") if isinstance(raw, dict) else []
    return [c for c in items if isinstance(c, dict)]


def normalize_container_path(value: str) -> str:
    v = value.strip()
    if not v:
        return ""
    if v.startswith("accounts/") and "/containers/" in v:
        # strip trailing /workspaces/N if present
        m = re.match(r"(accounts/\d+/containers/\d+)", v)
        return m.group(1) if m else v
    return v


def fetch_accounts(*, refresh: bool = False) -> list[dict[str, Any]]:
    if not refresh:
        cached = _cache_get("accounts", LIST_CACHE_TTL)
        if cached is not None:
            return list(cached)
    _, data = api_request("GET", f"{API_BASE}/accounts")
    accounts = list(data.get("account") or [])
    _cache_set("accounts", accounts)
    return accounts


def fetch_containers(account_path: str, *, refresh: bool = False) -> list[dict[str, Any]]:
    ap = account_path if account_path.startswith("accounts/") else f"accounts/{account_path}"
    key = f"containers_{ap.replace('/', '_')}"
    if not refresh:
        cached = _cache_get(key, LIST_CACHE_TTL)
        if cached is not None:
            return list(cached)
    _, data = api_request("GET", f"{API_BASE}/{ap}/containers")
    containers = list(data.get("container") or [])
    _cache_set(key, containers)
    return containers


def discovered_containers(*, refresh: bool = False) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for acc in fetch_accounts(refresh=refresh):
        ap = str(acc.get("path") or "")
        if not ap:
            continue
        for c in fetch_containers(ap, refresh=refresh):
            out.append(
                {
                    "path": c.get("path"),
                    "account": ap,
                    "account_name": acc.get("name"),
                    "container_id": c.get("containerId"),
                    "name": c.get("name"),
                    "public_id": c.get("publicId"),
                    "usage_context": c.get("usageContext"),
                    "source": "api",
                }
            )
    return out


def merged_container_catalog(*, refresh: bool = False) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for c in discovered_containers(refresh=refresh):
        key = normalize_container_path(str(c.get("path") or ""))
        if key:
            by_key[key] = dict(c)
    for c in load_registry():
        key = normalize_container_path(str(c.get("path") or c.get("container") or ""))
        entry = {
            "path": key or None,
            "account": c.get("account"),
            "name": c.get("name") or c.get("display_name"),
            "public_id": c.get("public_id") or c.get("publicId"),
            "measurement_id": c.get("measurement_id"),
            "aliases": c.get("aliases") or [],
            "notes": c.get("notes"),
            "source": "registry",
        }
        if key and key in by_key:
            merged = dict(by_key[key])
            for k, v in entry.items():
                if v not in (None, "", []):
                    merged[k] = v
            merged["source"] = "api+registry"
            by_key[key] = merged
        elif key:
            by_key[key] = entry
        else:
            # publicId-only registry stub
            pid = str(entry.get("public_id") or "")
            if pid:
                by_key[f"public:{pid}"] = entry
    return list(by_key.values())


def resolve_container(value: str = "") -> str:
    """Return accounts/N/containers/M path."""
    raw = (value or "").strip()
    env = gc.runtime_env()
    if not raw:
        raw = (
            env.get("GOOGLE_TAG_MANAGER_CONTAINER")
            or os.environ.get("GOOGLE_TAG_MANAGER_CONTAINER")
            or env.get("GOOGLE_GTM_CONTAINER")
            or os.environ.get("GOOGLE_GTM_CONTAINER")
            or ""
        ).strip()
    catalog = merged_container_catalog()
    if not raw:
        if len(catalog) == 1:
            path = normalize_container_path(str(catalog[0].get("path") or ""))
            if path:
                return path
        raise SystemExit(
            "No GTM container selected. Pass --container (GTM-XXX / path / alias), "
            "set GOOGLE_TAG_MANAGER_CONTAINER, or ensure discovery returns one container."
        )
    path = normalize_container_path(raw)
    if path.startswith("accounts/") and "/containers/" in path:
        return path
    needle = raw.lower().replace(" ", "")
    for c in catalog:
        aliases = [str(a).lower().replace(" ", "") for a in (c.get("aliases") or [])]
        candidates = [
            str(c.get("path") or "").lower(),
            str(c.get("public_id") or "").lower(),
            str(c.get("name") or "").lower().replace(" ", ""),
            str(c.get("container_id") or ""),
            *aliases,
        ]
        if needle in candidates or any(needle == a for a in aliases):
            p = normalize_container_path(str(c.get("path") or ""))
            if p:
                return p
        if needle.startswith("gtm-") and needle == str(c.get("public_id") or "").lower():
            p = normalize_container_path(str(c.get("path") or ""))
            if p:
                return p
    # Numeric container id only: search catalog / accounts
    if raw.isdigit():
        for c in catalog:
            if str(c.get("container_id") or "") == raw:
                p = normalize_container_path(str(c.get("path") or ""))
                if p:
                    return p
        for acc in fetch_accounts():
            ap = str(acc.get("path") or "")
            for c in fetch_containers(ap):
                if str(c.get("containerId") or "") == raw:
                    return str(c.get("path"))
    raise SystemExit(
        f"Unknown GTM container {raw!r}. Run `containers` or set registry path/public_id."
    )


def fetch_workspaces(container_path: str, *, refresh: bool = False) -> list[dict[str, Any]]:
    cp = normalize_container_path(container_path)
    key = f"workspaces_{cp.replace('/', '_')}"
    if not refresh:
        cached = _cache_get(key, LIST_CACHE_TTL)
        if cached is not None:
            return list(cached)
    _, data = api_request("GET", f"{API_BASE}/{cp}/workspaces")
    items = list(data.get("workspace") or [])
    _cache_set(key, items)
    return items


def resolve_workspace(container_path: str, workspace: str = "", *, refresh: bool = False) -> str:
    """Return full workspace path."""
    cp = normalize_container_path(container_path)
    wss = fetch_workspaces(cp, refresh=refresh)
    if not wss:
        raise SystemExit(f"No workspaces under {cp}")
    raw = (workspace or "").strip()
    if not raw:
        # Prefer Default Workspace, else first
        for w in wss:
            if str(w.get("name") or "").lower() == "default workspace":
                return str(w["path"])
        return str(wss[0]["path"])
    if raw.startswith("accounts/") and "/workspaces/" in raw:
        return raw
    for w in wss:
        if (
            str(w.get("workspaceId") or "") == raw
            or str(w.get("name") or "").lower() == raw.lower()
            or str(w.get("path") or "") == raw
        ):
            return str(w["path"])
    raise SystemExit(f"Unknown workspace {raw!r} under {cp}")


def _list_entity(workspace_path: str, kind: str, *, refresh: bool = False) -> list[dict[str, Any]]:
    """kind: tags|triggers|variables|built_in_variables|folders → response key …"""
    key_map = {
        "tags": ("tags", "tag"),
        "triggers": ("triggers", "trigger"),
        "variables": ("variables", "variable"),
        "built_in_variables": ("built_in_variables", "builtInVariable"),
        "folders": ("folders", "folder"),
    }
    if kind not in key_map:
        raise SystemExit(f"Unknown entity kind {kind}")
    suffix, resp_key = key_map[kind]
    cache_key = f"{kind}_{workspace_path.replace('/', '_')}"
    if not refresh:
        cached = _cache_get(cache_key, ENTITY_CACHE_TTL)
        if cached is not None:
            return list(cached)
    _, data = api_request("GET", f"{API_BASE}/{workspace_path}/{suffix}")
    items = list(data.get(resp_key) or [])
    _cache_set(cache_key, items)
    return items


def fetch_environments(container_path: str, *, refresh: bool = False) -> list[dict[str, Any]]:
    cp = normalize_container_path(container_path)
    key = f"environments_{cp.replace('/', '_')}"
    if not refresh:
        cached = _cache_get(key, LIST_CACHE_TTL)
        if cached is not None:
            return list(cached)
    _, data = api_request("GET", f"{API_BASE}/{cp}/environments")
    items = list(data.get("environment") or [])
    _cache_set(key, items)
    return items


def fetch_version_headers(container_path: str, *, refresh: bool = False) -> list[dict[str, Any]]:
    cp = normalize_container_path(container_path)
    key = f"version_headers_{cp.replace('/', '_')}"
    if not refresh:
        cached = _cache_get(key, LIST_CACHE_TTL)
        if cached is not None:
            return list(cached)
    _, data = api_request("GET", f"{API_BASE}/{cp}/version_headers?includeDeleted=false")
    items = list(data.get("containerVersionHeader") or [])
    _cache_set(key, items)
    return items


def fetch_live_version(container_path: str, *, refresh: bool = False) -> dict[str, Any]:
    cp = normalize_container_path(container_path)
    key = f"live_{cp.replace('/', '_')}"
    if not refresh:
        cached = _cache_get(key, ENTITY_CACHE_TTL)
        if cached is not None:
            return dict(cached)
    _, data = api_request("GET", f"{API_BASE}/{cp}/versions:live")
    _cache_set(key, data or {})
    return data or {}


def fetch_version(container_path: str, version_id: str, *, refresh: bool = False) -> dict[str, Any]:
    cp = normalize_container_path(container_path)
    vid = version_id.strip()
    key = f"version_{cp.replace('/', '_')}_{vid}"
    if not refresh:
        cached = _cache_get(key, ENTITY_CACHE_TTL)
        if cached is not None:
            return dict(cached)
    _, data = api_request("GET", f"{API_BASE}/{cp}/versions/{urllib.parse.quote(vid)}")
    _cache_set(key, data or {})
    return data or {}


def _param_map(tag: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in tag.get("parameter") or []:
        if not isinstance(p, dict):
            continue
        k = p.get("key")
        if not k:
            continue
        if "value" in p:
            out[str(k)] = p.get("value")
        elif "list" in p:
            out[str(k)] = p.get("list")
        elif "map" in p:
            out[str(k)] = p.get("map")
    return out


def _consent_summary(tag: dict[str, Any]) -> dict[str, Any]:
    cs = tag.get("consentSettings") or {}
    types: list[str] = []
    ct = cs.get("consentType") or {}
    for item in ct.get("list") or []:
        if isinstance(item, dict) and item.get("value"):
            types.append(str(item["value"]))
    return {
        "consentStatus": cs.get("consentStatus"),
        "consentTypes": types,
    }


def audit_container(container_path: str, workspace_path: str, *, refresh: bool = False) -> dict[str, Any]:
    tags = _list_entity(workspace_path, "tags", refresh=refresh)
    triggers = _list_entity(workspace_path, "triggers", refresh=refresh)
    variables = _list_entity(workspace_path, "variables", refresh=refresh)
    live = fetch_live_version(container_path, refresh=refresh)

    ga4_tags: list[dict[str, Any]] = []
    consent_tags: list[dict[str, Any]] = []
    measurement_ids: set[str] = set()
    event_names: set[str] = set()

    for t in tags:
        params = _param_map(t)
        consent = _consent_summary(t)
        ttype = str(t.get("type") or "")
        name = str(t.get("name") or "")
        mid = None
        for key in ("measurementIdOverride", "measurementId", "destinationId"):
            val = params.get(key)
            if isinstance(val, str) and val.startswith("G-"):
                mid = val
                break
        ename = params.get("eventName")
        send_page_view = None
        # GA4 config tags store send_page_view inside configSettingsTable
        for item in params.get("configSettingsTable") or []:
            if not isinstance(item, dict):
                continue
            mmap = {m.get("key"): m.get("value") for m in (item.get("map") or []) if isinstance(m, dict)}
            if mmap.get("parameter") == "send_page_view":
                send_page_view = mmap.get("parameterValue")
        is_ga4 = ttype in ("gaawe", "googtag", "dest_ga") or "ga4" in name.lower()
        row = {
            "tagId": t.get("tagId"),
            "name": name,
            "type": ttype,
            "eventName": ename,
            "measurementId": mid,
            "sendEcommerceData": params.get("sendEcommerceData"),
            "send_page_view": send_page_view,
            "firingTriggerId": t.get("firingTriggerId"),
            "consent": consent,
        }
        if is_ga4:
            ga4_tags.append(row)
            if isinstance(mid, str) and mid.startswith("G-"):
                measurement_ids.add(mid)
            if isinstance(ename, str) and ename and not ename.startswith("{{"):
                event_names.add(ename)
            elif isinstance(ename, str) and ename.startswith("{{"):
                event_names.add(ename)
        if consent.get("consentStatus") or consent.get("consentTypes"):
            consent_tags.append(
                {
                    "tagId": t.get("tagId"),
                    "name": name,
                    "type": ttype,
                    "consent": consent,
                }
            )

    # Variables / triggers that look consent-related
    consent_vars = [
        {
            "variableId": v.get("variableId"),
            "name": v.get("name"),
            "type": v.get("type"),
        }
        for v in variables
        if any(h in str(v.get("name") or "").lower() for h in CONSENT_KEY_HINTS)
    ]
    consent_triggers = [
        {
            "triggerId": tr.get("triggerId"),
            "name": tr.get("name"),
            "type": tr.get("type"),
        }
        for tr in triggers
        if any(h in str(tr.get("name") or "").lower() for h in CONSENT_KEY_HINTS)
    ]

    live_summary = {
        "containerVersionId": live.get("containerVersionId"),
        "name": live.get("name"),
        "description": live.get("description"),
        "numTags": len(live.get("tag") or []),
        "numTriggers": len(live.get("trigger") or []),
        "numVariables": len(live.get("variable") or []),
    }

    return {
        "container": container_path,
        "workspace": workspace_path,
        "live": live_summary,
        "counts": {
            "tags": len(tags),
            "triggers": len(triggers),
            "variables": len(variables),
            "ga4_tags": len(ga4_tags),
            "consent_configured_tags": len(consent_tags),
        },
        "measurement_ids": sorted(measurement_ids),
        "ga4_event_names": sorted(event_names),
        "ga4_tags": ga4_tags,
        "consent_tags": consent_tags,
        "consent_variables": consent_vars,
        "consent_triggers": consent_triggers,
        "triggers": [
            {
                "triggerId": tr.get("triggerId"),
                "name": tr.get("name"),
                "type": tr.get("type"),
                "customEventFilter": tr.get("customEventFilter"),
            }
            for tr in triggers
        ],
    }


def cmd_whoami(_: argparse.Namespace) -> int:
    sa = _sa_info()
    print(f"account\t{sa.get('client_email')}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"scope\t{SCOPE}")
    tok = access_token()
    print(f"tagmanager_readonly_token\t{'obtained' if tok else 'MISSING'}")
    print("mode\tread_only")
    print("ownership\tLuipy_only\tgoogle-luipy")
    print("limits\tno_real_spend\tno_api_spam\tno_gtm_mutate")
    return 0


def cmd_capabilities(_: argparse.Namespace) -> int:
    rows = [
        ("whoami", "yes", "SA + readonly token"),
        ("accounts/containers/workspaces", "yes", "Discovery via Tag Manager API v2"),
        ("tags/triggers/variables/folders", "yes", "Workspace entities"),
        ("built_in_variables", "yes", "Workspace built-ins"),
        ("environments", "yes", "Container environments (Live/Latest/…)"),
        ("versions / live", "yes", "version_headers + versions:live"),
        ("audit", "yes", "GA4 events + consentSettings + destinationId"),
        ("create/update/publish", "no", "Hard refuse — read-only skill"),
    ]
    print("command\tsupported\tnotes")
    for a, b, c in rows:
        print(f"{a}\t{b}\t{c}")
    return 0


def cmd_accounts(args: argparse.Namespace) -> int:
    accounts = fetch_accounts(refresh=args.refresh)
    _print_json({"account": accounts})
    return 0


def cmd_containers(args: argparse.Namespace) -> int:
    catalog = merged_container_catalog(refresh=args.refresh)
    _print_json({"catalog": catalog})
    return 0


def cmd_workspaces(args: argparse.Namespace) -> int:
    cp = resolve_container(args.container)
    items = fetch_workspaces(cp, refresh=args.refresh)
    _print_json({"container": cp, "workspace": items})
    return 0


def cmd_list_entities(args: argparse.Namespace) -> int:
    cp = resolve_container(args.container)
    wp = resolve_workspace(cp, args.workspace, refresh=args.refresh)
    kind = args.entity_kind
    items = _list_entity(wp, kind, refresh=args.refresh)
    if args.summary:
        slim = []
        for it in items:
            slim.append(
                {
                    "id": it.get("tagId")
                    or it.get("triggerId")
                    or it.get("variableId")
                    or it.get("folderId"),
                    "name": it.get("name"),
                    "type": it.get("type"),
                }
            )
        _print_json({"container": cp, "workspace": wp, kind: slim, "count": len(slim)})
    else:
        _print_json({"container": cp, "workspace": wp, kind: items, "count": len(items)})
    return 0


def cmd_environments(args: argparse.Namespace) -> int:
    cp = resolve_container(args.container)
    items = fetch_environments(cp, refresh=args.refresh)
    if args.summary:
        slim = [
            {
                "environmentId": e.get("environmentId"),
                "name": e.get("name"),
                "type": e.get("type"),
                "containerVersionId": e.get("containerVersionId"),
            }
            for e in items
        ]
        _print_json({"container": cp, "environment": slim, "count": len(slim)})
    else:
        _print_json({"container": cp, "environment": items, "count": len(items)})
    return 0


def cmd_versions(args: argparse.Namespace) -> int:
    cp = resolve_container(args.container)
    if args.live:
        data = fetch_live_version(cp, refresh=args.refresh)
        if args.summary:
            _print_json(
                {
                    "container": cp,
                    "live": {
                        "containerVersionId": data.get("containerVersionId"),
                        "name": data.get("name"),
                        "description": data.get("description"),
                        "numTags": len(data.get("tag") or []),
                        "numTriggers": len(data.get("trigger") or []),
                        "numVariables": len(data.get("variable") or []),
                    },
                }
            )
        else:
            _print_json({"container": cp, "live": data})
        return 0
    if args.version:
        data = fetch_version(cp, args.version, refresh=args.refresh)
        _print_json({"container": cp, "version": data})
        return 0
    headers = fetch_version_headers(cp, refresh=args.refresh)
    _print_json({"container": cp, "containerVersionHeader": headers})
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    cp = resolve_container(args.container)
    wp = resolve_workspace(cp, args.workspace, refresh=args.refresh)
    report = audit_container(cp, wp, refresh=args.refresh)
    _print_json(report)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    errors: list[str] = []
    sa = _sa_info()
    print(f"account\t{sa.get('client_email')}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"scope\t{SCOPE}")
    try:
        tok = access_token()
        print(f"tagmanager_readonly_token\t{'obtained' if tok else 'MISSING'}")
    except SystemExit as exc:
        print(f"tagmanager_readonly_token\tFAIL\t{exc}")
        errors.append(f"token: {exc}")

    print("mode\tread_only")
    print("ownership\tLuipy_only\tgoogle-luipy")
    print("limits\tno_real_spend\tno_api_spam\tno_gtm_mutate")

    api = "tagmanager.googleapis.com"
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
        accounts = fetch_accounts(refresh=True)
        catalog = merged_container_catalog(refresh=True)
        print(f"accounts\tdiscovered={len(accounts)}")
        print(f"containers\tdiscovered={len([c for c in catalog if (c.get('source') or '').startswith('api')])}\tcatalog={len(catalog)}")
        for c in catalog:
            print(
                f"container\t{c.get('path') or '-'}\t"
                f"{c.get('public_id') or '-'}\t"
                f"{c.get('name')}\t"
                f"{c.get('source')}"
            )
        if not accounts:
            errors.append("accounts empty — SA may lack GTM User Management read access")
    except SystemExit as exc:
        errors.append(f"discovery: {exc}")

    try:
        cp = resolve_container(args.container or "serralleria")
        wss = fetch_workspaces(cp, refresh=True)
        wp = resolve_workspace(cp, "", refresh=False)
        tags = _list_entity(wp, "tags", refresh=True)
        live = fetch_live_version(cp, refresh=True)
        print(f"probe\tcontainer\t{cp}")
        print(f"probe\tworkspaces\t{len(wss)}")
        print(f"probe\ttags\t{len(tags)}")
        print(
            f"probe\tlive\tversion={live.get('containerVersionId')}\t"
            f"name={live.get('name')}\ttags={len(live.get('tag') or [])}"
        )
        audit = audit_container(cp, wp, refresh=False)
        print(
            f"probe\taudit\tga4_tags={audit['counts']['ga4_tags']}\t"
            f"measurement_ids={','.join(audit['measurement_ids']) or '-'}\t"
            f"consent_tags={audit['counts']['consent_configured_tags']}"
        )
    except SystemExit as exc:
        print(f"probe\tserralleria\tBLOCKED\t{exc}")
        errors.append(f"serralleria validate: {exc}")

    print("limits\tread_only\tno_gtm_mutate\tno_real_spend\tno_api_spam")
    if errors:
        print("doctor\tFAIL")
        for e in errors:
            print(f"error\t{e}")
        return 1
    print("doctor\tOK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="google_tag_manager.py",
        description="Maestro GTM CLI (read-only, Luipy google-luipy).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami").set_defaults(func=cmd_whoami)
    sub.add_parser("capabilities").set_defaults(func=cmd_capabilities)

    d = sub.add_parser("doctor", help="Read-only validation")
    d.add_argument("--container", default="")
    d.set_defaults(func=cmd_doctor)

    acc = sub.add_parser("accounts", help="List accessible GTM accounts")
    acc.add_argument("--refresh", action="store_true")
    acc.set_defaults(func=cmd_accounts)

    cont = sub.add_parser("containers", help="List accessible + registry containers")
    cont.add_argument("--refresh", action="store_true")
    cont.set_defaults(func=cmd_containers)

    ws = sub.add_parser("workspaces", help="List workspaces for a container")
    ws.add_argument("--container", default="")
    ws.add_argument("--refresh", action="store_true")
    ws.set_defaults(func=cmd_workspaces)

    for name in ("tags", "triggers", "variables", "folders", "built_in_variables"):
        sp = sub.add_parser(name, help=f"List workspace {name}")
        sp.add_argument("--container", default="")
        sp.add_argument("--workspace", default="", help="id, name, or path")
        sp.add_argument("--refresh", action="store_true")
        sp.add_argument("--summary", action="store_true")
        sp.set_defaults(func=cmd_list_entities, entity_kind=name)

    envp = sub.add_parser("environments", help="List container environments")
    envp.add_argument("--container", default="")
    envp.add_argument("--refresh", action="store_true")
    envp.add_argument("--summary", action="store_true")
    envp.set_defaults(func=cmd_environments)

    ver = sub.add_parser("versions", help="Version headers, --live, or --version ID")
    ver.add_argument("--container", default="")
    ver.add_argument("--live", action="store_true", help="Published live version")
    ver.add_argument("--version", default="", help="containerVersionId")
    ver.add_argument("--summary", action="store_true")
    ver.add_argument("--refresh", action="store_true")
    ver.set_defaults(func=cmd_versions)

    au = sub.add_parser("audit", help="GA4 event + consent audit (read-only)")
    au.add_argument("--container", default="")
    au.add_argument("--workspace", default="")
    au.add_argument("--refresh", action="store_true")
    au.set_defaults(func=cmd_audit)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
