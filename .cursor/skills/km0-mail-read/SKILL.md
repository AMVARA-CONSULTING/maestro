---
name: km0-mail-read
description: >-
  MMS (Maestro Mail System): on-demand read of Luipy KM0 mail
  (luipy@ldeluipy.es), including alias traffic for support@ / forwarded@ /
  info@. Use when Luipy says MMS / Maestro Mail System, or asks to summarize,
  list, search, or fetch mail — never for push/trigger on arrival.
---

# MMS — Maestro Mail System (on-demand)

Catalog id: **`mms`**. Not an MCP server. **Maestro skill + helper CLI** over `doveadm` on **amvara10**.

| Layer | Role |
|-------|------|
| Skill | When/how agents read mail safely |
| `scripts/km0_mail_read.py` | list / last / search / get / attach |
| SSH `amvara10` + km0-mail dovecot | Source of truth |

## When to use

- Luipy asks to **read**, **summarize**, **list**, **search**, or **fetch** mail for `luipy@ldeluipy.es`.
- Mentions **support@**, **forwarded@**, **info@**, Gmail CAF forwards, or “último mail / últimos N / busca…”.
- Luipy explicitly asks to **send** a final outbound from `luipy@ldeluipy.es`
  (usually after an **Octopus** Discord draft + edits).

Do **not** poll, watch the inbox, or fire on new mail. No notifications. On-demand only.

## Tandem with Octopus

Outreach drafts are owned by catalog **`octopus`**. MMS only transports mail.

1. MMS reads inbound → summarize in Discord.
2. Octopus drafts in **Discord** (never Roundcube Drafts).
3. Luipy edits in Discord.
4. MMS sends **only** on explicit “envía / send this” with final To + body.

If send is not wired in the CLI yet, say so; do not stage the draft in the
mailbox.

## Mailbox model

- Real mailbox: **`luipy@ldeluipy.es`** (default).
- Aliases `support@` / `forwarded@` / `info@` → same INBOX (Postfix virtual alias).
- Filter with `--box support|forwarded|info|all`.
- `forwarded` matches `To: forwarded@…` **or** Gmail CAF marker `caf_=forwarded=ldeluipy.es` (CAF often keeps `To: yoelberjaga@gmail.com`).
- Other KM0 users: only if listed in `.env` `KM0_MAIL_READ_USERS` (comma-separated). Default allowlist = `luipy@ldeluipy.es`.

## Credentials

No mailbox password. Access is **host SSH** (`ssh amvara10`) + `docker compose exec dovecot doveadm` under `/opt/km0-mail`. Never invent IMAP passwords for Discord.

Optional `.env`:

| Key | Role |
|-----|------|
| `KM0_MAIL_READ_USERS` | Extra allowlisted mailboxes |
| `KM0_MAIL_SSH` | SSH alias (default `amvara10`) |
| `KM0_MAIL_DIR` | Compose dir (default `/opt/km0-mail`) |

## CLI

```bash
python3 /root/bots/maestro/scripts/km0_mail_read.py mailboxes
python3 /root/bots/maestro/scripts/km0_mail_read.py list -n 10 --box all
python3 /root/bots/maestro/scripts/km0_mail_read.py list -n 5 --box support
python3 /root/bots/maestro/scripts/km0_mail_read.py last --box forwarded
python3 /root/bots/maestro/scripts/km0_mail_read.py search "polski" -n 20 --box all
python3 /root/bots/maestro/scripts/km0_mail_read.py get 19
python3 /root/bots/maestro/scripts/km0_mail_read.py get 19 --no-mark-seen
python3 /root/bots/maestro/scripts/km0_mail_read.py attach 19 \
  --outdir /root/bots/maestro/data/outbound/<thread_id>
python3 /root/bots/maestro/scripts/km0_mail_read.py send --yes \
  --to someone@example.com --cc support@ldeluipy.es \
  --subject "Subject" --body-file /path/to/body.txt
```

Put `--box` / `--user` / `--json` **after** the subcommand (shared parent flags).

### Commands

| Cmd | Behaviour |
|-----|-----------|
| `list -n N` | Newest N headers + snippet |
| `last` | Full newest message; **marks Seen** by default |
| `search Q` | `doveadm TEXT` search (headers+body) |
| `get UID` | Full body; **marks Seen** by default (`--no-mark-seen` to skip) |
| `attach UID` | Save attachments to `--outdir` |
| `send` | Outbound from allowlisted From; **requires `--yes`** |
| `mailboxes` | Show allowlist + boxes |

`send` injects via Postfix on amvara10 (`-f` = `--user`). After a successful
SMTP send it **IMAP-APPENDs the same RFC822 into `Sent`** (`doveadm save`) so
SOGo/Mailcow “Enviados” shows it. That is **not** a second SMTP delivery (no
self-Bcc, no duplicate to recipients). Opt out with `--no-save-sent`.

Never call without Luipy’s explicit final text + send permission.

`--json` available on list/search/get/last for machine-readable output.

### Read flags (Luipy preference)

- Default: mark processed mail **Seen** (`get` / `last` already do this).
- After a **batch review** (Mad Octopus / vs-agenda / “mails nuevos”), mark
  every processed UID Seen even if some were fetched with `--no-mark-seen`.
- **Unread = not yet processed by Maestro.** Do not leave reviewed mail unread
  on purpose.
- Use `--no-mark-seen` only when Luipy asks for a quiet peek.

## Discord / safety

- Summarize in chat; long bodies → outbound `.txt`/`.md` under the thread outbound dir.
- Attachments → outbound only (allowed types). Never paste secrets, tokens, or full `.eml` dumps with credentials into Discord.
- Do **not** delete mail or move folders unless Luipy explicitly asks (CLI has no delete).
- Do **not** save outreach drafts into the mail account. Discord first, always.
- Prefer Spanish/English reply matching the operator; do not put operator chat into Redmine.

## Related

- Stack ops / provisioning: catalog `km0-mail` on amvara10 (`/opt/km0-mail`), hub `#7605`.
- This skill is **Maestro product** (read helper); mid-session durable notes → `#8066`.
