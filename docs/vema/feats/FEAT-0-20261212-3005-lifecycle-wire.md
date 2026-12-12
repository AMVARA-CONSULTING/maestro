# FEAT-0-20261212-3005-lifecycle-wire

## Meta
- **Depends on:** 3004 · **P0**

## One-sentence diff
Wire resolved work to live `/ca` and `/ca_persist` lifecycles (same SessionStore + ThreadQueue), posting into the Discord thread for continuity.

## Plan
- Hook gateway to `MaestroBot` methods (extract shared helpers if needed; preserve Discord UX)
- Resume → `thread_queues.enqueue(thread_id, text)`
- New persist → existing `_start_persist_session` (Discord-backed)
- One-shot → existing one-shot path when bounded
- Busy → FIFO, no concurrent Cursor writers

## Acceptance Criteria
- [x] Discord→VEGA→same thread resume path
- [x] VEGA→new persist→Discord continuable
- [x] Busy queues; no double writer
- [x] Discord slash/NL regression tests / manual smoke
