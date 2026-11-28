#!/usr/bin/env python3
"""Maestro Google Calendar CLI (Luipy personal calendar).

Reuses Maestro Google Cloud service-account credentials. Default calendar:
``yoelberjaga@gmail.com`` (Europe/Madrid). Never prints credentials or tokens.

Hard rules:
  - Luipy only (never Amvara).
  - No real spend / no billing.
  - Writes (create/update/delete) require ``--yes``.
  - Validation/tests must stay read-only unless Luipy explicitly asks to mutate.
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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import google_cloud as gc  # noqa: E402
import jwt  # noqa: E402

BASE = "https://www.googleapis.com/calendar/v3"
SCOPE_READONLY = "https://www.googleapis.com/auth/calendar.readonly"
SCOPE_FULL = "https://www.googleapis.com/auth/calendar"
DEFAULT_CALENDAR_ID = "yoelberjaga@gmail.com"
DEFAULT_TZ = "Europe/Madrid"
CACHE_DIR = gc.CACHE_DIR / "calendar"
MAX_RETRIES = gc.MAX_RETRIES
BACKOFF_BASE_SEC = gc.BACKOFF_BASE_SEC
LIST_CACHE_TTL_SEC = 120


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


def default_calendar_id() -> str:
    env = gc.load_env()
    return (
        env.get("GOOGLE_CALENDAR_ID")
        or os.environ.get("GOOGLE_CALENDAR_ID")
        or DEFAULT_CALENDAR_ID
    ).strip()


def default_timezone() -> str:
    env = gc.load_env()
    return (
        env.get("GOOGLE_CALENDAR_TIMEZONE")
        or os.environ.get("GOOGLE_CALENDAR_TIMEZONE")
        or DEFAULT_TZ
    ).strip()


def _token_path(scope: str) -> Path:
    tag = "readonly" if "readonly" in scope else "full"
    return CACHE_DIR / f"calendar_{tag}_token.json"


def access_token(scope: str, *, force_refresh: bool = False) -> str:
    _ensure_cache()
    path = _token_path(scope)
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
    if status in (401, 403) or "forbidden" in low or "not found" in low:
        return (
            "Calendar access missing. Share the calendar with "
            "maestro@maestro-agent-516111.iam.gserviceaccount.com "
            "(Make changes to events for writes; See all event details for reads)."
        )
    if "billing" in low:
        return "Billing-related failure. Do not enable billing from Maestro (no real spend)."
    return None


def api_request(
    method: str,
    path: str,
    *,
    scope: str = SCOPE_READONLY,
    query: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    retries: int = MAX_RETRIES,
) -> tuple[int, Any]:
    token = access_token(scope)
    q = f"?{urllib.parse.urlencode(query)}" if query else ""
    url = f"{BASE}{path}{q}"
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
            msg = f"Calendar HTTP {exc.code} {method} {path}: {last_body[:500]}"
            if hint:
                raise SystemExit(f"{msg}\nHint: {hint}") from exc
            raise SystemExit(msg) from exc
    raise SystemExit(f"Calendar API failed after retries: HTTP {last_status}")


def enc_cal(calendar_id: str) -> str:
    return urllib.parse.quote(calendar_id, safe="")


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


def _resolve_calendar(args: argparse.Namespace) -> str:
    cal = (getattr(args, "calendar", None) or "").strip()
    return cal or default_calendar_id()


def _resolve_tz(args: argparse.Namespace) -> str:
    tz = (getattr(args, "timezone", None) or "").strip()
    return tz or default_timezone()


def _parse_dt(value: str, tz_name: str, *, all_day: bool = False) -> dict[str, str]:
    """Build Calendar API start/end object from date or datetime string."""
    v = value.strip()
    if all_day or (len(v) == 10 and v[4] == "-" and v[7] == "-"):
        # date only YYYY-MM-DD
        return {"date": v[:10]}
    # accept ISO with or without offset
    if v.endswith("Z"):
        return {"dateTime": v, "timeZone": tz_name}
    try:
        dt = datetime.fromisoformat(v)
    except ValueError as exc:
        raise SystemExit(
            f"Invalid datetime {value!r}. Use YYYY-MM-DD or ISO datetime."
        ) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz_name))
    return {"dateTime": dt.isoformat(), "timeZone": tz_name}


def _rfc3339(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def cmd_whoami(_: argparse.Namespace) -> int:
    sa = _sa_info()
    print(f"account\t{sa['client_email']}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"calendar_id\t{default_calendar_id()}")
    print(f"timezone\t{default_timezone()}")
    print(f"scope_read\t{SCOPE_READONLY}")
    print(f"scope_write\t{SCOPE_FULL}")
    access_token(SCOPE_READONLY)
    print("calendar_readonly_token\tobtained")
    print("ownership\tLuipy_only")
    print("limits\tno_real_spend\tno_billing")
    return 0


def cmd_get_calendar(args: argparse.Namespace) -> int:
    cal = _resolve_calendar(args)
    _, data = api_request("GET", f"/calendars/{enc_cal(cal)}")
    _print_json(data)
    return 0


def cmd_events_list(args: argparse.Namespace) -> int:
    cal = _resolve_calendar(args)
    tz = _resolve_tz(args)
    now = datetime.now(ZoneInfo(tz))
    if args.from_dt:
        tmin = _parse_dt(args.from_dt, tz)
        time_min = tmin.get("dateTime") or f"{tmin['date']}T00:00:00Z"
    else:
        time_min = _rfc3339(now - timedelta(days=args.days_back))
    if args.to_dt:
        tmax = _parse_dt(args.to_dt, tz)
        time_max = tmax.get("dateTime") or f"{tmax['date']}T23:59:59Z"
    else:
        time_max = _rfc3339(now + timedelta(days=args.days_ahead))

    query: dict[str, str] = {
        "timeMin": time_min if "T" in time_min else time_min,
        "timeMax": time_max if "T" in time_max else time_max,
        "singleEvents": "true" if args.single_events else "false",
        "orderBy": "startTime" if args.single_events else "updated",
        "maxResults": str(max(1, min(args.limit, 2500))),
        "timeZone": tz,
    }
    if args.query:
        query["q"] = args.query
    if args.page_token:
        query["pageToken"] = args.page_token

    cache_key = None
    if not args.query and not args.page_token and not args.refresh:
        cache_key = f"events_{enc_cal(cal)}_{query['timeMin']}_{query['timeMax']}_{query['maxResults']}"
        cached = _cache_get(cache_key, LIST_CACHE_TTL_SEC)
        if cached is not None:
            _print_json(cached)
            return 0

    # Normalize timeMin/Max when date-only slipped through
    for key in ("timeMin", "timeMax"):
        v = query[key]
        if "T" not in v and len(v) == 10:
            query[key] = f"{v}T00:00:00Z" if key == "timeMin" else f"{v}T23:59:59Z"

    _, data = api_request(
        "GET", f"/calendars/{enc_cal(cal)}/events", query=query
    )
    if cache_key:
        _cache_set(cache_key, data)
    _print_json(data)
    return 0


def cmd_events_get(args: argparse.Namespace) -> int:
    cal = _resolve_calendar(args)
    eid = args.event_id.strip()
    if not eid:
        raise SystemExit("Missing --event-id")
    query = {"timeZone": _resolve_tz(args)}
    _, data = api_request(
        "GET",
        f"/calendars/{enc_cal(cal)}/events/{urllib.parse.quote(eid, safe='')}",
        query=query,
    )
    _print_json(data)
    return 0


def cmd_freebusy(args: argparse.Namespace) -> int:
    cal = _resolve_calendar(args)
    tz = _resolve_tz(args)
    now = datetime.now(ZoneInfo(tz))
    if args.from_dt:
        tmin_obj = _parse_dt(args.from_dt, tz)
        time_min = tmin_obj.get("dateTime") or f"{tmin_obj['date']}T00:00:00"
        if "T" in time_min and "+" not in time_min and not time_min.endswith("Z"):
            time_min = datetime.fromisoformat(time_min).replace(
                tzinfo=ZoneInfo(tz)
            ).isoformat()
    else:
        time_min = now.isoformat()
    if args.to_dt:
        tmax_obj = _parse_dt(args.to_dt, tz)
        time_max = tmax_obj.get("dateTime") or f"{tmax_obj['date']}T23:59:59"
        if "T" in time_max and "+" not in time_max and not time_max.endswith("Z"):
            time_max = datetime.fromisoformat(time_max).replace(
                tzinfo=ZoneInfo(tz)
            ).isoformat()
    else:
        time_max = (now + timedelta(days=args.days_ahead)).isoformat()

    body = {
        "timeMin": time_min if "T" in str(time_min) else f"{time_min}T00:00:00",
        "timeMax": time_max if "T" in str(time_max) else f"{time_max}T23:59:59",
        "timeZone": tz,
        "items": [{"id": cal}],
    }
    # Ensure RFC3339 with offset
    for k in ("timeMin", "timeMax"):
        v = body[k]
        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ZoneInfo(tz))
            body[k] = dt.isoformat()
        except ValueError:
            pass

    _, data = api_request("POST", "/freeBusy", body=body)
    _print_json(data)
    return 0


def _event_body_from_args(args: argparse.Namespace) -> dict[str, Any]:
    tz = _resolve_tz(args)
    all_day = bool(args.all_day)
    if not args.summary:
        raise SystemExit("Missing --summary")
    if not args.start or not args.end:
        raise SystemExit("Missing --start and --end")
    body: dict[str, Any] = {
        "summary": args.summary,
        "start": _parse_dt(args.start, tz, all_day=all_day),
        "end": _parse_dt(args.end, tz, all_day=all_day),
    }
    if args.description:
        body["description"] = args.description
    if args.location:
        body["location"] = args.location
    if args.rrule:
        # RRULE:FREQ=WEEKLY;COUNT=10  or full recurrence line
        rule = args.rrule.strip()
        if not rule.upper().startswith("RRULE:"):
            rule = f"RRULE:{rule}"
        body["recurrence"] = [rule]
    return body


def cmd_events_create(args: argparse.Namespace) -> int:
    if not args.yes:
        raise SystemExit("Refusing create without --yes")
    cal = _resolve_calendar(args)
    body = _event_body_from_args(args)
    status, data = api_request(
        "POST",
        f"/calendars/{enc_cal(cal)}/events",
        scope=SCOPE_FULL,
        query={"timeZone": _resolve_tz(args)},
        body=body,
    )
    print(f"created\tHTTP_{status}\t{(data or {}).get('id')}")
    _print_json(data)
    return 0


def cmd_events_update(args: argparse.Namespace) -> int:
    if not args.yes:
        raise SystemExit("Refusing update without --yes")
    cal = _resolve_calendar(args)
    eid = args.event_id.strip()
    if not eid:
        raise SystemExit("Missing --event-id")
    # GET then patch fields
    _, existing = api_request(
        "GET",
        f"/calendars/{enc_cal(cal)}/events/{urllib.parse.quote(eid, safe='')}",
    )
    if not isinstance(existing, dict):
        raise SystemExit("Event not found")
    tz = _resolve_tz(args)
    if args.summary:
        existing["summary"] = args.summary
    if args.description is not None:
        existing["description"] = args.description
    if args.location is not None:
        existing["location"] = args.location
    if args.start:
        existing["start"] = _parse_dt(args.start, tz, all_day=bool(args.all_day))
    if args.end:
        existing["end"] = _parse_dt(args.end, tz, all_day=bool(args.all_day))
    if args.rrule:
        rule = args.rrule.strip()
        if not rule.upper().startswith("RRULE:"):
            rule = f"RRULE:{rule}"
        existing["recurrence"] = [rule]
    status, data = api_request(
        "PUT",
        f"/calendars/{enc_cal(cal)}/events/{urllib.parse.quote(eid, safe='')}",
        scope=SCOPE_FULL,
        body=existing,
    )
    print(f"updated\tHTTP_{status}\t{eid}")
    _print_json(data)
    return 0


def cmd_events_delete(args: argparse.Namespace) -> int:
    if not args.yes:
        raise SystemExit("Refusing delete without --yes")
    cal = _resolve_calendar(args)
    eid = args.event_id.strip()
    if not eid:
        raise SystemExit("Missing --event-id")
    status, _ = api_request(
        "DELETE",
        f"/calendars/{enc_cal(cal)}/events/{urllib.parse.quote(eid, safe='')}",
        scope=SCOPE_FULL,
    )
    print(f"deleted\t{eid}\tHTTP_{status}")
    return 0


def cmd_capabilities(_: argparse.Namespace) -> int:
    rows = [
        ("whoami", "yes", "SA + readonly token"),
        ("calendar", "yes", "GET calendar metadata"),
        ("events list/search", "yes", "List/search with time window"),
        ("events get", "yes", "Event details by id"),
        ("freebusy", "yes", "Busy intervals"),
        ("events create/update/delete", "gated", "Requires --yes"),
        ("recurring / all-day", "yes", "RRULE + date-only start/end"),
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
                "--filter=config.name:calendar-json.googleapis.com",
                "--format=value(config.name)",
            ]
        )
        enabled = "calendar-json.googleapis.com" in (proc.stdout or "")
        print(
            f"api\tcalendar-json.googleapis.com\t{'ENABLED' if enabled else 'MISSING'}"
        )
        if not enabled:
            errors.append("calendar-json API not enabled")
    except SystemExit as exc:
        errors.append(f"api: {exc}")

    cal = _resolve_calendar(args) if hasattr(args, "calendar") else default_calendar_id()
    try:
        _, meta = api_request("GET", f"/calendars/{enc_cal(cal)}")
        print(
            f"calendar\t{(meta or {}).get('id')}\t"
            f"summary={(meta or {}).get('summary')}\t"
            f"tz={(meta or {}).get('timeZone')}"
        )
    except SystemExit as exc:
        errors.append(f"calendar: {exc}")
        print("calendar\tFAIL")

    try:
        tz = default_timezone()
        now = datetime.now(ZoneInfo(tz))
        query = {
            "timeMin": _rfc3339(now),
            "timeMax": _rfc3339(now + timedelta(days=14)),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": "5",
            "timeZone": tz,
        }
        _, ev = api_request("GET", f"/calendars/{enc_cal(cal)}/events", query=query)
        n = len((ev or {}).get("items") or [])
        print(f"probe\tevents\tcount={n}")
    except SystemExit as exc:
        errors.append(f"events: {exc}")
        print("probe\tevents\tFAIL")

    try:
        tz = default_timezone()
        now = datetime.now(ZoneInfo(tz))
        body = {
            "timeMin": now.isoformat(),
            "timeMax": (now + timedelta(days=14)).isoformat(),
            "timeZone": tz,
            "items": [{"id": cal}],
        }
        _, fb = api_request("POST", "/freeBusy", body=body)
        busy = ((fb or {}).get("calendars") or {}).get(cal, {}).get("busy") or []
        print(f"probe\tfreebusy\tbusy_slots={len(busy)}")
    except SystemExit as exc:
        errors.append(f"freebusy: {exc}")
        print("probe\tfreebusy\tFAIL")

    print("limits\tread_validation\tno_mutate_in_doctor\tno_real_spend")
    print("ownership\tLuipy_only\tnever_Amvara")
    if errors:
        print("doctor\tFAIL")
        for e in errors:
            print(f"error\t{e}")
        return 1
    print("doctor\tOK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="google_calendar.py",
        description="Maestro Google Calendar CLI (Luipy).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("whoami", help="SA + defaults").set_defaults(func=cmd_whoami)
    sub.add_parser("capabilities", help="Supported ops").set_defaults(
        func=cmd_capabilities
    )

    d = sub.add_parser("doctor", help="Read-only validation")
    d.add_argument("--calendar", default="")
    d.set_defaults(func=cmd_doctor)

    c = sub.add_parser("calendar", help="GET calendar metadata")
    c.add_argument("--calendar", default="")
    c.set_defaults(func=cmd_get_calendar)

    fb = sub.add_parser("freebusy", help="Free/busy query")
    fb.add_argument("--calendar", default="")
    fb.add_argument("--timezone", default="")
    fb.add_argument("--from", dest="from_dt", default="")
    fb.add_argument("--to", dest="to_dt", default="")
    fb.add_argument("--days-ahead", type=int, default=14)
    fb.set_defaults(func=cmd_freebusy)

    ev = sub.add_parser("events", help="Event list/get/create/update/delete")
    ev_sub = ev.add_subparsers(dest="events_cmd", required=True)

    el = ev_sub.add_parser("list", help="List or search events")
    el.add_argument("--calendar", default="")
    el.add_argument("--timezone", default="")
    el.add_argument("--from", dest="from_dt", default="")
    el.add_argument("--to", dest="to_dt", default="")
    el.add_argument("--days-ahead", type=int, default=14)
    el.add_argument("--days-back", type=int, default=0)
    el.add_argument("--query", "-q", default="", help="Free-text search")
    el.add_argument("--limit", type=int, default=25)
    el.add_argument("--page-token", default="")
    el.add_argument(
        "--no-single-events",
        dest="single_events",
        action="store_false",
        help="Do not expand recurring instances",
    )
    el.set_defaults(func=cmd_events_list, single_events=True, refresh=False)
    el.add_argument("--refresh", action="store_true")

    eg = ev_sub.add_parser("get", help="Get one event")
    eg.add_argument("--calendar", default="")
    eg.add_argument("--timezone", default="")
    eg.add_argument("--event-id", required=True)
    eg.set_defaults(func=cmd_events_get)

    ec = ev_sub.add_parser("create", help="Create event (requires --yes)")
    ec.add_argument("--calendar", default="")
    ec.add_argument("--timezone", default="")
    ec.add_argument("--summary", required=True)
    ec.add_argument("--start", required=True, help="YYYY-MM-DD or ISO datetime")
    ec.add_argument("--end", required=True)
    ec.add_argument("--description", default="")
    ec.add_argument("--location", default="")
    ec.add_argument("--all-day", action="store_true")
    ec.add_argument("--rrule", default="", help="e.g. FREQ=WEEKLY;COUNT=4")
    ec.add_argument("--yes", action="store_true")
    ec.set_defaults(func=cmd_events_create)

    eu = ev_sub.add_parser("update", help="Update event (requires --yes)")
    eu.add_argument("--calendar", default="")
    eu.add_argument("--timezone", default="")
    eu.add_argument("--event-id", required=True)
    eu.add_argument("--summary", default="")
    eu.add_argument("--start", default="")
    eu.add_argument("--end", default="")
    eu.add_argument("--description", default=None)
    eu.add_argument("--location", default=None)
    eu.add_argument("--all-day", action="store_true")
    eu.add_argument("--rrule", default="")
    eu.add_argument("--yes", action="store_true")
    eu.set_defaults(func=cmd_events_update)

    ed = ev_sub.add_parser("delete", help="Delete event (requires --yes)")
    ed.add_argument("--calendar", default="")
    ed.add_argument("--event-id", required=True)
    ed.add_argument("--yes", action="store_true")
    ed.set_defaults(func=cmd_events_delete)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
