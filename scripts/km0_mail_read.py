#!/usr/bin/env python3
"""On-demand KM0 mailbox tool for Maestro (doveadm/sendmail over ssh amvara10).

Default mailbox: luipy@ldeluipy.es (aliases support@ / forwarded@ / info@ land there).
Live stack (2026-11 cutover): Mailcow at /opt/mailcow-dockerized on amvara10.
No secrets printed. Send only via explicit `send` with --yes (operator confirmed).
"""

from __future__ import annotations

import argparse
import email
import email.header
import email.policy
import email.utils
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from email.message import EmailMessage, Message
from pathlib import Path

DEFAULT_USER = "luipy@ldeluipy.es"
DEFAULT_MAILBOX = "INBOX"
SSH_HOST = os.environ.get("KM0_MAIL_SSH", "amvara10")
# Post-Mailcow defaults (override with KM0_MAIL_* if needed).
COMPOSE_DIR = os.environ.get("KM0_MAIL_DIR", "/opt/mailcow-dockerized")
DOVECOT_SERVICE = os.environ.get("KM0_MAIL_DOVECOT_SERVICE", "dovecot-mailcow")
POSTFIX_SERVICE = os.environ.get("KM0_MAIL_POSTFIX_SERVICE", "postfix-mailcow")
ENV_PATH = Path("/root/bots/maestro/.env")

# Expand later via KM0_MAIL_READ_USERS=a@x,b@y in .env
DEFAULT_ALLOW = ("luipy@ldeluipy.es",)

BOX_FILTERS = {
    "all": None,
    "support": [("HEADER", "To", "support@ldeluipy.es")],
    "info": [("HEADER", "To", "info@ldeluipy.es")],
    # Gmail CAF often keeps To: original Gmail address; match both.
    "forwarded": [
        ("HEADER", "To", "forwarded@ldeluipy.es"),
        ("TEXT", "caf_=forwarded=ldeluipy.es"),
    ],
}


def load_env(path: Path = ENV_PATH) -> dict[str, str]:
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


def allowed_users() -> list[str]:
    env = load_env()
    raw = env.get("KM0_MAIL_READ_USERS", "").strip()
    if raw:
        return [u.strip().lower() for u in raw.split(",") if u.strip()]
    return list(DEFAULT_ALLOW)


def require_user(user: str) -> str:
    user = user.strip().lower()
    allow = allowed_users()
    if user not in allow:
        raise SystemExit(
            f"mailbox not allowlisted: {user} (allowed: {', '.join(allow)})"
        )
    return user


def doveadm(args: list[str], *, timeout: int = 120) -> str:
    """Run doveadm inside Mailcow dovecot-mailcow via ssh."""
    inner = " ".join(shlex.quote(a) for a in ["doveadm", *args])
    remote = (
        f"cd {shlex.quote(COMPOSE_DIR)} && "
        f"docker compose exec -T {shlex.quote(DOVECOT_SERVICE)} "
        f"sh -c {shlex.quote(inner)}"
    )
    cmd = ["ssh", SSH_HOST, remote]
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"doveadm timed out after {timeout}s") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise SystemExit(f"doveadm failed ({proc.returncode}): {err[:500]}")
    return proc.stdout


def decode_hdr(value: str | None) -> str:
    if not value:
        return ""
    parts = email.header.decode_header(value)
    out: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(chunk)
    return "".join(out).strip()


def parse_search_uids(raw: str) -> list[int]:
    uids: list[int] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        # mailbox-guid uid
        bits = line.split()
        if len(bits) >= 2 and bits[-1].isdigit():
            uids.append(int(bits[-1]))
        elif line.isdigit():
            uids.append(int(line))
    # preserve order, unique
    seen: set[int] = set()
    ordered: list[int] = []
    for u in uids:
        if u not in seen:
            seen.add(u)
            ordered.append(u)
    return ordered


def search_uids(
    user: str,
    mailbox: str,
    query: list[str],
) -> list[int]:
    args = ["search", "-u", user, "mailbox", mailbox, *query]
    return parse_search_uids(doveadm(args))


