#!/usr/bin/env python3
"""Maestro Google Cloud foundation CLI (project-locked, Luipy only).

Wraps official ``gcloud`` with isolated CLOUDSDK_CONFIG, disk cache,
pagination, and bounded exponential backoff. Never prints credentials,
private keys, or access tokens.

Hard rule: never take actions that create real economic cost (no billing
enable/link, no paid/billable provisioning). Secrets: Maestro .env +
data/secrets/google/ (gitignored).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAESTRO_ROOT = Path("/root/bots/maestro")
ENV_PATH = MAESTRO_ROOT / ".env"
SECRETS_DIR = MAESTRO_ROOT / "data" / "secrets" / "google"
DEFAULT_CREDENTIALS = SECRETS_DIR / "maestro-agent-516111.json"
DEFAULT_CLOUDSDK_CONFIG = SECRETS_DIR / "gcloud-config"
CACHE_DIR = SECRETS_DIR / "cache"
DEFAULT_PROJECT = "maestro-agent-516111"
DEFAULT_SA = "maestro@maestro-agent-516111.iam.gserviceaccount.com"

# Rate-limit friendly defaults
MAX_RETRIES = 4
BACKOFF_BASE_SEC = 1.5
AVAILABLE_CACHE_TTL_SEC = 24 * 3600
DEFAULT_PAGE_SIZE = 100
DEFAULT_LIST_LIMIT = 50

PERMISSION_HINTS: dict[str, str] = {
    "serviceusage.services.enable": (
        "Need roles/serviceusage.serviceUsageAdmin (or equivalent) on the project."
    ),
    "serviceusage.services.list": (
        "Need roles/serviceusage.serviceUsageViewer or serviceUsageAdmin."
    ),
    "serviceusage.services.get": (
        "Need roles/serviceusage.serviceUsageViewer or serviceUsageAdmin."
    ),
    "resourcemanager.projects.get": (
        "Need roles/browser or roles/viewer (or stronger) on the project."
    ),
    "iam.serviceAccounts.list": (
        "Need roles/iam.serviceAccountViewer or serviceAccountAdmin."
    ),
    "iam.serviceAccounts.get": (
        "Need roles/iam.serviceAccountViewer or serviceAccountAdmin."
    ),
}


def load_env(path: Path = ENV_PATH) -> dict[str, str]:
    if not path.is_file():
        return {}
    env: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        env[key.strip()] = val
    return env


def _ensure_secret_dirs() -> None:
    for d in (SECRETS_DIR, DEFAULT_CLOUDSDK_CONFIG, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)


def runtime_env() -> dict[str, str]:
    """Build env for gcloud: Maestro .env overlay + locked project paths."""
    file_env = load_env()
    cred = file_env.get("GOOGLE_APPLICATION_CREDENTIALS") or str(DEFAULT_CREDENTIALS)
    cfg = file_env.get("CLOUDSDK_CONFIG") or str(DEFAULT_CLOUDSDK_CONFIG)
    project = file_env.get("GOOGLE_CLOUD_PROJECT") or file_env.get(
        "CLOUDSDK_CORE_PROJECT"
    ) or DEFAULT_PROJECT

    cred_path = Path(cred)
    if not cred_path.is_file():
        raise SystemExit(
            f"Missing service-account JSON at {cred_path}. "
            "Place credentials under data/secrets/google/ (mode 600)."
        )

    _ensure_secret_dirs()
    # Restrictive perms on known secret trees (best-effort).
    try:
        os.chmod(cred_path, 0o600)
        os.chmod(Path(cfg), 0o700)
        os.chmod(CACHE_DIR, 0o700)
    except OSError:
        pass

    out = dict(os.environ)
    out.update(
        {
            "GOOGLE_APPLICATION_CREDENTIALS": str(cred_path),
            "CLOUDSDK_CONFIG": str(cfg),
            "CLOUDSDK_CORE_PROJECT": project,
            "GOOGLE_CLOUD_PROJECT": project,
            "CLOUDSDK_CORE_DISABLE_PROMPTS": "1",
            "CLOUDSDK_CORE_DISABLE_USAGE_REPORTING": "true",
        }
    )
    return out


def project_id(env: dict[str, str] | None = None) -> str:
    e = env or runtime_env()
    return e.get("CLOUDSDK_CORE_PROJECT") or e.get("GOOGLE_CLOUD_PROJECT") or DEFAULT_PROJECT


def _is_transient(returncode: int, stderr: str) -> bool:
    if returncode == 0:
        return False
    low = stderr.lower()
    markers = (
        "429",
        "rate limit",
        "quota",
        "backend error",
        "internal error",
        "unavailable",
        "timeout",
        "timed out",
        "connection reset",
        "temporarily",
        "503",
        "502",
        "500",
    )
    return any(m in low for m in markers)


def _permission_hint(stderr: str) -> str | None:
    for perm, hint in PERMISSION_HINTS.items():
        if perm in stderr:
            return hint
    if "PERMISSION_DENIED" in stderr or "permission" in stderr.lower():
        return (
            "Permission denied. Current SA roles (expected): "
            "roles/serviceusage.serviceUsageAdmin, roles/iam.serviceAccountAdmin, "
            "roles/browser. Ask Luipy to grant the missing role in GCP Console "
            "(do not modify IAM from this CLI)."
        )
    if "billing" in stderr.lower():
        return (
            "Billing-related failure. Do not enable billing from Maestro. "
            "Ask Luipy to link a billing account in GCP Console if required."
        )
    return None


def _harden_secret_tree() -> None:
    """Keep CLOUDSDK_CONFIG / cache files private (gcloud may create 644 logs)."""
    root = SECRETS_DIR
    if not root.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(root):
        try:
            os.chmod(dirpath, 0o700)
        except OSError:
            pass
        for name in dirnames:
            try:
                os.chmod(Path(dirpath) / name, 0o700)
            except OSError:
                pass
        for name in filenames:
            try:
                os.chmod(Path(dirpath) / name, 0o600)
            except OSError:
                pass


def run_gcloud(
    args: list[str],
    *,
    retries: int = MAX_RETRIES,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    env = runtime_env()
    cmd = ["gcloud", *args]
    last: subprocess.CompletedProcess[str] | None = None
    try:
        for attempt in range(retries + 1):
            last = subprocess.run(
                cmd,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
            if last.returncode == 0:
                return last
            if attempt < retries and _is_transient(last.returncode, last.stderr or ""):
                delay = BACKOFF_BASE_SEC * (2**attempt)
                time.sleep(delay)
                continue
            break
        assert last is not None
        if check and last.returncode != 0:
            hint = _permission_hint(last.stderr or "")
            msg = (last.stderr or last.stdout or "").strip() or f"gcloud exit {last.returncode}"
            # Never echo credential paths with file contents; path alone is OK.
            if hint:
                raise SystemExit(f"{msg}\nHint: {hint}")
            raise SystemExit(msg)
        return last
    finally:
        _harden_secret_tree()


def _cache_path(name: str) -> Path:
    _ensure_secret_dirs()
    path = CACHE_DIR / name
    return path


def _read_cache(name: str, ttl_sec: int) -> Any | None:
    path = _cache_path(name)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    ts = raw.get("fetched_at")
    if not isinstance(ts, (int, float)):
        return None
    if time.time() - float(ts) > ttl_sec:
        return None
    return raw.get("data")


def _write_cache(name: str, data: Any) -> None:
    path = _cache_path(name)
    payload = {
        "fetched_at": time.time(),
        "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def normalize_service_name(name: str) -> str:
    s = name.strip().lower()
    if not s:
        raise SystemExit("Empty service name")
    if "." not in s:
        s = f"{s}.googleapis.com"
    return s


def cmd_whoami(_: argparse.Namespace) -> int:
    proc = run_gcloud(
        [
            "auth",
            "list",
            "--filter=status:ACTIVE",
            "--format=json",
        ]
    )
    accounts = json.loads(proc.stdout or "[]")
    active = accounts[0]["account"] if accounts else "(none)"
    proj = project_id()
    print(f"account\t{active}")
    print(f"project\t{proj}")
    print(f"credentials\tset")  # never print path contents
    print(f"cloudsdk_config\tisolated")
    return 0


def cmd_project(_: argparse.Namespace) -> int:
    proj = project_id()
    proc = run_gcloud(
        [
            "projects",
            "describe",
            proj,
            "--format=json",
        ]
    )
    data = json.loads(proc.stdout)
    print(f"projectId\t{data.get('projectId')}")
    print(f"projectNumber\t{data.get('projectNumber')}")
    print(f"name\t{data.get('name')}")
    print(f"lifecycleState\t{data.get('lifecycleState')}")
    return 0


def _list_enabled_services() -> list[str]:
    cached = _read_cache("enabled_apis.json", ttl_sec=300)
    if isinstance(cached, list):
        return [str(x) for x in cached]
    proc = run_gcloud(
        [
            "services",
            "list",
            "--enabled",
            f"--project={project_id()}",
            "--format=value(config.name)",
        ]
    )
    names = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    _write_cache("enabled_apis.json", names)
    return names


def _access_token() -> str:
    """Short-lived access token for Service Usage REST. Never print/log."""
    proc = run_gcloud(["auth", "print-access-token"])
    token = (proc.stdout or "").strip()
    if not token or " " in token:
        raise SystemExit("Failed to obtain access token for Service Usage API")
    return token


def _discovery_preferred_apis(*, refresh: bool = False) -> list[str]:
    """Public Discovery directory (preferred APIs) — one HTTP call, 24h cache.

    Avoids ``gcloud services list --available`` (unbounded pagination hang) and
    Service Usage list filters (only state:ENABLED|DISABLED are valid).
    """
    if not refresh:
        cached = _read_cache("available_apis.json", ttl_sec=AVAILABLE_CACHE_TTL_SEC)
        if isinstance(cached, list) and cached:
            return [str(x) for x in cached]

    url = "https://www.googleapis.com/discovery/v1/apis?preferred=true"
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:300]
        raise SystemExit(f"Discovery HTTP {exc.code}: {err_body}") from exc

    names: list[str] = []
    seen: set[str] = set()
    for item in body.get("items") or []:
        # Prefer name like "androidpublisher" → androidpublisher.googleapis.com
        raw = str(item.get("name") or "").strip()
        if not raw:
            continue
        svc = raw if "." in raw else f"{raw}.googleapis.com"
        if svc not in seen:
            seen.add(svc)
            names.append(svc)
    _write_cache("available_apis.json", names)
    return names


def _service_usage_get(service: str) -> dict[str, Any] | None:
    """GET one service; None if 404. Never prints token."""
    token = _access_token()
    proj = project_id()
    service = normalize_service_name(service)
    url = (
        f"https://serviceusage.googleapis.com/v1/projects/"
        f"{urllib.parse.quote(proj)}/services/{urllib.parse.quote(service)}"
    )
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        hint = _permission_hint(err_body)
        msg = f"Service Usage HTTP {exc.code}: {err_body}"
        if hint:
            raise SystemExit(f"{msg}\nHint: {hint}") from exc
        raise SystemExit(msg) from exc


def cmd_apis_enabled(args: argparse.Namespace) -> int:
    names = _list_enabled_services()
    limit = args.limit
    shown = names[:limit] if limit and limit > 0 else names
    for n in shown:
        print(n)
    if limit and limit > 0 and len(names) > limit:
        print(f"# truncated {len(shown)}/{len(names)} (raise --limit)", file=sys.stderr)
    return 0


def cmd_apis_available(args: argparse.Namespace) -> int:
    filt = (args.filter or "").strip()
    limit = args.limit if args.limit and args.limit > 0 else DEFAULT_LIST_LIMIT

    if filt:
        fl = filt.lower()
        catalog = _discovery_preferred_apis(refresh=bool(args.refresh))
        names = [n for n in catalog if fl in n.lower()]
        # Exact Service Usage probe when Discovery miss (still 1 GET)
        if not names:
            probe = _service_usage_get(filt)
            if probe:
                full = str(probe.get("name") or "")
                short = full.rsplit("/", 1)[-1]
                if short:
                    names = [short]
    elif args.all:
        names = _discovery_preferred_apis(refresh=bool(args.refresh))
    else:
        raise SystemExit(
            "Refusing to dump the full available-API catalog. "
            "Pass --filter SUBSTR (preferred) or --all --limit N."
        )

    shown = names[:limit]
    for n in shown:
        print(n)
    if len(names) > limit:
        print(f"# truncated {len(shown)}/{len(names)} (raise --limit)", file=sys.stderr)
    return 0


def cmd_apis_check(args: argparse.Namespace) -> int:
    service = normalize_service_name(args.service)
    enabled = set(_list_enabled_services())
    state = "ENABLED" if service in enabled else "NOT_ENABLED"
    print(f"{service}\t{state}")
    return 0 if state == "ENABLED" else 2


def cmd_apis_enable(args: argparse.Namespace) -> int:
    service = normalize_service_name(args.service)
    if not args.yes:
        raise SystemExit(
            f"Refusing to enable {service} without --yes "
            "(explicit confirmation required)."
        )
    enabled = set(_list_enabled_services())
    if service in enabled:
        print(f"{service}\talready_ENABLED")
        return 0
    run_gcloud(
        [
            "services",
            "enable",
            service,
            f"--project={project_id()}",
        ]
    )
    # Invalidate enabled cache
    cache = _cache_path("enabled_apis.json")
    if cache.exists():
        cache.unlink()
    # Verify once
    names = _list_enabled_services()
    state = "ENABLED" if service in names else "VERIFY_FAILED"
    print(f"{service}\t{state}")
    return 0 if state == "ENABLED" else 1


def cmd_service_accounts(_: argparse.Namespace) -> int:
    proc = run_gcloud(
        [
            "iam",
            "service-accounts",
            "list",
            f"--project={project_id()}",
            "--format=json",
        ]
    )
    rows = json.loads(proc.stdout or "[]")
    print("email\tdisplayName\tdisabled")
    for row in rows:
        print(
            f"{row.get('email', '')}\t"
            f"{row.get('displayName', '')}\t"
            f"{row.get('disabled', False)}"
        )
    return 0


def cmd_roles(_: argparse.Namespace) -> int:
    """List IAM roles bound to the Maestro SA (read-only)."""
    member = f"serviceAccount:{DEFAULT_SA}"
    proc = run_gcloud(
        [
            "projects",
            "get-iam-policy",
            project_id(),
            "--flatten=bindings[].members",
            f"--filter=bindings.members:{DEFAULT_SA}",
            "--format=json",
        ]
    )
    rows = json.loads(proc.stdout or "[]")
    roles: list[str] = []
    for row in rows:
        binding = row.get("bindings") or {}
        role = binding.get("role")
        members = binding.get("members") or []
        if role and member in members:
            roles.append(str(role))
        elif role and any(DEFAULT_SA in str(m) for m in members):
            roles.append(str(role))
    # Fallback parse if flatten shape differs
    if not roles:
        text = proc.stdout or ""
        roles = sorted(set(re.findall(r"roles/[a-zA-Z0-9.]+", text)))
    for r in sorted(set(roles)):
        print(r)
    return 0


def cmd_doctor(_: argparse.Namespace) -> int:
    """Validate auth, project, and expected baseline APIs (few calls)."""
    errors: list[str] = []
    try:
        cmd_whoami(argparse.Namespace())
    except SystemExit as exc:
        errors.append(f"whoami: {exc}")
    try:
        cmd_project(argparse.Namespace())
    except SystemExit as exc:
        errors.append(f"project: {exc}")
    try:
        enabled = set(_list_enabled_services())
        for need in (
            "serviceusage.googleapis.com",
            "iam.googleapis.com",
            "cloudresourcemanager.googleapis.com",
        ):
            state = "ok" if need in enabled else "MISSING"
            print(f"baseline\t{need}\t{state}")
            if state != "ok":
                errors.append(f"baseline API missing: {need}")
    except SystemExit as exc:
        errors.append(f"enabled: {exc}")
    try:
        cmd_roles(argparse.Namespace())
    except SystemExit as exc:
        errors.append(f"roles: {exc}")

    print("limits\tno_real_spend\tno_billing_enable\tno_iam_mutate\tproject_locked")
    if errors:
        print("doctor\tFAIL")
        for e in errors:
            print(f"error\t{e}")
        return 1
    print("doctor\tOK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="google_cloud.py",
        description="Maestro Google Cloud foundation CLI (project-locked).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami", help="Show active SA and project").set_defaults(
        func=cmd_whoami
    )
    sub.add_parser("project", help="Describe the Maestro GCP project").set_defaults(
        func=cmd_project
    )
    sub.add_parser(
        "service-accounts", help="List service accounts in the project"
    ).set_defaults(func=cmd_service_accounts)
    sub.add_parser("roles", help="List IAM roles on the Maestro SA").set_defaults(
        func=cmd_roles
    )
    sub.add_parser("doctor", help="Validate auth + baseline APIs").set_defaults(
        func=cmd_doctor
    )

    apis = sub.add_parser("apis", help="API discovery and enablement")
    apis_sub = apis.add_subparsers(dest="apis_cmd", required=True)

    en = apis_sub.add_parser("enabled", help="List enabled APIs")
    en.add_argument("--limit", type=int, default=0, help="Max rows (0=all)")
    en.set_defaults(func=cmd_apis_enabled)

    av = apis_sub.add_parser("available", help="List/search available APIs (cached)")
    av.add_argument("--filter", default="", help="Substring filter (recommended)")
    av.add_argument("--limit", type=int, default=DEFAULT_LIST_LIMIT)
    av.add_argument("--refresh", action="store_true", help="Bypass 24h cache")
    av.add_argument(
        "--all",
        action="store_true",
        help="Allow listing without --filter (still limited)",
    )
    av.set_defaults(func=cmd_apis_available)

    ch = apis_sub.add_parser("check", help="Check whether an API is enabled")
    ch.add_argument("service", help="Service name (e.g. androidpublisher.googleapis.com)")
    ch.set_defaults(func=cmd_apis_check)

    eg = apis_sub.add_parser("enable", help="Enable an API (requires --yes)")
    eg.add_argument("service", help="Service name to enable")
    eg.add_argument(
        "--yes",
        action="store_true",
        help="Confirm enable (required; no IAM/billing changes)",
    )
    eg.set_defaults(func=cmd_apis_enable)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
