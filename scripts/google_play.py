#!/usr/bin/env python3
"""Maestro Google Play Developer CLI (read-first; gated testing uploads).

Reuses Maestro Google Cloud service-account credentials with the
``androidpublisher`` OAuth scope. Prefer official Android Publisher REST v3.
Never prints credentials, private keys, or access tokens.

Default package: es.ldeluipy.helio3 (Helio-3). Override with --package or
GOOGLE_PLAY_DEFAULT_PACKAGE.

Safety: default operations are read-only. Ephemeral edits are created only
when required for tracks/listings/bundles/details, then deleted. Writing is
limited to ``upload-bundle`` for testing tracks (internal / alpha / beta),
always requiring ``--yes``. Production uploads are refused. Never take actions
that create real economic cost.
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
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

# Same directory as google_cloud.py
_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import google_cloud as gc  # noqa: E402
import jwt  # PyJWT (already on lu-zero)

BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3"
UPLOAD_BASE = "https://androidpublisher.googleapis.com/upload/androidpublisher/v3"
SCOPE = "https://www.googleapis.com/auth/androidpublisher"
DEFAULT_PACKAGE = "es.ldeluipy.helio3"
CACHE_DIR = gc.CACHE_DIR / "play"
TOKEN_CACHE = CACHE_DIR / "androidpublisher_token.json"
MAX_RETRIES = gc.MAX_RETRIES
BACKOFF_BASE_SEC = gc.BACKOFF_BASE_SEC
PLAY_CACHE_TTL_SEC = 300
TESTING_TRACKS = frozenset({"internal", "alpha", "beta"})
RELEASE_STATUSES = frozenset({"draft", "completed", "halted", "inProgress"})
MIN_AAB_BYTES = 1_000_000
UPLOAD_TIMEOUT_SEC = 600


def _ensure_play_cache() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(gc.SECRETS_DIR, 0o700)
        os.chmod(gc.CACHE_DIR, 0o700)
        os.chmod(CACHE_DIR, 0o700)
    except OSError:
        pass


def default_package() -> str:
    env = gc.load_env()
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
    if "private_key" not in data or "client_email" not in data:
        raise SystemExit("Service-account JSON missing private_key/client_email")
    return data


def access_token(*, force_refresh: bool = False) -> str:
    """JWT bearer token with androidpublisher scope. Never print/log token."""
    _ensure_play_cache()
    if not force_refresh and TOKEN_CACHE.is_file():
        try:
            cached = json.loads(TOKEN_CACHE.read_text(encoding="utf-8"))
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
    expires_in = int(payload.get("expires_in") or 3600)
    TOKEN_CACHE.write_text(
        json.dumps(
            {
                "expires_at": time.time() + expires_in,
                "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
                "scope": SCOPE,
                "access_token": token,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(TOKEN_CACHE, 0o600)
    except OSError:
        pass
    gc._harden_secret_tree()
    return str(token)


def _is_transient_http(code: int, body: str) -> bool:
    if code in (429, 500, 502, 503, 504):
        return True
    low = body.lower()
    return any(m in low for m in ("rate limit", "quota", "unavailable", "timeout"))


def _permission_hint(status: int, body: str) -> str | None:
    low = body.lower()
    if status == 401 or "insufficient permissions" in low:
        return (
            "Play Console permission missing for this service account. "
            "Invite maestro@maestro-agent-516111.iam.gserviceaccount.com "
            "in Play Console → Users and permissions (at least App permissions "
            "for viewing app info / releases / store listing)."
        )
    if "access_token_scope_insufficient" in low or "insufficient authentication scopes" in low:
        return "Token lacks androidpublisher scope (CLI bug or wrong credential type)."
    if "migrate to the new publishing api" in low:
        return (
            "Legacy inappproducts API blocked. Use Play Console monetization UI "
            "or the newer monetization.* endpoints when available for this app."
        )
    if status == 404 and "method not found" in low:
        return "Endpoint not available for this API version / package."
    return None


def api_request(
    method: str,
    path: str,
    *,
    query: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    retries: int = MAX_RETRIES,
) -> tuple[int, Any]:
    """Call Android Publisher REST. Returns (status, parsed_json_or_None)."""
    token = access_token()
    q = f"?{urllib.parse.urlencode(query)}" if query else ""
    url = f"{BASE}{path}{q}"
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
                parsed: Any = None
                if raw.strip():
                    parsed = json.loads(raw)
                return resp.status, parsed
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            last_body = exc.read().decode("utf-8", errors="replace")
            if attempt < retries and _is_transient_http(exc.code, last_body):
                time.sleep(BACKOFF_BASE_SEC * (2**attempt))
                if exc.code == 401:
                    access_token(force_refresh=True)
                    token = access_token()
                    headers["Authorization"] = f"Bearer {token}"
                continue
            hint = _permission_hint(exc.code, last_body)
            msg = f"Play API HTTP {exc.code} {method} {path}: {last_body[:500]}"
            if hint:
                raise SystemExit(f"{msg}\nHint: {hint}") from exc
            raise SystemExit(msg) from exc
    raise SystemExit(f"Play API failed after retries: HTTP {last_status} {last_body[:300]}")


def _cache_get(key: str) -> Any | None:
    _ensure_play_cache()
    path = CACHE_DIR / f"{key}.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - float(raw.get("fetched_at", 0)) > PLAY_CACHE_TTL_SEC:
            return None
        return raw.get("data")
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _cache_set(key: str, data: Any) -> None:
    _ensure_play_cache()
    path = CACHE_DIR / f"{key}.json"
    path.write_text(
        json.dumps(
            {
                "fetched_at": time.time(),
                "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
                "data": data,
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


@contextmanager
def ephemeral_edit(package: str) -> Iterator[str]:
    """Create a Play edit for reads; always delete; never commit."""
    status, data = api_request("POST", f"/applications/{package}/edits", body={})
    if status not in (200, 201) or not isinstance(data, dict) or not data.get("id"):
        raise SystemExit(f"Failed to create edit: HTTP {status} {data!r}")
    edit_id = str(data["id"])
    try:
        yield edit_id
    finally:
        try:
            api_request("DELETE", f"/applications/{package}/edits/{edit_id}")
        except SystemExit as exc:
            print(f"# warn: failed to delete ephemeral edit {edit_id}: {exc}", file=sys.stderr)


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True))


def _normalize_track(track: str) -> str:
    t = (track or "").strip().lower()
    if not t:
        raise SystemExit("Missing --track (internal | alpha | beta)")
    if t == "production":
        raise SystemExit(
            "Refusing production track. upload-bundle only allows testing tracks: "
            "internal, alpha, beta."
        )
    if t not in TESTING_TRACKS:
        raise SystemExit(
            f"Unsupported track {track!r}. Allowed testing tracks: "
            + ", ".join(sorted(TESTING_TRACKS))
        )
    return t


def _normalize_status(status: str) -> str:
    s = (status or "draft").strip()
    if s not in RELEASE_STATUSES:
        raise SystemExit(
            f"Unsupported --status {status!r}. Allowed: "
            + ", ".join(sorted(RELEASE_STATUSES))
        )
    return s


def _validate_aab(path: Path) -> Path:
    if not path.is_file():
        raise SystemExit(f"AAB not found: {path}")
    size = path.stat().st_size
    if size < MIN_AAB_BYTES:
        raise SystemExit(
            f"AAB too small ({size} bytes); refusing upload (min {MIN_AAB_BYTES})"
        )
    if path.suffix.lower() != ".aab":
        raise SystemExit(f"Expected .aab file, got: {path.name}")
    return path


def _delete_edit_best_effort(package: str, edit_id: str) -> None:
    try:
        api_request("DELETE", f"/applications/{package}/edits/{edit_id}")
    except SystemExit as exc:
        print(f"# warn: failed to delete edit {edit_id}: {exc}", file=sys.stderr)


def upload_bundle_media(package: str, edit_id: str, aab_path: Path) -> dict[str, Any]:
    """Media upload of an AAB into an open edit. Never prints tokens."""
    token = access_token()
    query = urllib.parse.urlencode({"uploadType": "media"})
    url = f"{UPLOAD_BASE}/applications/{package}/edits/{edit_id}/bundles?{query}"
    raw = aab_path.read_bytes()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/octet-stream",
        "Accept": "application/json",
    }
    last_status = 0
    last_body = ""
    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=UPLOAD_TIMEOUT_SEC) as resp:
                body = resp.read().decode("utf-8")
                parsed: Any = json.loads(body) if body.strip() else {}
                if not isinstance(parsed, dict):
                    raise SystemExit(f"Unexpected upload response: {parsed!r}")
                return parsed
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            last_body = exc.read().decode("utf-8", errors="replace")
            if attempt < MAX_RETRIES and _is_transient_http(exc.code, last_body):
                time.sleep(BACKOFF_BASE_SEC * (2**attempt))
                if exc.code == 401:
                    access_token(force_refresh=True)
                    token = access_token()
                    headers["Authorization"] = f"Bearer {token}"
                continue
            hint = _permission_hint(exc.code, last_body)
            msg = (
                f"Play upload HTTP {exc.code} POST bundles: {last_body[:500]}"
            )
            if hint:
                raise SystemExit(f"{msg}\nHint: {hint}") from exc
            raise SystemExit(msg) from exc
    raise SystemExit(
        f"Play upload failed after retries: HTTP {last_status} {last_body[:300]}"
    )


def _invalidate_track_cache(package: str) -> None:
    path = CACHE_DIR / f"tracks_{package}.json"
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass


def cmd_whoami(_: argparse.Namespace) -> int:
    sa = _sa_info()
    print(f"account\t{sa['client_email']}")
    print(f"gcp_project\t{gc.project_id()}")
    print(f"scope\t{SCOPE}")
    print(f"default_package\t{default_package()}")
    print("credentials\tset")
    # Touch token issuance (validates JWT path) without printing token
    access_token()
    print("androidpublisher_token\tobtained")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    package = args.package or default_package()
    errors: list[str] = []
    try:
        cmd_whoami(argparse.Namespace())
    except SystemExit as exc:
        errors.append(f"whoami: {exc}")

    # API enabled?
    try:
        proc = gc.run_gcloud(
            [
                "services",
                "list",
                "--enabled",
                f"--project={gc.project_id()}",
                "--filter=config.name:androidpublisher.googleapis.com",
                "--format=value(config.name)",
            ]
        )
        enabled = "androidpublisher.googleapis.com" in (proc.stdout or "")
        print(f"api\tandroidpublisher.googleapis.com\t{'ENABLED' if enabled else 'MISSING'}")
        if not enabled:
            errors.append("androidpublisher API not enabled")
    except SystemExit as exc:
        errors.append(f"api check: {exc}")

    # Reviews GET (no edit required)
    try:
        status, data = api_request(
            "GET",
            f"/applications/{package}/reviews",
            query={"maxResults": "1"},
        )
        print(f"probe\treviews\tHTTP_{status}\tok")
    except SystemExit as exc:
        errors.append(f"reviews: {exc}")
        print("probe\treviews\tFAIL")

    # Ephemeral edit + details
    try:
        with ephemeral_edit(package) as edit_id:
            status, data = api_request(
                "GET", f"/applications/{package}/edits/{edit_id}/details"
            )
            title_lang = (data or {}).get("defaultLanguage") if isinstance(data, dict) else None
            print(f"probe\tedit_details\tHTTP_{status}\tlang={title_lang}")
            status2, tracks = api_request(
                "GET", f"/applications/{package}/edits/{edit_id}/tracks"
            )
            n = len((tracks or {}).get("tracks") or []) if isinstance(tracks, dict) else 0
            print(f"probe\ttracks\tHTTP_{status2}\tcount={n}")
    except SystemExit as exc:
        errors.append(f"edit/details: {exc}")
        print("probe\tedit_details\tFAIL")

    # Known limited endpoints
    try:
        api_request("GET", f"/applications/{package}/inappproducts")
        print("probe\tinappproducts\tok")
    except SystemExit as exc:
        msg = str(exc)
        if "migrate to the new publishing api" in msg.lower():
            print("probe\tinappproducts\tBLOCKED_legacy_migrate")
        else:
            print("probe\tinappproducts\tFAIL")
            errors.append(f"inappproducts: {exc}")

    print(
        "limits\ttesting_upload_gated\tno_production\trequires_yes\t"
        "tracks=internal,alpha,beta"
    )
    print(f"package\t{package}")
    if errors:
        print("doctor\tFAIL")
        for e in errors:
            print(f"error\t{e}")
        return 1
    print("doctor\tOK")
    return 0


def cmd_details(args: argparse.Namespace) -> int:
    package = args.package or default_package()
    cache_key = f"details_{package}"
    if not args.refresh:
        cached = _cache_get(cache_key)
        if cached is not None:
            _print_json(cached)
            return 0
    with ephemeral_edit(package) as edit_id:
        _, data = api_request("GET", f"/applications/{package}/edits/{edit_id}/details")
    _cache_set(cache_key, data)
    _print_json(data)
    return 0


def cmd_tracks(args: argparse.Namespace) -> int:
    package = args.package or default_package()
    cache_key = f"tracks_{package}"
    if not args.refresh and not args.track:
        cached = _cache_get(cache_key)
        if cached is not None:
            _print_json(cached)
            return 0
    with ephemeral_edit(package) as edit_id:
        if args.track:
            _, data = api_request(
                "GET",
                f"/applications/{package}/edits/{edit_id}/tracks/{args.track}",
            )
        else:
            _, data = api_request(
                "GET", f"/applications/{package}/edits/{edit_id}/tracks"
            )
            _cache_set(cache_key, data)
    _print_json(data)
    return 0


def cmd_listings(args: argparse.Namespace) -> int:
    package = args.package or default_package()
    cache_key = f"listings_{package}"
    if not args.refresh and not args.language:
        cached = _cache_get(cache_key)
        if cached is not None:
            _print_json(cached)
            return 0
    with ephemeral_edit(package) as edit_id:
        if args.language:
            _, data = api_request(
                "GET",
                f"/applications/{package}/edits/{edit_id}/listings/{args.language}",
            )
        else:
            _, data = api_request(
                "GET", f"/applications/{package}/edits/{edit_id}/listings"
            )
            _cache_set(cache_key, data)
    _print_json(data)
    return 0


def cmd_bundles(args: argparse.Namespace) -> int:
    package = args.package or default_package()
    with ephemeral_edit(package) as edit_id:
        _, data = api_request(
            "GET", f"/applications/{package}/edits/{edit_id}/bundles"
        )
    bundles = (data or {}).get("bundles") if isinstance(data, dict) else None
    if args.limit and bundles:
        data = dict(data)
        data["bundles"] = bundles[: args.limit]
    _print_json(data)
    return 0


def cmd_apks(args: argparse.Namespace) -> int:
    package = args.package or default_package()
    with ephemeral_edit(package) as edit_id:
        _, data = api_request("GET", f"/applications/{package}/edits/{edit_id}/apks")
    _print_json(data)
    return 0


def cmd_reviews(args: argparse.Namespace) -> int:
    package = args.package or default_package()
    query: dict[str, str] = {"maxResults": str(max(1, min(args.limit, 100)))}
    if args.token:
        query["token"] = args.token
    if args.lang:
        query["translationLanguage"] = args.lang
    _, data = api_request("GET", f"/applications/{package}/reviews", query=query)
    if data is None:
        data = {"reviews": []}
    _print_json(data)
    return 0


def cmd_upload_bundle(args: argparse.Namespace) -> int:
    """Upload AAB to a testing track. Requires --yes. Never production."""
    package = args.package or default_package()
    track = _normalize_track(args.track)
    status = _normalize_status(args.status)
    aab_path = _validate_aab(Path(args.aab).expanduser().resolve())
    size = aab_path.stat().st_size
    release_name = (args.name or "").strip() or None
    notes: list[dict[str, str]] = []
    if args.note_en:
        notes.append({"language": "en-US", "text": args.note_en})
    if args.note_es:
        notes.append({"language": "es-ES", "text": args.note_es})

    plan = {
        "action": "upload-bundle",
        "package": package,
        "track": track,
        "status": status,
        "aab": str(aab_path),
        "aab_bytes": size,
        "commit": not args.no_commit,
        "release_name": release_name,
        "release_notes": notes,
    }
    if not args.yes:
        print("plan\trefused_without_--yes")
        _print_json(plan)
        raise SystemExit(
            "Refusing upload-bundle without --yes "
            "(dry plan printed above; no Play write performed)"
        )

    edit_id: str | None = None
    committed = False
    try:
        st, created = api_request("POST", f"/applications/{package}/edits", body={})
        if st not in (200, 201) or not isinstance(created, dict) or not created.get("id"):
            raise SystemExit(f"Failed to create edit: HTTP {st} {created!r}")
        edit_id = str(created["id"])
        print(f"edit\tcreated\t{edit_id}")

        bundle = upload_bundle_media(package, edit_id, aab_path)
        version_code = bundle.get("versionCode")
        if version_code is None:
            raise SystemExit(f"Upload returned no versionCode: {bundle!r}")
        print(f"bundle\tuploaded\tversionCode={version_code}")

        release: dict[str, Any] = {
            "versionCodes": [str(version_code)],
            "status": status,
        }
        if release_name:
            release["name"] = release_name
        if notes:
            release["releaseNotes"] = notes
        track_body = {"track": track, "releases": [release]}
        _, track_resp = api_request(
            "PUT",
            f"/applications/{package}/edits/{edit_id}/tracks/{track}",
            body=track_body,
        )
        print(f"track\tupdated\t{track}\tstatus={status}")

        if args.no_commit:
            print(f"edit\tleft_open\t{edit_id}\t(no commit; delete manually if unused)")
            result = {
                "ok": True,
                "committed": False,
                "editId": edit_id,
                "versionCode": version_code,
                "track": track,
                "status": status,
                "bundle": bundle,
                "trackResponse": track_resp,
            }
            _print_json(result)
            return 0

        _, commit_resp = api_request(
            "POST", f"/applications/{package}/edits/{edit_id}:commit"
        )
        committed = True
        _invalidate_track_cache(package)
        print(f"edit\tcommitted\t{edit_id}")
        result = {
            "ok": True,
            "committed": True,
            "editId": edit_id,
            "versionCode": version_code,
            "track": track,
            "status": status,
            "bundle": bundle,
            "trackResponse": track_resp,
            "commit": commit_resp,
        }
        _print_json(result)
        return 0
    except SystemExit:
        if edit_id and not committed:
            _delete_edit_best_effort(package, edit_id)
        raise


def cmd_capabilities(_: argparse.Namespace) -> int:
    rows = [
        ("whoami", "yes", "SA identity + scoped token"),
        ("doctor", "yes", "Auth + Helio-3 probe"),
        ("details", "yes", "Contact/default language via ephemeral edit"),
        ("tracks", "yes", "List/get release tracks via ephemeral edit"),
        ("listings", "yes", "Store listings via ephemeral edit"),
        ("bundles", "yes", "AAB version codes via ephemeral edit"),
        ("apks", "yes", "APK list via ephemeral edit (often empty if AAB-only)"),
        ("reviews", "yes", "GET reviews (may be empty)"),
        ("inappproducts", "no", "Legacy API blocked (migrate message)"),
        ("orders/voided", "no", "Insufficient Play finance permission"),
        (
            "upload-bundle",
            "gated",
            "Testing tracks only (internal/alpha/beta); requires --yes; no production",
        ),
        ("production upload", "no", "Hard refuse"),
    ]
    print("command\tsupported\tnotes")
    for cmd, supported, notes in rows:
        print(f"{cmd}\t{supported}\t{notes}")
    return 0


def _add_package_arg(sp: argparse.ArgumentParser) -> None:
    sp.add_argument(
        "--package",
        default="",
        help=f"Android package name (default: {DEFAULT_PACKAGE})",
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="google_play.py",
        description=(
            "Maestro Google Play Developer CLI "
            "(read-first; gated testing-track AAB upload)."
        ),
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    w = sub.add_parser("whoami", help="SA + scoped token check")
    w.set_defaults(func=cmd_whoami)

    d = sub.add_parser("doctor", help="Validate Play access for the package")
    _add_package_arg(d)
    d.set_defaults(func=cmd_doctor)

    for name, help_t, func in (
        ("details", "App contact / default language", cmd_details),
        ("tracks", "Release tracks", cmd_tracks),
        ("listings", "Store listings", cmd_listings),
        ("bundles", "App bundles", cmd_bundles),
        ("apks", "APKs", cmd_apks),
        ("reviews", "User reviews", cmd_reviews),
        ("capabilities", "What this CLI can do with current grants", cmd_capabilities),
    ):
        sp = sub.add_parser(name, help=help_t)
        sp.set_defaults(func=func)
        if name != "capabilities":
            _add_package_arg(sp)
        if name in ("details", "tracks", "listings"):
            sp.add_argument("--refresh", action="store_true", help="Bypass short cache")
        if name == "tracks":
            sp.add_argument("--track", default="", help="Single track id (production, alpha, …)")
        if name == "listings":
            sp.add_argument("--language", default="", help="Listing language (en-US, es-ES, …)")
        if name == "bundles":
            sp.add_argument("--limit", type=int, default=0, help="Max bundles to print")
        if name == "reviews":
            sp.add_argument("--limit", type=int, default=20, help="maxResults")
            sp.add_argument("--token", default="", help="Pagination token")
            sp.add_argument("--lang", default="", help="translationLanguage")

    ub = sub.add_parser(
        "upload-bundle",
        help="Upload AAB to a testing track (internal/alpha/beta); requires --yes",
    )
    _add_package_arg(ub)
    ub.add_argument("--aab", required=True, help="Path to .aab file")
    ub.add_argument(
        "--track",
        required=True,
        help="Testing track only: internal | alpha | beta (production refused)",
    )
    ub.add_argument(
        "--status",
        default="draft",
        help="Release status (default: draft). completed rolls out to that track.",
    )
    ub.add_argument("--name", default="", help="Optional release name")
    ub.add_argument("--note-en", default="", help="Optional en-US release notes")
    ub.add_argument("--note-es", default="", help="Optional es-ES release notes")
    ub.add_argument(
        "--no-commit",
        action="store_true",
        help="Upload + assign track but leave edit open (advanced; avoid)",
    )
    ub.add_argument(
        "--yes",
        action="store_true",
        help="Required confirmation for any Play write",
    )
    ub.set_defaults(func=cmd_upload_bundle)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if hasattr(args, "package") and not args.package:
        args.package = ""
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