def box_uids(user: str, mailbox: str, box: str) -> list[int]:
    specs = BOX_FILTERS.get(box)
    if specs is None:
        return search_uids(user, mailbox, ["ALL"])
    if box not in BOX_FILTERS:
        raise SystemExit(f"unknown box: {box} (all|support|forwarded|info)")
    # Merge OR clauses (doveadm OR+parens is brittle via docker exec).
    merged: list[int] = []
    seen: set[int] = set()
    for spec in specs:
        q: list[str]
        if spec[0] == "HEADER":
            q = ["HEADER", spec[1], spec[2]]
        elif spec[0] == "TEXT":
            q = ["TEXT", spec[1]]
        else:
            raise SystemExit(f"bad filter spec: {spec}")
        for uid in search_uids(user, mailbox, q):
            if uid not in seen:
                seen.add(uid)
                merged.append(uid)
    return sorted(merged)


def free_search_uids(user: str, mailbox: str, needle: str, box: str) -> list[int]:
    needle = needle.strip()
    if not needle:
        raise SystemExit("empty search")
    # Prefer TEXT (headers+body); fall back already covered.
    hits = set(search_uids(user, mailbox, ["TEXT", needle]))
    if box != "all":
        hits &= set(box_uids(user, mailbox, box))
    return sorted(hits)


def fetch_records(user: str, mailbox: str, uids: list[int], fields: str) -> str:
    if not uids:
        return ""
    uid_list = ",".join(str(u) for u in uids)
    return doveadm(
        ["fetch", "-u", user, fields, "mailbox", mailbox, "uid", uid_list]
    )


def split_fetch_blocks(raw: str) -> list[str]:
    # doveadm separates records with form-feed
    if "\x0c" in raw:
        return [b for b in raw.split("\x0c") if b.strip()]
    # fallback: split on uid: lines
    blocks: list[str] = []
    cur: list[str] = []
    for line in raw.splitlines(keepends=True):
        if line.startswith("uid:") and cur:
            blocks.append("".join(cur))
            cur = [line]
        else:
            cur.append(line)
    if cur:
        blocks.append("".join(cur))
    return blocks


# doveadm fetch field names only — never split on RFC822 headers inside `text:`.
_FETCH_KEY_RE = re.compile(
    r"^(uid|flags|text|mime\.parts|"
    r"hdr\.[A-Za-z0-9_.-]+|"
    r"body\.[A-Za-z0-9_.-]+|"
    r"size\.[A-Za-z0-9_.-]+|"
    r"date\.[A-Za-z0-9_.-]+|"
    r"binary\.[0-9.]+)"
    r":(.*)$",
    re.I,
)


def parse_fetch_block(block: str) -> dict[str, str]:
    data: dict[str, str] = {}
    key: str | None = None
    buf: list[str] = []
    for line in block.splitlines():
        m = _FETCH_KEY_RE.match(line)
        if m:
            if key is not None:
                data[key] = "\n".join(buf).strip() if key == "text" else "\n".join(buf).strip()
            key = m.group(1).lower()
            rest = m.group(2)
            buf = [rest.lstrip()] if rest.strip() else []
        else:
            buf.append(line)
    if key is not None:
        data[key] = "\n".join(buf).strip() if key != "text" else "\n".join(buf)
        if key == "text" and data[key].startswith("\n"):
            data[key] = data[key][1:]
    return data


def summarize_uid(rec: dict[str, str]) -> dict[str, object]:
    flags = rec.get("flags", "")
    return {
        "uid": int(rec.get("uid", "0") or 0),
        "from": decode_hdr(rec.get("hdr.from", "")),
        "to": decode_hdr(rec.get("hdr.to", "")),
        "subject": decode_hdr(rec.get("hdr.subject", "")),
        "date": rec.get("hdr.date", ""),
        "flags": flags,
        "unseen": "\\Seen" not in flags,
        "size": int(rec.get("size.virtual", "0") or 0),
        "snippet": rec.get("body.snippet", "").replace("\n", " ").strip(),
    }


def mark_seen(user: str, mailbox: str, uids: list[int]) -> None:
    if not uids:
        return
    uid_list = ",".join(str(u) for u in uids)
    doveadm(
        ["flags", "add", "-u", user, "\\Seen", "mailbox", mailbox, "uid", uid_list]
    )


