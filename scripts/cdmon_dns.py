#!/usr/bin/env python3
"""Maestro CLI for multi-account DNS (cdmon Luipy + AMVARA).

cdmon contract (API Blueprint):
  Base: https://api-domains.cdmon.services/api-domains/
  Auth header: apikey: <key>
  Method: POST JSON {"data": {...}}

Account registry (no secrets):
  /root/bots/maestro/config/dns/providers.json
  /root/bots/maestro/config/dns/accounts.json

joker.com is soft-deleted in the registry (deferred). Use accounts --all to see it.

Secrets live in process env or /root/bots/maestro/.env (env var name per account).
Never prints or logs API keys.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ENV_PATH = Path("/root/bots/maestro/.env")
DNS_CONFIG_DIR = Path("/root/bots/maestro/config/dns")
PROVIDERS_PATH = DNS_CONFIG_DIR / "providers.json"
ACCOUNTS_PATH = DNS_CONFIG_DIR / "accounts.json"
DEFAULT_BASE_URL = "https://api-domains.cdmon.services/api-domains/"

# Official docs: create/edit/delete support A, CNAME, TXT only.
MUTABLE_TYPES = frozenset({"A", "CNAME", "TXT"})


def load_env(path: Path = ENV_PATH) -> dict[str, str]:
    if not path.is_file():
        return {}
    env: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        env[key.strip()] = val
    return env


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(f"Missing DNS config: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise SystemExit(f"DNS config must be a JSON object: {path}")
    return raw


def load_providers(path: Path = PROVIDERS_PATH) -> dict[str, dict[str, Any]]:
    raw = _load_json(path)
    providers = raw.get("providers")
    if not isinstance(providers, dict) or not providers:
        raise SystemExit(f"No providers in {path}")
    out: dict[str, dict[str, Any]] = {}
    for key, val in providers.items():
        if not isinstance(val, dict):
            continue
        pid = str(val.get("id") or key).strip()
        entry = dict(val)
        entry["id"] = pid
        out[pid] = entry
    if not out:
        raise SystemExit(f"No valid providers in {path}")
    return out


def load_accounts_registry(path: Path = ACCOUNTS_PATH) -> dict[str, Any]:
    raw = _load_json(path)
    accounts = raw.get("accounts")
    if not isinstance(accounts, list) or not accounts:
        raise SystemExit(f"No accounts in {path}")
    return raw


def _is_soft_deleted(entry: dict[str, Any]) -> bool:
    return bool(entry.get("soft_deleted"))


def list_account_entries(
    registry: dict[str, Any] | None = None,
    *,
    include_deleted: bool = False,
) -> list[dict[str, Any]]:
    reg = registry if registry is not None else load_accounts_registry()
    accounts = reg.get("accounts")
    if not isinstance(accounts, list):
        return []
    out: list[dict[str, Any]] = []
    for a in accounts:
        if not isinstance(a, dict) or not a.get("id"):
            continue
        if _is_soft_deleted(a) and not include_deleted:
            continue
        out.append(a)
    return out


def resolve_account(
    selector: str | None,
    *,
    registry: dict[str, Any] | None = None,
    allow_deleted: bool = False,
) -> dict[str, Any]:
    """Resolve account by id or alias. None → default_account.

    Soft-deleted accounts are hidden unless allow_deleted=True (or selected
    explicitly by id with a clear soft-delete error).
    """
    reg = registry if registry is not None else load_accounts_registry()
    live = list_account_entries(reg, include_deleted=False)
    all_accounts = list_account_entries(reg, include_deleted=True)
    if not live and not all_accounts:
        raise SystemExit("DNS accounts registry is empty")

    pool = all_accounts if allow_deleted else live
    by_id_all = {str(a["id"]).strip(): a for a in all_accounts}
    by_id = {str(a["id"]).strip(): a for a in pool}
    alias_map: dict[str, dict[str, Any]] = {}
    for acc in pool:
        aid = str(acc["id"]).strip()
        alias_map[aid.casefold()] = acc
        for alias in acc.get("aliases") or []:
            if isinstance(alias, str) and alias.strip():
                alias_map[alias.strip().casefold()] = acc

    if selector is None or not str(selector).strip():
        default_id = str(reg.get("default_account") or "").strip()
        if default_id and default_id in by_id:
            return by_id[default_id]
        if not live:
            raise SystemExit("No active DNS accounts (all soft-deleted?)")
        return live[0]

    key = str(selector).strip().casefold()
    hit = alias_map.get(key)
    if hit is None:
        # Explicit id of a soft-deleted account → clear message
        for acc in all_accounts:
            if str(acc.get("id", "")).casefold() == key and _is_soft_deleted(acc):
                raise SystemExit(
                    f"DNS account {acc.get('id')!r} is soft-deleted (deferred). "
                    f"Re-enable in config/dns/accounts.json when ready."
                )
        known = ", ".join(sorted(by_id)) or "(none)"
        raise SystemExit(
            f"Unknown DNS account {selector!r}. Known ids: {known}. "
            f"Run: python3 {Path(__file__).name} accounts"
        )
    if _is_soft_deleted(hit) and not allow_deleted:
        raise SystemExit(
            f"DNS account {hit.get('id')!r} is soft-deleted (deferred). "
            f"Re-enable in config/dns/accounts.json when ready."
        )
    return hit


def resolve_provider(
    account: dict[str, Any],
    *,
    providers: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pid = str(account.get("provider") or "").strip()
    if not pid:
        raise SystemExit(f"Account {account.get('id')!r} has no provider")
    provs = providers if providers is not None else load_providers()
    prov = provs.get(pid)
    if prov is None:
        raise SystemExit(
            f"Account {account.get('id')!r} references unknown provider {pid!r}"
        )
    return prov


def lookup_secret(env_name: str, *, cli_key: str | None = None) -> str:
    if cli_key:
        return cli_key.strip()
    name = env_name.strip()
    if not name:
        raise SystemExit("Account env_api_key is empty")
    env_key = (os.environ.get(name) or "").strip()
    if env_key:
        return env_key
    file_key = (load_env().get(name) or "").strip()
    if file_key:
        return file_key
    raise SystemExit(
        f"Missing {name}. Set it in the environment or /root/bots/maestro/.env"
    )


def resolve_api_key(
    cli_key: str | None,
    *,
    account: dict[str, Any] | None = None,
) -> str:
    """Resolve API key for an account (default: registry default → CDMON_API_KEY)."""
    if account is None:
        # Legacy path: bare CDMON_API_KEY when registry unavailable.
        if cli_key:
            return cli_key.strip()
        env_key = (os.environ.get("CDMON_API_KEY") or "").strip()
        if env_key:
            return env_key
        file_key = (load_env().get("CDMON_API_KEY") or "").strip()
        if file_key:
            return file_key
        raise SystemExit(
            "Missing CDMON_API_KEY. Set it in the environment or /root/bots/maestro/.env"
        )
    env_name = str(account.get("env_api_key") or "CDMON_API_KEY")
    return lookup_secret(env_name, cli_key=cli_key)


def account_has_key(account: dict[str, Any]) -> bool:
    env_name = str(account.get("env_api_key") or "").strip()
    if not env_name:
        return False
    try:
        lookup_secret(env_name)
        return True
    except SystemExit:
        return False


def ensure_provider_ready(account: dict[str, Any], provider: dict[str, Any]) -> None:
    status = str(provider.get("status") or "ready").strip().lower()
    kind = str(provider.get("kind") or "")
    if status == "stub" or kind == "joker_dmapi":
        raise SystemExit(
            f"Account {account.get('id')!r} uses provider "
            f"{provider.get('id')!r} which is not wired yet "
            f"(status={status!r}). Await credentials + confirmed API docs."
        )
    if kind != "cdmon_domains_api":
        raise SystemExit(
            f"Unsupported provider kind {kind!r} for account {account.get('id')!r}"
        )


def api_post(
    endpoint: str,
    data: dict[str, Any] | None,
    *,
    api_key: str,
    base_url: str,
    timeout: float = 30.0,
) -> dict[str, Any]:
    url = base_url.rstrip("/") + "/" + endpoint.lstrip("/")
    body_obj: dict[str, Any] = {} if data is None else {"data": data}
    raw = json.dumps(body_obj).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "apikey": api_key,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8") or "{}")
            status_code = resp.status
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(err_body) if err_body else {}
        except json.JSONDecodeError:
            raise SystemExit(f"HTTP {exc.code} {endpoint}: {err_body[:400]!r}") from exc
        status_code = exc.code
    except urllib.error.URLError as exc:
        raise SystemExit(f"Transport error calling {endpoint}: {exc}") from exc

    if not isinstance(payload, dict):
        raise SystemExit(f"Invalid JSON object from {endpoint}")

    if status_code >= 400 or str(payload.get("status", "")).lower() == "ko":
        msg = _extract_error(payload)
        raise SystemExit(f"cdmon API error ({status_code}): {msg}")

    return payload


def _extract_error(payload: dict[str, Any]) -> str:
    data = payload.get("data")
    if isinstance(data, dict):
        if isinstance(data.get("msg"), str):
            return data["msg"]
        if isinstance(data.get("errors"), list):
            return "; ".join(str(x) for x in data["errors"])
    if isinstance(data, str):
        return data
    return "unknown error (no details)"


def print_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def extract_records(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    result = data.get("result")
    if isinstance(result, list):
        return [r for r in result if isinstance(r, dict)]
    return []


def record_value(rec: dict[str, Any]) -> str:
    for key in ("destination", "value", "ip", "content"):
        val = rec.get(key)
        if val is not None and str(val) != "":
            return str(val)
    return ""


def normalize_host(host: str) -> str:
    h = (host or "").strip()
    if h in ("", "@", "."):
        return "@"
    return h.rstrip(".")


def match_records(
    records: list[dict[str, Any]],
    *,
    host: str,
    type_: str,
    destination: str | None = None,
) -> list[dict[str, Any]]:
    host_n = normalize_host(host)
    type_n = type_.upper()
    dest_n = None if destination is None else str(destination).strip()
    out: list[dict[str, Any]] = []
    for rec in records:
        if normalize_host(str(rec.get("host", ""))) != host_n:
            continue
        if str(rec.get("type", "")).upper() != type_n:
            continue
        if dest_n is not None and record_value(rec) != dest_n:
            continue
        out.append(rec)
    return out


def require_mutable_type(type_: str) -> str:
    t = type_.upper()
    if t not in MUTABLE_TYPES:
        raise SystemExit(
            f"Unsupported mutable type {type_!r}. Official create/edit/delete "
            f"docs cover only: {', '.join(sorted(MUTABLE_TYPES))}."
        )
    return t


def build_create_fields(
    *,
    host: str,
    type_: str,
    destination: str,
    ttl: int,
) -> dict[str, Any]:
    t = require_mutable_type(type_)
    fields: dict[str, Any] = {
        "host": normalize_host(host),
        "type": t,
        "ttl": ttl,
    }
    if t == "TXT":
        fields["value"] = destination
    else:
        fields["destination"] = destination
    return fields


def cmd_accounts(args: argparse.Namespace) -> int:
    reg = load_accounts_registry()
    providers = load_providers()
    default_id = str(reg.get("default_account") or "")
    include_deleted = bool(getattr(args, "all", False))
    rows: list[dict[str, Any]] = []
    for acc in list_account_entries(reg, include_deleted=include_deleted):
        prov = providers.get(str(acc.get("provider") or ""), {})
        rows.append(
            {
                "id": acc.get("id"),
                "label": acc.get("label"),
                "owner": acc.get("owner") or "unknown",
                "scope": acc.get("scope") or "",
                "provider": acc.get("provider"),
                "provider_status": prov.get("status", "unknown"),
                "env_api_key": acc.get("env_api_key"),
                "aliases": acc.get("aliases") or [],
                "active": bool(acc.get("active")),
                "soft_deleted": _is_soft_deleted(acc),
                "key_present": account_has_key(acc),
                "default": str(acc.get("id")) == default_id,
                "notes": acc.get("notes") or "",
            }
        )
    hidden = 0
    if not include_deleted:
        hidden = len(list_account_entries(reg, include_deleted=True)) - len(rows)
    print_json(
        {
            "default_account": default_id,
            "accounts": rows,
            "soft_deleted_hidden": hidden,
            "hint": "pass --all to include soft-deleted accounts" if hidden else "",
            "providers_path": str(PROVIDERS_PATH),
            "accounts_path": str(ACCOUNTS_PATH),
        }
    )
    return 0


def cmd_status(args: argparse.Namespace, api_key: str) -> int:
    print_json(api_post("status", {"action": args.action}, api_key=api_key, base_url=args.base_url))
    return 0


def cmd_zones(args: argparse.Namespace, api_key: str) -> int:
    payload = api_post(
        "domains/list",
        {"extended_info": 0 if args.no_extended else 1},
        api_key=api_key,
        base_url=args.base_url,
    )
    print_json(payload)
    return 0


def cmd_list(args: argparse.Namespace, api_key: str) -> int:
    payload = api_post(
        "getDnsRecords",
        {"domain": args.domain},
        api_key=api_key,
        base_url=args.base_url,
    )
    records = extract_records(payload)
    if args.host or args.type:
        host = args.host or ""
        type_ = args.type or ""
        filtered: list[dict[str, Any]] = []
        for rec in records:
            if host and normalize_host(str(rec.get("host", ""))) != normalize_host(host):
                continue
            if type_ and str(rec.get("type", "")).upper() != type_.upper():
                continue
            filtered.append(rec)
        print_json({"status": "ok", "data": {"msg": "filtered", "result": filtered}})
    else:
        print_json(payload)
    return 0


def cmd_add(args: argparse.Namespace, api_key: str) -> int:
    fields = build_create_fields(
        host=args.host,
        type_=args.type,
        destination=args.destination,
        ttl=args.ttl,
    )
    intended = {"domain": args.domain, **fields}

    current = api_post(
        "getDnsRecords",
        {"domain": args.domain},
        api_key=api_key,
        base_url=args.base_url,
    )
    existing = match_records(
        extract_records(current),
        host=fields["host"],
        type_=fields["type"],
        destination=args.destination,
    )
    if existing and not args.allow_duplicate:
        print("Refusing create: identical host+type+value already exists:", file=sys.stderr)
        print_json(existing)
        return 4

    if args.dry_run:
        print_json(
            {
                "dry_run": True,
                "action": "dnsrecords/create",
                "intended": intended,
                "existing_same": existing,
            }
        )
        return 0

    payload = api_post(
        "dnsrecords/create",
        intended,
        api_key=api_key,
        base_url=args.base_url,
    )
    print_json(payload)
    return 0


def cmd_update(args: argparse.Namespace, api_key: str) -> int:
    type_ = require_mutable_type(args.type)
    host = normalize_host(args.host)
    current_state = api_post(
        "getDnsRecords",
        {"domain": args.domain},
        api_key=api_key,
        base_url=args.base_url,
    )
    matches = match_records(
        extract_records(current_state),
        host=host,
        type_=type_,
        destination=args.match_destination,
    )
    if not matches:
        raise SystemExit(
            "No matching record. Narrow with --host/--type and optional "
            "--match-destination, then re-list."
        )
    if len(matches) > 1:
        print(
            "Ambiguous: multiple records match host+type"
            + ("+destination" if args.match_destination else "")
            + ". Refusing silent first-match. Candidates:",
            file=sys.stderr,
        )
        print_json(matches)
        return 5

    before = matches[0]
    new_fields: dict[str, Any] = {}
    if args.ttl is not None:
        new_fields["ttl"] = args.ttl
    if args.destination is not None:
        if type_ == "TXT":
            new_fields["value"] = args.destination
        else:
            new_fields["destination"] = args.destination
    if not new_fields:
        raise SystemExit("Nothing to change: pass --destination and/or --ttl")

    intended = {
        "domain": args.domain,
        "current": {"host": host, "type": type_},
        "new": new_fields,
    }
    after_preview = dict(before)
    after_preview.update(new_fields)
    if "value" in new_fields and "destination" in after_preview:
        after_preview.pop("destination", None)

    if args.dry_run:
        print_json(
            {
                "dry_run": True,
                "action": "dnsrecords/edit",
                "before": before,
                "after_preview": after_preview,
                "intended_request": intended,
            }
        )
        return 0

    payload = api_post(
        "dnsrecords/edit",
        intended,
        api_key=api_key,
        base_url=args.base_url,
    )
    print_json({"response": payload, "before": before, "requested_new": new_fields})
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cdmon_dns.py",
        description=(
            "Maestro multi-account DNS helper "
            "(cdmon Luipy + AMVARA). list / add / update + dry-run"
        ),
    )
    p.add_argument(
        "--account",
        "-a",
        default=None,
        help="Account id or alias from config/dns/accounts.json (default: default_account)",
    )
    p.add_argument("--api-key", default=None, help="Override account API key (avoid in shared logs)")
    p.add_argument(
        "--base-url",
        default=None,
        help="Override provider base URL (default: from providers.json)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    ac = sub.add_parser("accounts", help="List DNS accounts/providers (no secrets)")
    ac.add_argument(
        "--all",
        action="store_true",
        help="Include soft-deleted accounts (e.g. deferred joker)",
    )

    st = sub.add_parser("status", help="Check if an API action endpoint is available")
    st.add_argument("action", help="e.g. getdnsrecords, creatednsrecords, domains/list → check")

    z = sub.add_parser("zones", help="List domains (zones) on the account")
    z.add_argument("--no-extended", action="store_true", help="extended_info=0")

    ls = sub.add_parser("list", help="List DNS records for a domain")
    ls.add_argument("domain")
    ls.add_argument("--host", default=None)
    ls.add_argument("--type", default=None)

    add = sub.add_parser("add", help="Create a DNS record (A/CNAME/TXT)")
    add.add_argument("domain")
    add.add_argument("--host", required=True, help="Relative host; apex = @")
    add.add_argument("--type", required=True, help="A | CNAME | TXT")
    add.add_argument("--destination", required=True, help="IP / target / TXT value")
    add.add_argument("--ttl", type=int, default=900)
    add.add_argument(
        "--allow-duplicate",
        action="store_true",
        help="Allow create even if identical host+type+value exists",
    )
    add.add_argument("--dry-run", action="store_true", help="Show intended create; no mutation")

    up = sub.add_parser("update", help="Update one unambiguously matched record")
    up.add_argument("domain")
    up.add_argument("--host", required=True)
    up.add_argument("--type", required=True, help="A | CNAME | TXT")
    up.add_argument("--destination", default=None, help="New destination/value")
    up.add_argument("--ttl", type=int, default=None, help="New TTL")
    up.add_argument(
        "--match-destination",
        default=None,
        help="Required when multiple same host+type exist: current value to select",
    )
    up.add_argument("--dry-run", action="store_true", help="Show before/after; no mutation")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "accounts":
        return cmd_accounts(args)

    account = resolve_account(args.account)
    provider = resolve_provider(account)
    ensure_provider_ready(account, provider)

    owner = str(account.get("owner") or "unknown")
    scope = str(account.get("scope") or "")
    print(
        f"# dns account={account.get('id')} owner={owner} scope={scope}",
        file=sys.stderr,
    )
    if scope in {"luipy_only", "amvara_only"}:
        print(
            "# NEVER mix Luipy (cdmon-1) and AMVARA (cdmon-2) DNS accounts.",
            file=sys.stderr,
        )

    base_url = args.base_url or str(provider.get("base_url") or DEFAULT_BASE_URL)
    args.base_url = base_url

    api_key = resolve_api_key(args.api_key, account=account)

    if args.command == "status":
        return cmd_status(args, api_key)
    if args.command == "zones":
        return cmd_zones(args, api_key)
    if args.command == "list":
        return cmd_list(args, api_key)
    if args.command == "add":
        return cmd_add(args, api_key)
    if args.command == "update":
        return cmd_update(args, api_key)
    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
