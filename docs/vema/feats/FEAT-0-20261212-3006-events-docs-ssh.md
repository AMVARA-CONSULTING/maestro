# FEAT-0-20261212-3006-events-docs-ssh

## Meta
- **Depends on:** 3005 · **P1**

## One-sentence diff
Authenticated event polling (sequence cursor), protocol docs update, and homemac `lhz` LocalForward instructions for private HTTP.

## Plan
- Minimal event log + `GET /vema/v1/events?after=`
- Update `docs/vema/PROTOCOL.md` (align with VEGA draft; Maestro HOW / Qwen WHEN)
- howtohome note: `-L 127.0.0.1:18765:127.0.0.1:<vema_port>`
- No auto tool execution on VEGA for events

## Acceptance Criteria
- [x] Deduped events; categories: completed/failed/clarify/status/notify
- [x] Docs + SSH forward instructions shipped
- [x] Discord workflows still green
