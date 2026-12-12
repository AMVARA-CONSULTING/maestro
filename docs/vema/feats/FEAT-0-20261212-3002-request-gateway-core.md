# FEAT-0-20261212-3002-request-gateway-core

## Meta
- **Depends on:** 3001
- **Priority:** P0
- **Sentinel watch:** `sentinel-vema-maestro-gateway-20261212`

## One-sentence diff
Introduce transport-independent `RequestGateway` that answers structured `query` requests from SessionStore/Catalog/ThreadQueue without Cursor.

## Plan
- `maestro/vema/gateway.py` — `handle_query(op, …)` for: health, list_projects, list_sessions, session_meta, queue_state
- Distinguish `active` vs `busy` (never claim running solely from active)
- No work/resume yet (3004+)

## Acceptance Criteria
- [x] Info paths never call `call_cursor_agent_session`
- [x] Structured JSON-serializable results
- [x] Unit tests with fake store/queue
