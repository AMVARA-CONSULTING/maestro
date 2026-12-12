# VEMA Phase 1 — Sentinel plan (Maestro Request Gateway)

**Watch set:** `sentinel-vema-maestro-gateway-20261212`  
**Catalog project:** `maestro` (lu-zero `/root/bots/maestro`)  
**Date:** 2026-12-12  
**Redmine:** `#8564`

## Factory note

Maestro catalog entry has **no** `autoagents` install / agent-loop. Sentinel **does not invent** a factory. FEATs live under `docs/vema/feats/`; implementation is executed in-repo on lu-zero (this Sentinel desk) until AutoAgents is enabled for `maestro`.

**VEGA live client:** out of scope. Do not enable `[vema]` transport on homemac.

## Architecture locks (clarification)

```text
Human → VEGA → Laya (tool vs LLM) → Qwen → VEGA Orchestrator → Maestro (when delegate_to_maestro)
```

| Role | Decides |
|------|---------|
| Qwen | **WHEN** Maestro is needed (`delegate_to_maestro` + advisory `kind`) |
| VEGA | Validates structured LLM output; authorized VEMA client call only |
| Maestro | **HOW** to fulfill (info / one-shot / resume / queue / create / clarify) |

Maestro must **not** become a second conversational NL classifier. Ingress accepts **structured** requests (`kind=query|work` + prompt + optional hints). Use catalog + `SessionStore` for HOW; reuse Discord lifecycles.

## Reuse (no second registry)

- `maestro/sessions.py` `SessionStore` / `data/sessions.json`
- `maestro/catalog.py` `CatalogIndex`
- `maestro/thread_queue.py` `ThreadQueueManager` (same bot process)
- `/ca` and `/ca_persist` paths in `maestro/bot.py`
- Operator ACL: `settings.is_allowed_user`

## FEAT order (drain 3001→3006) — implemented 2026-12-12

| # | FEAT | Depends | Deliverable | Status |
|---|------|---------|-------------|--------|
| 1 | `3001-session-query-dtos` | — | Filter helpers + sanitized DTOs | done |
| 2 | `3002-request-gateway-core` | 3001 | In-process `RequestGateway` (info only first) | done |
| 3 | `3003-http-auth-health` | 3002 | Loopback aiohttp + token auth + `/health` | done |
| 4 | `3004-work-resolver` | 3003 | Conservative matching + clarify + idempotent ledger | done |
| 5 | `3005-lifecycle-wire` | 3004 | Resume/queue/create/one-shot via live bot instances | done |
| 6 | `3006-events-docs-ssh` | 3005 | Poll events + protocol docs + `lhz` LocalForward notes + Discord regression | done |

Code: `maestro/vema/*`. Tests: `tests/test_vema_*.py`. Enable: `VEMA_HTTP_*` in `.env` + Maestro restart. VEGA live client still out of scope.

## SSH transport (v1)

Current `lhz`: Mac → lu-zero `-R 127.0.0.1:2223:127.0.0.1:22` (lu-zero reaches Mac SSH).

For VEGA→Maestro HTTP: add **LocalForward on the Mac client**, e.g. `-L 127.0.0.1:18765:127.0.0.1:8765` alongside `lhz`, with Maestro gateway bound to `127.0.0.1:8765` only. Document in 3006; do not public-bind.

## Non-goals

- Headless persist sessions (v1 Discord-backed only)
- Second session registry
- Live VEGA client / `delegate_to_maestro` schema change on homemac (coordinate later)
- Fabricating Cursor progress %