def fetch_raw_message(user: str, mailbox: str, uid: int) -> bytes:
    raw = fetch_records(user, mailbox, [uid], "uid text")
    blocks = split_fetch_blocks(raw)
    if not blocks:
        raise SystemExit(f"no message for uid {uid}")
    rec = parse_fetch_block(blocks[0])
    text = rec.get("text", "")
    if not text:
        raise SystemExit(f"empty body for uid {uid}")
    # doveadm text field is the full RFC822 message
    return text.encode("utf-8", errors="surrogateescape")


def safe_filename(name: str, fallback: str) -> str:
    name = name.strip() or fallback
    name = re.sub(r"[^\w.\-+=@]+", "_", name, flags=re.UNICODE)
    return name[:180] or fallback


def iter_attachments(msg: Message) -> list[tuple[str, str, bytes]]:
    """Return (filename, content_type, payload) for non-inline parts with payload."""
    out: list[tuple[str, str, bytes]] = []
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_maintype() == "multipart":
                continue
            disp = (part.get("Content-Disposition") or "").lower()
            filename = part.get_filename()
            if filename:
                filename = decode_hdr(filename)
            elif "attachment" in disp:
                filename = "attachment.bin"
            else:
                # skip plain body parts without filename
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            ctype = part.get_content_type() or "application/octet-stream"
            out.append((filename, ctype, payload))
    return out


def cmd_mailboxes(_: argparse.Namespace) -> int:
    for u in allowed_users():
        mark = " (default)" if u == DEFAULT_USER else ""
        print(f"{u}{mark}")
    print("boxes: all support forwarded info")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    user = require_user(args.user)
    mailbox = args.mailbox
    box = args.box
    n = max(1, int(args.n))
    uids = box_uids(user, mailbox, box)
    if not uids:
        print("no messages")
        return 0
    take = uids[-n:]
    take.reverse()  # newest first
    raw = fetch_records(
        user,
        mailbox,
        take,
        "uid hdr.from hdr.to hdr.subject hdr.date flags size.virtual body.snippet",
    )
    rows = [summarize_uid(parse_fetch_block(b)) for b in split_fetch_blocks(raw)]
    rows.sort(key=lambda r: int(r["uid"]), reverse=True)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            flag = "U" if r["unseen"] else " "
            print(
                f"{r['uid']:>6} {flag}  {r['date'][:32]:<32}  "
                f"{str(r['from'])[:40]:<40}  {r['subject']}"
            )
            if r["snippet"]:
                print(f"         {r['snippet'][:160]}")
    if args.mark_seen:
        mark_seen(user, mailbox, [int(r["uid"]) for r in rows])
    return 0


def cmd_last(args: argparse.Namespace) -> int:
    user = require_user(args.user)
    uids = box_uids(user, args.mailbox, args.box)
    if not uids:
        print("no messages")
        return 0
    return cmd_get(
        argparse.Namespace(
            user=args.user,
            mailbox=args.mailbox,
            uid=uids[-1],
            mark_seen=not args.no_mark_seen,
            no_mark_seen=args.no_mark_seen,
            outdir=args.outdir,
            json=args.json,
            body=True,
            attach=bool(args.attach),
        )
    )


