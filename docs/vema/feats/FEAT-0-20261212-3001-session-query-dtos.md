# FEAT-0-20261212-3001-session-query-dtos

## GitHub Issue
- **Number:** 0
- **Title:** SessionStore query helpers + sanitized DTOs for VEMA
- **Labels:** `vema,maestro,sessions,P0`
- **Created:** 2026-12-12

## Meta
- **Status:** `ready-for-dev` → implementing
- **Priority:** P0
- **Depends on:** none
- **Sentinel watch:** `sentinel-vema-maestro-gateway-20261212`
- **Catalog project:** `maestro`
- **Host:** `lu-zero`

## What's wrong / Why
Cross-channel discovery needs filter APIs over `iter_active()` without exposing secrets or other operators' sessions.

## One-sentence diff
Add owner/project/status filters and sanitized session/project DTOs on top of `SessionStore` / `CatalogIndex`.

## Plan (coder)
- `maestro/vema/session_query.py` (+ maybe `types.py`)
- Never return Cursor transcripts; opaque refs only (hash or prefixed id — not raw chat UUID in public DTO until 3004 policy)
- Unit tests in `tests/test_vema_session_query.py`

## Acceptance Criteria
- [x] Filter active sessions by `owner_id` (hard)
- [x] Optional `project_id` / host filters
- [x] Other owners' sessions never returned
- [x] Catalog list sanitized
- [x] No Cursor / LLM calls
- [x] Unit tests green

## Testing instructions
```bash
cd /root/bots/maestro && .venv/bin/python -m unittest tests.test_vema_session_query -q
```
