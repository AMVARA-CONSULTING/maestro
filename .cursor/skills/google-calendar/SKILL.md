---
name: google-calendar
description: >-
  Luipy-only Google Calendar (yoelberjaga@gmail.com, Europe/Madrid). Never
  Amvara. List/search/get events, free/busy, create/update/delete with --yes.
  Use when Luipy asks about Calendar, agenda, availability, Activa Google
  Calendar, or catalog google-luipy. No real spend. Read-only unless Luipy
  explicitly asks to mutate.
disable-model-invocation: true
---

# Google Calendar (Luipy)

Opt-in. Load when Luipy names **Google Calendar** / **Calendar** / **Activa Google Calendar**, binds **`google-luipy`**, or asks about Luipy agenda / availability via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** Luipy SA. JWT scopes:

| Mode | Scope |
|------|-------|
| Reads | `https://www.googleapis.com/auth/calendar.readonly` |
| Writes | `https://www.googleapis.com/auth/calendar` (requires `--yes`) |

## Ownership (hard rule — never Amvara)

| Item | Owner |
|------|-------|
| Calendar `yoelberjaga@gmail.com` | **Luipy** |
| GCP / SA | **Luipy** (`google-luipy`) |

Do **not** use for Amvara calendars. Amvara Calendar asks → refuse and clarify.

## Defaults

| Item | Value |
|------|-------|
| Calendar ID | `yoelberjaga@gmail.com` |
| Display name in API | often the email (not necessarily “Luipy”) |
| Timezone | `Europe/Madrid` |
| Env | `GOOGLE_CALENDAR_ID`, `GOOGLE_CALENDAR_TIMEZONE` |

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents operate Calendar |
| Catalog `google-luipy` | Bound-project CONTEXT |
| `scripts/google_calendar.py` | CLI |
| `scripts/google_cloud.py` | Shared secrets / API enable |
| `data/secrets/google/cache/calendar/` | Tokens + short caches |

## CLI (preferred)

```bash
python3 /root/bots/maestro/scripts/google_calendar.py doctor
python3 /root/bots/maestro/scripts/google_calendar.py calendar
python3 /root/bots/maestro/scripts/google_calendar.py events list --days-ahead 14
python3 /root/bots/maestro/scripts/google_calendar.py events list -q Serra
python3 /root/bots/maestro/scripts/google_calendar.py events get --event-id EVENT_ID
python3 /root/bots/maestro/scripts/google_calendar.py freebusy --days-ahead 7
# writes only with explicit Luipy ask + --yes:
python3 /root/bots/maestro/scripts/google_calendar.py events create --summary "Title" --start "2026-12-01T10:00:00" --end "2026-12-01T11:00:00" --yes
```

## Safety

### No real spend (absolute)

Never enable billing or call paid Google products that incur charges.

### No API spam / ban risk (absolute)

Google Calendar can **permanently ban** abusive API use.

- Minimum calls. Prefer cache. No polling watches on the agenda.
- **On failure: stop** and report once — do not re-spam list/freebusy/create.
- CLI bounded backoff for transients only; agents must not add more retries.

### Privacy

- Personal calendar data: summarize in Discord; avoid dumping full attendee lists / private descriptions unless Luipy asks.
- Never post tokens / SA JSON / `.env`.

### Writes

- `create` / `update` / `delete` require `--yes`.
- Do **not** mutate during validation/tests unless Luipy explicitly orders a change.
- Support all-day (`--all-day` + `YYYY-MM-DD`) and recurring (`--rrule`).

## Related

- Catalog: `contexts/google-luipy/CONTEXT.md`
- Foundation: `google-cloud` (enable `calendar-json.googleapis.com`)
- Details: `reference.md`
- Redmine: `#8066`