def cmd_search(args: argparse.Namespace) -> int:
    user = require_user(args.user)
    uids = free_search_uids(user, args.mailbox, args.query, args.box)
    if not uids:
        print("no matches")
        return 0
    n = max(1, int(args.n))
    take = uids[-n:]
    take.reverse()
    raw = fetch_records(
        user,
        args.mailbox,
        take,
        "uid hdr.from hdr.to hdr.subject hdr.date flags size.virtual body.snippet",
    )
    rows = [summarize_uid(parse_fetch_block(b)) for b in split_fetch_blocks(raw)]
    rows.sort(key=lambda r: int(r["uid"]), reverse=True)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print(f"matches: {len(uids)} (showing {len(rows)})")
        for r in rows:
            flag = "U" if r["unseen"] else " "
            print(
                f"{r['uid']:>6} {flag}  {r['date'][:32]:<32}  "
                f"{str(r['from'])[:40]:<40}  {r['subject']}"
            )
    if args.mark_seen:
        mark_seen(user, args.mailbox, [int(r["uid"]) for r in rows])
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    user = require_user(args.user)
    uid = int(args.uid)
    raw_bytes = fetch_raw_message(user, args.mailbox, uid)
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    meta = {
        "uid": uid,
        "from": decode_hdr(msg.get("From")),
        "to": decode_hdr(msg.get("To")),
        "cc": decode_hdr(msg.get("Cc")),
        "subject": decode_hdr(msg.get("Subject")),
        "date": msg.get("Date") or "",
        "message_id": msg.get("Message-ID") or "",
    }
    # body text
    body_text = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                try:
                    body_text = part.get_content()
                except Exception:
                    payload = part.get_payload(decode=True) or b""
                    body_text = payload.decode("utf-8", errors="replace")
                break
        if not body_text:
            for part in msg.walk():
                if part.get_content_type() == "text/html" and not part.get_filename():
                    payload = part.get_payload(decode=True) or b""
                    body_text = payload.decode("utf-8", errors="replace")
                    break
    else:
        try:
            body_text = msg.get_content()
        except Exception:
            payload = msg.get_payload(decode=True) or b""
            body_text = payload.decode("utf-8", errors="replace")

    atts = iter_attachments(msg)
    meta["attachments"] = [
        {"filename": n, "content_type": c, "size": len(b)} for n, c, b in atts
    ]

    do_mark = True
    if getattr(args, "no_mark_seen", False):
        do_mark = False
    elif hasattr(args, "mark_seen"):
        do_mark = bool(args.mark_seen)
    if do_mark:
        mark_seen(user, args.mailbox, [uid])
        meta["marked_seen"] = True

    if args.json:
        payload = {**meta, "body": body_text}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"uid: {uid}")
        print(f"from: {meta['from']}")
        print(f"to: {meta['to']}")
        if meta["cc"]:
            print(f"cc: {meta['cc']}")
        print(f"date: {meta['date']}")
        print(f"subject: {meta['subject']}")
        if meta.get("marked_seen"):
            print("marked_seen: yes")
        if meta["attachments"]:
            print("attachments:")
            for a in meta["attachments"]:
                print(f"  - {a['filename']} ({a['content_type']}, {a['size']} bytes)")
        print("---")
        print(body_text.strip() if isinstance(body_text, str) else str(body_text))

    if getattr(args, "attach", False):
        dest = Path(args.outdir or "/tmp/km0-mail-read")
        dest.mkdir(parents=True, exist_ok=True)
        if not atts:
            print("no attachments", file=sys.stderr)
        for i, (name, ctype, blob) in enumerate(atts, 1):
            path = dest / f"{uid}-{safe_filename(name, f'part-{i}.bin')}"
            path.write_bytes(blob)
            print(f"saved: {path} ({ctype}, {len(blob)} bytes)", file=sys.stderr)
    return 0


def cmd_attach(args: argparse.Namespace) -> int:
    user = require_user(args.user)
    uid = int(args.uid)
    raw_bytes = fetch_raw_message(user, args.mailbox, uid)
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    atts = iter_attachments(msg)
    if not atts:
        print("no attachments")
        return 0
    dest = Path(args.outdir or "/tmp/km0-mail-read")
    dest.mkdir(parents=True, exist_ok=True)
    for i, (name, ctype, blob) in enumerate(atts, 1):
        if args.part and i != int(args.part):
            continue
        path = dest / f"{uid}-{safe_filename(name, f'part-{i}.bin')}"
        path.write_bytes(blob)
        print(f"{path}\t{ctype}\t{len(blob)}")
    if args.mark_seen:
        mark_seen(user, args.mailbox, [uid])
    return 0


def parse_addr_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        name, addr = email.utils.parseaddr(part)
        addr = (addr or part).strip().lower()
        if "@" not in addr:
            raise SystemExit(f"invalid address: {part}")
        out.append(addr)
    return out


def build_outbound_message(
    *,
    mail_from: str,
    to_addrs: list[str],
    cc_addrs: list[str],
    subject: str,
    body: str,
) -> bytes:
    msg = EmailMessage()
    msg["From"] = mail_from
    msg["To"] = ", ".join(to_addrs)
    if cc_addrs:
        msg["Cc"] = ", ".join(cc_addrs)
    msg["Subject"] = subject
    msg["Date"] = email.utils.formatdate(localtime=False)
    msg["Message-ID"] = f"<{uuid.uuid4()}@ldeluipy.es>"
    msg["MIME-Version"] = "1.0"
    text = body.replace("\r\n", "\n").strip() + "\n"
    msg.set_content(text)
    return msg.as_bytes()


