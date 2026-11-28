# Google Calendar — reference

## Ownership

**Luipy only.** Calendar ID `yoelberjaga@gmail.com`. Catalog `google-luipy`.
Never Amvara calendars.

## No real spend (absolute)

Never enable billing or take billable Google actions. Calendar API use stays on
the existing free/project path; stop if billing is required.

## No API spam / ban risk (absolute)

On failure: stop. No agenda polling loops. Do not retry-spam freeBusy/events.
Ban risk is real.

## Authentication

1. Same SA JSON as google-cloud.
2. JWT → token with `calendar.readonly` or `calendar`.
3. Tokens cached under `data/secrets/google/cache/calendar/` (mode `600`).
4. GCP API: `calendar-json.googleapis.com`.

The personal calendar must be **shared** with
`maestro@maestro-agent-516111.iam.gserviceaccount.com`
(See all event details for reads; Make changes to events for writes).
No extra OAuth client — SA only.

## Endpoints

| Op | HTTP |
|----|------|
| Get calendar | `GET /calendar/v3/calendars/{calendarId}` |
| List/search events | `GET /calendar/v3/calendars/{calendarId}/events` |
| Get event | `GET /calendar/v3/calendars/{calendarId}/events/{eventId}` |
| Create | `POST …/events` |
| Update | `PUT …/events/{eventId}` |
| Delete | `DELETE …/events/{eventId}` |
| Free/busy | `POST /calendar/v3/freeBusy` |

## CLI examples

```bash
python3 /root/bots/maestro/scripts/google_calendar.py whoami
python3 /root/bots/maestro/scripts/google_calendar.py doctor
python3 /root/bots/maestro/scripts/google_calendar.py events list --from 2026-12-01 --to 2026-12-31
python3 /root/bots/maestro/scripts/google_calendar.py events list -q "Reunion"
python3 /root/bots/maestro/scripts/google_calendar.py freebusy --from 2026-12-07T00:00:00 --to 2026-12-08T00:00:00
python3 /root/bots/maestro/scripts/google_calendar.py events create \
  --summary "Focus" --start 2026-12-10 --end 2026-12-11 --all-day --yes
python3 /root/bots/maestro/scripts/google_calendar.py events create \
  --summary "Standup" --start 2026-12-01T09:00:00 --end 2026-12-01T09:30:00 \
  --rrule "FREQ=WEEKLY;COUNT=4" --yes
```

## Caching / retries

| Cache | TTL |
|-------|-----|
| Tokens | ~expires_in − 60s |
| Event list (no search) | 2 minutes |

Transient 429/5xx → up to 4 retries with exponential backoff.

## Validation snapshot (read-only)

* API `calendar-json.googleapis.com` ENABLED.
* Calendar id `yoelberjaga@gmail.com`, timezone `Europe/Madrid`.
* Events list + freeBusy OK (e.g. “Reunion Proyecto Serra” visible).
* No create/update/delete during validation.

## Gaps / manual

| Item | Notes |
|------|-------|
| Calendar display name | API `summary` may be the email, not “Luipy” |
| calendarList | SA may see empty list; access by explicit calendar id |
| Attendees / Meet rooms | Not specialized; raw event JSON if present |
| Write ACL | Needs “Make changes to events” share on the calendar |
