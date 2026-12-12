# FEAT-0-20261212-3004-work-resolver

## Meta
- **Depends on:** 3003 · **P0**

## Clarification
Maestro receives structured `{kind: work|query, prompt, hints?}` — **not** free-form NL routing. No second LLM orchestrator.

## One-sentence diff
Conservative session resolver + durable request ledger for idempotent work acknowledgments (clarify when ambiguous; never auto-resume on weak match).

## Plan
- `maestro/vema/resolver.py`, `ledger.py` (JSON under `state_dir/vema/`)
- Match: owner hard-filter → project → topic/name overlap → recency; thresholds favor **clarification**
- States: received / accepted / queued / running / completed / failed / need_clarification / status_unavailable
- Opaque public refs; Discord thread/chat ids internal only

## Acceptance Criteria
- [x] 0/1/N match policies per brief (1 match still may clarify if score low)
- [x] Duplicate client request id → same ack, no duplicate job
- [x] Ledger survives restart; RAM queue loss documented honestly