def postfix_send(
    *,
    envelope_from: str,
    recipients: list[str],
    raw_message: bytes,
    timeout: int = 120,
) -> str:
    if not recipients:
        raise SystemExit("no recipients")
    # Pipe RFC822 into Mailcow postfix-mailcow sendmail on amvara10.
    recip = " ".join(shlex.quote(r) for r in recipients)
    remote = (
        f"cd {shlex.quote(COMPOSE_DIR)} && "
        f"docker compose exec -T {shlex.quote(POSTFIX_SERVICE)} "
        f"sendmail -i -f {shlex.quote(envelope_from)} -- {recip}"
    )
    cmd = ["ssh", SSH_HOST, remote]
    try:
        proc = subprocess.run(
            cmd,
            input=raw_message,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"sendmail timed out after {timeout}s") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="replace")
        raise SystemExit(f"sendmail failed ({proc.returncode}): {err[:500]}")
    return (proc.stdout or b"").decode("utf-8", errors="replace").strip()


DEFAULT_SENT_MAILBOX = os.environ.get("KM0_MAIL_SENT_MAILBOX", "Sent")


def imap_save_sent(
    *,
    user: str,
    raw_message: bytes,
    mailbox: str = DEFAULT_SENT_MAILBOX,
    timeout: int = 120,
) -> None:
    """IMAP APPEND a copy into Sent. Never SMTP — avoids duplicate delivery."""
    user = require_user(user)
    remote = (
        f"cd {shlex.quote(COMPOSE_DIR)} && "
        f"docker compose exec -T {shlex.quote(DOVECOT_SERVICE)} "
        f"doveadm save -u {shlex.quote(user)} -m {shlex.quote(mailbox)}"
    )
    cmd = ["ssh", SSH_HOST, remote]
    try:
        proc = subprocess.run(
            cmd,
            input=raw_message,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"doveadm save (Sent) timed out after {timeout}s") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="replace")
        raise SystemExit(f"doveadm save Sent failed ({proc.returncode}): {err[:500]}")
    # Mark Seen so Sent does not look like unread inbound.
    msgid = ""
    try:
        parsed = email.message_from_bytes(raw_message, policy=email.policy.default)
        msgid = (parsed.get("Message-ID") or "").strip()
    except Exception:
        msgid = ""
    if msgid:
        try:
            doveadm(
                [
                    "flags",
                    "add",
                    "-u",
                    user,
                    "\\Seen",
                    "mailbox",
                    mailbox,
                    "header",
                    "message-id",
                    msgid,
                ],
                timeout=timeout,
            )
        except SystemExit:
            # Copy is already in Sent; Seen is best-effort.
            pass


