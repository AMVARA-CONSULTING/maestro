#!/usr/bin/env python3
"""Backup Maestro host memory (gitignored) to OpenCloud Maestro Space.

Tiers
  1 core     sessions, schedules, catalog hosts, contexts, config.json,
             ca-lu-zero prompt, company brand packs. Plain tar.gz.
  2 secrets  .env + data/secrets (except the backup key). AES-256-CBC
             encrypted with a host-local key file that is never uploaded.

Remote layout (Maestro Space):
  maestro_input/maestro-memory/
    core-YYYYMMDDTHHMMSSZ.tar.gz
    secrets-YYYYMMDDTHHMMSSZ.tar.gz.enc
    manifest-YYYYMMDDTHHMMSSZ.json

Rotation: keep the newest KEEP_SETS complete stamp sets; delete older ones.

Auth: if OpenCloud token is expired/invalid, post a Discord home alert
(no secrets) and exit non-zero. Discord alerts are rate-limited.

Examples:
  python3 scripts/maestro_memory_backup.py run
  python3 scripts/maestro_memory_backup.py run --dry-run
  python3 scripts/maestro_memory_backup.py run --tiers core
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/root/bots/maestro")
SPACE_CLI = ROOT / "scripts" / "opencloud_space.py"
REMOTE_DIR = "maestro_input/maestro-memory"
KEY_PATH = ROOT / "data" / "secrets" / "maestro-memory-backup.key"
WORK_DIR = ROOT / "data" / "maestro-memory-backup"
NOTIFY_STATE = ROOT / "data" / "maestro-memory-backup" / "discord-notify-state.json"
KEEP_SETS = 5
DISCORD_NOTIFY_COOLDOWN_SEC = 6 * 3600

# Discord alerts → second Maestro home (config.json homes[1]). Never post secrets.
DEFAULT_GUILD_ID = 687616904088911936
DEFAULT_CHANNEL_ID = 1545493623259398284
HOME_INDEX = 1  # 0-based index into discord.homes[]

STAMP_RE = re.compile(
    r"^(?P<kind>core|secrets|manifest)-(?P<stamp>\d{8}T\d{6}Z)"
    r"(?P<ext>\.tar\.gz\.enc|\.tar\.gz|\.json)$"
)

CORE_FILES = [
    "data/sessions.json",
    "config.json",
    "prompts/ca-lu-zero.md",
]
CORE_GLOBS = [
    "data/sessions.*.json",
    ".cursor/skills/*/references/company-*.md",
]
CORE_DIRS = [
    "data/schedules",
    "catalog/hosts",
    "contexts",
]
SECRETS_FILES = [".env"]
SECRETS_DIRS = ["data/secrets"]


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_env_file(path: Path = ROOT / ".env") -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.is_file():
        return env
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


def ensure_key(path: Path = KEY_PATH) -> Path:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not path.exists():
        path.write_bytes(os.urandom(32))
        path.chmod(0o600)
        print(f"OK\tcreated host-local backup key\t{path}")
    else:
        path.chmod(0o600)
    return path


def collect_core_paths() -> list[Path]:
    paths: list[Path] = []
    for rel in CORE_FILES:
        p = ROOT / rel
        if p.is_file():
            paths.append(p)
    for pattern in CORE_GLOBS:
        paths.extend(sorted(ROOT.glob(pattern)))
    for rel in CORE_DIRS:
        p = ROOT / rel
        if p.is_dir():
            paths.append(p)
    seen: set[Path] = set()
    out: list[Path] = []
    for p in paths:
        rp = p.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        out.append(p)
    return out


def add_path_to_tar(tar: tarfile.TarFile, path: Path) -> list[str]:
    members: list[str] = []
    rel = path.relative_to(ROOT).as_posix()
    if path.is_file():
        tar.add(path, arcname=rel)
        members.append(rel)
        return members
    if path.is_dir():
        for child in sorted(path.rglob("*")):
            if child.is_symlink() or not child.is_file():
                continue
            if child.resolve() == KEY_PATH.resolve():
                continue
            crel = child.relative_to(ROOT).as_posix()
            tar.add(child, arcname=crel)
            members.append(crel)
    return members


def build_core_archive(dest: Path) -> dict:
    paths = collect_core_paths()
    if not paths:
        raise SystemExit("No core paths found")
    members: list[str] = []
    with tarfile.open(dest, "w:gz") as tar:
        for p in paths:
            members.extend(add_path_to_tar(tar, p))
    return {
        "tier": "core",
        "path": str(dest),
        "bytes": dest.stat().st_size,
        "sha256": sha256_file(dest),
        "member_count": len(members),
        "members_sample": members[:40],
    }


def build_secrets_plain_tar(dest: Path) -> list[str]:
    members: list[str] = []
    with tarfile.open(dest, "w:gz") as tar:
        for rel in SECRETS_FILES:
            p = ROOT / rel
            if p.is_file():
                members.extend(add_path_to_tar(tar, p))
        for rel in SECRETS_DIRS:
            p = ROOT / rel
            if p.is_dir():
                members.extend(add_path_to_tar(tar, p))
    if not members:
        raise SystemExit("No secrets paths found")
    return members


def encrypt_file(src: Path, dest: Path, key_path: Path) -> None:
    passphrase = key_path.read_bytes().hex()
    env = os.environ.copy()
    env["MAESTRO_MEM_BACKUP_PASS"] = passphrase
    cmd = [
        "openssl",
        "enc",
        "-aes-256-cbc",
        "-pbkdf2",
        "-iter",
        "200000",
        "-salt",
        "-in",
        str(src),
        "-out",
        str(dest),
        "-pass",
        "env:MAESTRO_MEM_BACKUP_PASS",
    ]
    try:
        subprocess.run(cmd, check=True, env=env, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"openssl enc failed: {exc.stderr.strip()}") from exc


def build_secrets_archive(dest_enc: Path, work: Path) -> dict:
    key = ensure_key()
    plain = work / "secrets-plain.tar.gz"
    members = build_secrets_plain_tar(plain)
    encrypt_file(plain, dest_enc, key)
    plain.unlink(missing_ok=True)
    return {
        "tier": "secrets",
        "path": str(dest_enc),
        "bytes": dest_enc.stat().st_size,
        "sha256": sha256_file(dest_enc),
        "member_count": len(members),
        "members_sample": members[:40],
        "cipher": "openssl aes-256-cbc pbkdf2 iter=200000",
        "key_path": str(key),
        "key_uploaded": False,
    }


def _space_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SPACE_CLI), *args],
        capture_output=True,
        text=True,
    )


def space_put(local: Path, remote: str) -> None:
    proc = _space_cli("put", str(local), remote)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "put failed").strip())
    if proc.stdout:
        print(proc.stdout.rstrip())


def space_rm(remote: str) -> None:
    proc = _space_cli("rm", remote)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "rm failed").strip())
    if proc.stdout:
        print(proc.stdout.rstrip())


def space_ls_names(remote_dir: str) -> list[str]:
    proc = _space_cli("ls", "--json", remote_dir.rstrip("/") + "/")
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "ls failed").strip())
    rows = json.loads(proc.stdout or "[]")
    return [str(r.get("name") or "") for r in rows if r.get("type") == "file"]


def probe_space_auth() -> tuple[bool, str]:
    # Import sibling module without installing package.
    sys.path.insert(0, str(ROOT / "scripts"))
    import opencloud_space as oc  # type: ignore

    return oc.probe_auth()


def _alert_home() -> tuple[int, int]:
    """Return (guild_id, channel_id) for Discord alerts: homes[HOME_INDEX]."""
    cfg = ROOT / "config.json"
    try:
        raw = json.loads(cfg.read_text())
        discord = raw.get("discord") or {}
        homes = discord.get("homes") or []
        if (
            isinstance(homes, list)
            and len(homes) > HOME_INDEX
            and isinstance(homes[HOME_INDEX], dict)
        ):
            home = homes[HOME_INDEX]
            return int(home["guild_id"]), int(home["channel_id"])
        # Fallback if second home missing: still prefer DEFAULT_* (second guild).
        return DEFAULT_GUILD_ID, DEFAULT_CHANNEL_ID
    except Exception:  # noqa: BLE001
        return DEFAULT_GUILD_ID, DEFAULT_CHANNEL_ID


def _notify_cooldown_ok(kind: str) -> bool:
    NOTIFY_STATE.parent.mkdir(parents=True, exist_ok=True)
    state: dict = {}
    if NOTIFY_STATE.is_file():
        try:
            state = json.loads(NOTIFY_STATE.read_text())
        except (OSError, ValueError):
            state = {}
    last = float((state.get("last") or {}).get(kind) or 0)
    now = time.time()
    if now - last < DISCORD_NOTIFY_COOLDOWN_SEC:
        return False
    state.setdefault("last", {})[kind] = now
    NOTIFY_STATE.write_text(json.dumps(state, indent=2) + "\n")
    return True


def discord_home_alert(message: str, *, kind: str = "auth") -> bool:
    """Post to Maestro primary home. Never include secrets. Rate-limited."""
    if not _notify_cooldown_ok(kind):
        print(f"SKIP\tdiscord alert cooldown\tkind={kind}")
        return False
    env = load_env_file()
    token = (os.environ.get("DISCORD_TOKEN") or env.get("DISCORD_TOKEN") or "").strip()
    if not token:
        print("FAIL\tdiscord alert skipped\tDISCORD_TOKEN missing")
        return False
    _guild, channel_id = _alert_home()
    url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
    body = json.dumps({"content": message[:1900]}).encode("utf-8")
    headers = {
        "Authorization": f"Bot {token}",
        "Content-Type": "application/json",
        "User-Agent": "MaestroMemoryBackup (lu-zero)",
    }
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"OK\tdiscord alert\tHTTP {resp.status}\tchannel={channel_id}")
            return True
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:200]
        print(f"FAIL\tdiscord alert\tHTTP {exc.code}\t{detail!r}")
        return False
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL\tdiscord alert\t{type(exc).__name__}: {exc}")
        return False


def group_backup_files(names: list[str]) -> dict[str, dict[str, str]]:
    """stamp -> {core|secrets|manifest: filename}"""
    groups: dict[str, dict[str, str]] = {}
    for name in names:
        m = STAMP_RE.match(name)
        if not m:
            continue
        stamp = m.group("stamp")
        kind = m.group("kind")
        groups.setdefault(stamp, {})[kind] = name
    return groups


def rotate_remote(*, keep: int = KEEP_SETS, dry_run: bool = False) -> dict:
    names = space_ls_names(REMOTE_DIR)
    groups = group_backup_files(names)
    stamps = sorted(groups.keys(), reverse=True)
    keep_stamps = set(stamps[:keep])
    delete_stamps = [s for s in stamps if s not in keep_stamps]
    deleted: list[str] = []
    for stamp in delete_stamps:
        for fname in groups[stamp].values():
            remote = f"{REMOTE_DIR}/{fname}"
            if dry_run:
                print(f"DRY-RUN\trm\t{remote}")
            else:
                space_rm(remote)
                print(f"OK\trotated rm\t{remote}")
            deleted.append(remote)
    # Orphans that do not match stamp pattern: leave alone.
    return {
        "kept": sorted(keep_stamps, reverse=True),
        "deleted_stamps": delete_stamps,
        "deleted_files": deleted,
        "keep": keep,
        "present_stamps": stamps,
    }


def handle_auth_failure(detail: str) -> int:
    print(f"FAIL\tauth\t{detail}")
    msg = (
        "**Maestro memory backup failed** · OpenCloud token expired or invalid.\n"
        "Space upload blocked. Renew `OPENCLOUD_APP_TOKEN` on lu-zero "
        "(amvara10 auth-app), then re-run "
        "`python3 /root/bots/maestro/scripts/maestro_memory_backup.py run`.\n"
        f"Detail: {detail}"
    )
    discord_home_alert(msg, kind="auth")
    return 2


def run_backup(
    *,
    tiers: set[str],
    dry_run: bool,
    keep_local: bool,
    keep_sets: int,
    skip_discord: bool,
) -> int:
    ok, detail = probe_space_auth()
    if not ok:
        if dry_run:
            print(f"DRY-RUN\tauth would fail\t{detail}")
            return 2
        if skip_discord:
            print(f"FAIL\tauth\t{detail}\t(discord skipped)")
            return 2
        return handle_auth_failure(detail)
    print(f"OK\tauth\t{detail}")

    stamp = utc_stamp()
    work = WORK_DIR / stamp
    work.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict] = []
    uploads: list[dict] = []

    if "core" in tiers:
        core_path = work / f"core-{stamp}.tar.gz"
        info = build_core_archive(core_path)
        artifacts.append(info)
        print(
            f"OK\tcore\t{core_path.name}\t{info['bytes']}\tbytes\t"
            f"members={info['member_count']}\tsha256={info['sha256'][:12]}…"
        )

    if "secrets" in tiers:
        sec_path = work / f"secrets-{stamp}.tar.gz.enc"
        info = build_secrets_archive(sec_path, work)
        artifacts.append(info)
        print(
            f"OK\tsecrets\t{sec_path.name}\t{info['bytes']}\tbytes\t"
            f"members={info['member_count']}\tsha256={info['sha256'][:12]}…\t"
            f"key={info['key_path']}"
        )

    artifact_rows = []
    for a in artifacts:
        row = {k: v for k, v in a.items() if k != "path"}
        row["filename"] = Path(a["path"]).name
        artifact_rows.append(row)
    manifest = {
        "created_at": stamp,
        "host": "lu-zero",
        "root": str(ROOT),
        "remote_dir": REMOTE_DIR,
        "tiers": sorted(tiers),
        "keep_sets": keep_sets,
        "artifacts": artifact_rows,
        "notes": [
            "Tier core has no secrets.",
            "Tier secrets is encrypted; decryption key stays on lu-zero only "
            f"({KEY_PATH}) and is never uploaded to OpenCloud.",
            f"Rotation keeps the newest {keep_sets} stamp sets.",
            "Restore: download archives from Maestro Space; decrypt secrets with "
            "openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 using the host key.",
        ],
    }

    man_path = work / f"manifest-{stamp}.json"
    man_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"OK\tmanifest\t{man_path.name}")

    if dry_run:
        print("DRY-RUN\tskip OpenCloud upload + rotation")
        print(json.dumps({"local_dir": str(work), "manifest": manifest}, indent=2))
        return 0

    for a in artifacts:
        name = Path(a["path"]).name
        remote = f"{REMOTE_DIR}/{name}"
        try:
            space_put(Path(a["path"]), remote)
        except RuntimeError as exc:
            err = str(exc)
            if "401" in err or "Authentication" in err or "PermissionDenied" in err:
                if not skip_discord:
                    return handle_auth_failure(
                        "OpenCloud app token expired or invalid during upload (HTTP 401)"
                    )
                return 2
            raise
        uploads.append({"remote": remote, "bytes": a["bytes"], "sha256": a["sha256"]})
        print(f"OK\tuploaded\t{remote}")

    remote_man = f"{REMOTE_DIR}/{man_path.name}"
    space_put(man_path, remote_man)
    uploads.append(
        {
            "remote": remote_man,
            "bytes": man_path.stat().st_size,
            "sha256": sha256_file(man_path),
        }
    )
    print(f"OK\tuploaded\t{remote_man}")

    rotation = rotate_remote(keep=keep_sets, dry_run=False)
    result = {
        "stamp": stamp,
        "remote_dir": REMOTE_DIR,
        "uploads": uploads,
        "rotation": rotation,
        "key_path": str(KEY_PATH) if "secrets" in tiers else None,
    }
    print(json.dumps(result, indent=2))

    if not keep_local:
        shutil.rmtree(work, ignore_errors=True)
        print(f"OK\tcleared local work\t{work}")
    else:
        print(f"OK\tkept local work\t{work}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Backup Maestro memory to OpenCloud Space")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("run", help="Build archives and upload to Maestro Space")
    s.add_argument(
        "--tiers",
        default="core,secrets",
        help="Comma list: core,secrets (default both)",
    )
    s.add_argument("--dry-run", action="store_true", help="Build only; no upload")
    s.add_argument(
        "--keep-local",
        action="store_true",
        help="Keep work dir under data/maestro-memory-backup/",
    )
    s.add_argument(
        "--keep-sets",
        type=int,
        default=KEEP_SETS,
        help=f"Remote stamp sets to keep (default {KEEP_SETS})",
    )
    s.add_argument(
        "--skip-discord",
        action="store_true",
        help="Do not post Discord alerts on auth failure",
    )
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("rotate", help="Apply remote retention only")
    s.add_argument("--keep-sets", type=int, default=KEEP_SETS)
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(func=cmd_rotate)

    return p


def cmd_run(args: argparse.Namespace) -> int:
    tiers = {t.strip() for t in args.tiers.split(",") if t.strip()}
    allowed = {"core", "secrets"}
    bad = tiers - allowed
    if bad:
        raise SystemExit(f"Unknown tiers: {sorted(bad)}")
    if not tiers:
        raise SystemExit("No tiers selected")
    keep = int(args.keep_sets)
    if keep < 1:
        raise SystemExit("--keep-sets must be >= 1")
    return run_backup(
        tiers=tiers,
        dry_run=args.dry_run,
        keep_local=args.keep_local,
        keep_sets=keep,
        skip_discord=bool(args.skip_discord),
    )


def cmd_rotate(args: argparse.Namespace) -> int:
    ok, detail = probe_space_auth()
    if not ok:
        return handle_auth_failure(detail)
    result = rotate_remote(keep=int(args.keep_sets), dry_run=bool(args.dry_run))
    print(json.dumps(result, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
