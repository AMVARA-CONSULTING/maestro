---
name: weekly
description: >-
  Weekly: fill Yoel Redmine time entries from Maestro chats + Redmine evidence.
  Propose KEEP/DROP (Plan A: Discord user luipy56), confirm with Luipy, then SQL
  INSERT as Yoel (user_id=77) only. Use when Luipy says Weekly, horas semanales,
  time backfill, or asks to review/apply Redmine hours for a day/week.
disable-model-invocation: true
---

# Weekly (Yoel Redmine time)

Opt-in desk to **review and book Yoel's Redmine hours** from Maestro evidence.
Skill id: **`weekly`**. Display name: **Weekly**.

Load **only** when Luipy names it (`Weekly`, `Activa Weekly`, horas semanales,
time backfill, “mismas horas para el día X”). Do **not** load for normal
`redmine-notes` journals, fleet ops, or unrelated Redmine reads.

## Purpose

| Do | Do not |
|----|--------|
| Propose hours from evidence | Invent hours with no transcript/journal/operator fact |
| Filter **Luipy** vs Ralf / others | Book Ralf (`_ralfroeber_`) work as Yoel |
| Confirm, then SQL as **Yoel** | POST time as MaestroBot (API 403/422) |
| KEEP existing rows; add deltas | Overwrite or delete other people's time |
| Snapshot BEFORE / AFTER | Fan-out journal notes for every ticket |

## Hard constants

| Item | Value |
|------|--------|
| Yoel | `user_id=77`, `author_id=77` |
| MaestroBot | `user_id=86` (journals only; **not** Yoel time) |
| Activity | `activity_id=10` (Service Management) |
| DB path | `ssh amvara3` → `docker exec -i redmine7_postgres` → `psql` |
| Secrets | Container `POSTGRES_*` / Maestro `.env` — **never** Discord |
| Outbound | `data/outbound/<thread_id>/` → `horas-*-PROPUESTA.md`, KEEP/DROP CSV, `time-BEFORE|AFTER|APPLY-*` |

## Plan A (default)

1. Gather evidence for the requested day(s) or ISO week:
   - Cursor `agent-transcripts` with `Discord user: luipy56`
   - MaestroBot journals (`user_id=86`) in the Madrid day window
   - Existing Yoel `time_entries` for those `spent_on` dates
2. Drop anything whose Discord user is `_ralfroeber_` (or non-luipy) unless Luipy
   explicitly claims it.
3. Emit **KEEP / DROP / FLAGS** — review only; **do not SQL yet**.
4. Wait for confirm / tweaks (`go`, `aplica`, bumps, ticket moves, comment text).
5. On confirm: transaction with BEFORE check → `INSERT` → AFTER sum check →
   `OK_COMMITTED` / `ROLLBACK` on mismatch.

**Plan B:** Luipy marks yes/no on an unfiltered list (fallback if Plan A is weak).

## Evidence rules

- Prefer **real** Luipy prompts + material agent outcomes over thin lookups.
- Fold duplicate oneshots of the same question into one KEEP line.
- Operator override wins (e.g. “Glück was Ralf → DROP even if luipy56 chatted”).
- Manual facts Luipy states (lunch, travel, La Pineda, exposition talk) are
  valid KEEP when they name day + hours + ticket (or Extra Todos `#7103`).
- Do not double-count: same ticket across days is OK if the **work** differs
  (e.g. mitigate Tue, patch+close Fri).

## Hours math

- Read current Yoel sum for the day **before** proposing adds.
- Keep autoagents / partial rows (e.g. `0.11`) unless Luipy says otherwise.
- Propose **deltas** (`+h`), not replacements, unless Luipy asks to change a row.
- After apply, verify `SUM(day) == expected` (float tolerance `0.001`).

## Comments

Default: **exact issue subject** as `comments`.

Optional suffix when Luipy asks for a description:

```text
[Yoel] Extra Todos | La Pineda procedures + talk on Maestro exhibition
```

## SQL shape (Yoel only)

```sql
INSERT INTO time_entries (
  project_id, user_id, issue_id, hours, comments, activity_id,
  spent_on, tyear, tmonth, tweek, created_on, updated_on, author_id
)
SELECT i.project_id, 77, <issue_id>, <hours>, '<comments>', 10,
  '<YYYY-MM-DD>', <year>, <month>, <iso_week>, NOW(), NOW(), 77
FROM issues i WHERE i.id = <issue_id>;
```

- Wrap in `BEGIN` … `COMMIT` with `DO` blocks that abort on wrong pre/post sums.
- `project_id` always from `issues.project_id` for that issue.
- `tweek` = ISO week of `spent_on`.
- **Authorized exception** to the usual Redmine “SELECT only” SQL policy:
  Weekly may `INSERT` **Yoel** `time_entries` after Luipy confirms. Never
  `UPDATE`/`DELETE` other users' rows. Never schema changes.
- **Never** book hours as **MaestroBot** / Maestro login. Weekly is Yoel only.
  Do not invent MaestroBot `time_entries` on billed CMDIP (`dip-re`) tickets.

## Proposal format (Discord-safe)

No Markdown pipe tables in Discord chat. Prefer monospace block or bullets.
Outbound may use Markdown tables in files.

```text
Day YYYY-MM-DD  already=X.XX
KEEP → +Y.YY
  +h  issue  subject / why  evidence-stamp
DROP
  why
FLAGS
  open questions
Confirm before SQL
```

## Common tickets

| Id | Subject (approx) | Use |
|----|------------------|-----|
| 7103 | `[Yoel] Extra Todos` | Admin, hours backfill, errands, soft work |
| 8066 | `[YOEL] Maestro Bot` | Maestro product (only when clearly product) |
| 7759 / 8462 | econsultants | Prefer the ticket Luipy names; website vs KM0/eCONS |

## Outbound files

| File | Role |
|------|------|
| `horas-<days>-PROPUESTA.md` | Human review |
| `horas-<days>-KEEP.csv` | Rows to insert |
| `horas-<days>-DROP.csv` | Rejected with reason |
| `time-BEFORE-yoel-*.txt` | Snapshot |
| `time-AFTER-yoel-*.txt` | Verify |
| `time-APPLY-REPORT-*.md` | What landed |

## Relation to other skills

- **`redmine-notes`**: MaestroBot journals (ASD-STE100 + Textile). Not Yoel time.
- **Weekly**: Yoel `time_entries` via SQL after confirm.
- Do not post time-entry secrets or SQL passwords to Discord.