def cmd_send(args: argparse.Namespace) -> int:
    """Send mail. Requires --yes after explicit Luipy confirmation."""
    if not args.yes:
        raise SystemExit(
            "refusing send without --yes (operator must confirm the final text first)"
        )
    mail_from = require_user(args.user)
    to_addrs = parse_addr_list(args.to)
    if not to_addrs:
        raise SystemExit("--to is required")
    cc_addrs = parse_addr_list(args.cc)
    subject = (args.subject or "").strip()
    if not subject:
        raise SystemExit("--subject is required")

    if args.body_file:
        body = Path(args.body_file).read_text(encoding="utf-8")
    elif args.body is not None:
        body = args.body
    else:
        body = sys.stdin.read()
    if not body.strip():
        raise SystemExit("empty body")

    raw = build_outbound_message(
        mail_from=mail_from,
        to_addrs=to_addrs,
        cc_addrs=cc_addrs,
        subject=subject,
        body=body,
    )
    # SMTP recipients = To+Cc only. Never add the mailbox itself (no self-dup).
    recipients = list(dict.fromkeys([*to_addrs, *cc_addrs]))
    postfix_send(envelope_from=mail_from, recipients=recipients, raw_message=raw)
    saved_sent = False
    if not getattr(args, "no_save_sent", False):
        imap_save_sent(user=mail_from, raw_message=raw)
        saved_sent = True
    result = {
        "ok": True,
        "from": mail_from,
        "to": to_addrs,
        "cc": cc_addrs,
        "subject": subject,
        "bytes": len(raw),
        "saved_sent": saved_sent,
        "sent_mailbox": DEFAULT_SENT_MAILBOX if saved_sent else None,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"sent from={mail_from} to={','.join(to_addrs)} "
            f"cc={','.join(cc_addrs) or '-'} subject={subject!r} bytes={len(raw)} "
            f"saved_sent={'yes' if saved_sent else 'no'}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--user",
        default=DEFAULT_USER,
        help=f"mailbox (default {DEFAULT_USER})",
    )
    shared.add_argument("--mailbox", default=DEFAULT_MAILBOX, help="IMAP folder")
    shared.add_argument(
        "--box",
        default="all",
        choices=sorted(BOX_FILTERS.keys()),
        help="alias filter: all|support|forwarded|info",
    )
    shared.add_argument("--json", action="store_true", help="JSON output")

    p = argparse.ArgumentParser(
        prog="km0_mail_read.py",
        description="Read luipy@ldeluipy.es (and allowlisted) mail via doveadm/ssh",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser(
        "mailboxes",
        parents=[shared],
        help="list allowlisted mailboxes",
    )
    s.set_defaults(func=cmd_mailboxes)

    s = sub.add_parser("list", parents=[shared], help="list newest messages")
    s.add_argument("-n", type=int, default=10, help="how many (default 10)")
    s.add_argument(
        "--mark-seen",
        action="store_true",
        help="mark listed messages Seen",
    )
    s.set_defaults(func=cmd_list)

    s = sub.add_parser(
        "last",
        parents=[shared],
        help="show newest message (marks Seen by default)",
    )
    s.add_argument(
        "--no-mark-seen",
        action="store_true",
        help="do not mark Seen",
    )
    s.add_argument("--outdir", help="directory for optional attachment save")
    s.add_argument(
        "--attach",
        action="store_true",
        help="also save attachments to --outdir",
    )
    s.set_defaults(func=cmd_last, n=1, mark_seen=True, body=True)

    s = sub.add_parser(
        "search",
        parents=[shared],
        help="search TEXT (headers+body)",
    )
    s.add_argument("query")
    s.add_argument("-n", type=int, default=20)
    s.add_argument("--mark-seen", action="store_true")
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("get", parents=[shared], help="fetch one message by UID")
    s.add_argument("uid", type=int)
    s.add_argument(
        "--no-mark-seen",
        action="store_true",
        help="do not mark Seen (default is to mark)",
    )
    s.add_argument("--mark-seen", action="store_true", default=True)
    s.add_argument("--outdir")
    s.add_argument("--attach", action="store_true")
    s.add_argument("--body", action="store_true", default=True)
    s.set_defaults(func=cmd_get)

    s = sub.add_parser(
        "attach",
        parents=[shared],
        help="save attachments for a UID",
    )
    s.add_argument("uid", type=int)
    s.add_argument(
        "--outdir",
        default="/tmp/km0-mail-read",
        help="output directory",
    )
    s.add_argument("--part", type=int, help="1-based attachment index")
    s.add_argument("--mark-seen", action="store_true")
    s.set_defaults(func=cmd_attach)

    s = sub.add_parser(
        "send",
        parents=[shared],
        help="send mail (requires --yes after Luipy confirms final text)",
    )
    s.add_argument("--to", required=True, help="comma-separated To addresses")
    s.add_argument("--cc", default="", help="comma-separated Cc addresses")
    s.add_argument("--subject", required=True)
    s.add_argument("--body", help="body text (else --body-file or stdin)")
    s.add_argument("--body-file", help="read body from file")
    s.add_argument(
        "--yes",
        action="store_true",
        help="confirm send (mandatory; no dry auto-send)",
    )
    s.add_argument(
        "--no-save-sent",
        action="store_true",
        help="do not IMAP-APPEND a copy into Sent after SMTP (default: save)",
    )
    s.set_defaults(func=cmd_send)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
