---
name: schedules
description: >-
  Create and manage Maestro durable schedules (UTC registry + in-bot ticker).
  Use when Luipy asks to remind, schedule, cron-like check, every N minutes/hours,
  Thursday/Monday at a time, "in N days", or /schedule. Prefer the CLI over
  hand-editing JSON. Not Sentinel /loop.
---

# Maestro schedules (#8524)

Durable schedules live in the **bot daemon** (`maestro.service` ticker ~60s), not
Cursor `/loop` and not host cron.

| Layer | Path |
|-------|------|
| Registry | `data/schedules/registry.json` (+ `runs.jsonl`) |
| Slash | `/schedule` list/add/pause/resume/remove/run/next |
| CLI (agents) | `python3 /root/bots/maestro/scripts/maestro_schedule.py` |
| Module | `maestro/schedules.py` |

## When to use

- Remind / aviso / “el jueves a las 10” / “en 2 días”
- “cada hora / cada 30 min comprueba …”
- List or remove existing schedules

Do **not** use Sentinel sleep/`/loop` for Maestro-owned reminders.

## Actions (pick the cheapest that fits)

| Action | Use when | Cursor? |
|--------|----------|---------|
| `discord_post` | Reminder / ping to a Maestro home (default primary; optional `--guild-id`) | No |
| `redmine_note` | Trail on a ticket (default `#8066`) | No |
| `script` | Allowlisted script under `scripts/schedules/` | No |
| `thread_prompt` | Needs agent judgment; bind to a **persist** `thread_id` | Yes |

For watches (`thread_prompt`), the bot runtime prepends an envelope. The agent
must emit `SCHEDULE_DONE` or `SCHEDULE_STOP` on its own line; the **daemon**
deletes the schedule and posts the Discord notice.

## `how` (UTC)

```
every m:30          every 30 minutes
every h:1           every hour
at dow:thu h:10 m:0 every Thursday 10:00 UTC
at h:9 m:0          every day 09:00 UTC
in d:2              once, in 2 days
on 2026-12-01T09:00 once at that ISO UTC
```

## CLI

```bash
python3 /root/bots/maestro/scripts/maestro_schedule.py list

python3 /root/bots/maestro/scripts/maestro_schedule.py add \
  --name remind-thu \
  --how 'at dow:thu h:10 m:0' \
  --action discord_post \
  --text 'Thursday reminder' \
  --created-by 488728568457854976

# discord_post: always bind the guild where the operator asked (dual-home).
# Session context injects `Discord guild_id: …` — pass it (or export MAESTRO_DISCORD_GUILD_ID).
# NL `/schedule add` and slash auto-fill from the message/interaction guild.
python3 /root/bots/maestro/scripts/maestro_schedule.py add \
  --name other-home-ping \
  --how 'in d:3' \
  --action discord_post \
  --text 'Ping on this guild home' \
  --guild-id 687616904088911936 \
  --created-by 488728568457854976

python3 /root/bots/maestro/scripts/maestro_schedule.py add \
  --name journal-hourly \
  --how 'every h:1' \
  --action thread_prompt \
  --thread-id '<persist-thread-id>' \
  --text 'Check the journal. If finished, reply with SCHEDULE_DONE and why.' \
  --max-runs 48 \
  --created-by 488728568457854976

python3 /root/bots/maestro/scripts/maestro_schedule.py remove --id sched-……
```

Prints JSON with `id` / `next_run_at` on success. Confirm that id to Luipy.

## Agent rules

1. Prefer CLI `add` / `list` / `remove`. Do **not** hand-edit `registry.json`.
2. Simple remind → `discord_post` (or `redmine_note` if they want a ticket trail).
3. **Guild (dual-home):** for `discord_post`, pass `--guild-id` from session
   context (`Discord guild_id: …`) or export `MAESTRO_DISCORD_GUILD_ID`. Slash/NL
   auto-detect the operator's guild. Do not leave guild unset when the ask is
   not on the primary home.
4. Recurring check that needs reasoning → ensure a persist thread exists, then
   `thread_prompt` with that `thread_id`. If none exists, open `/ca_persist` first
   (or ask Luipy which thread), then add the schedule.
5. Always report schedule `id` + `how` + `next_run_at` (+ `guild_id` when set)
   in the Discord reply.
6. No secrets in `--text` / prompts.
7. Dead thread → runtime deletes the schedule (no reopen). `/thread_end` cleans
   bound schedules.

## Slash

Operators may use `/schedule` directly; same registry. NL can also invoke
`schedule_add` / `schedule_list` / `schedule_remove` via the router.
