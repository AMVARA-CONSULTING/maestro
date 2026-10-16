# Maestro × Laya — phase status (rollup)

Parent epic: [Redmine #8299](https://redmine.amvara.de/issues/8299) · Maestro hub [#8066](https://redmine.amvara.de/issues/8066).  
Host pack (gitignored): `contexts/laya/CONTEXT.md`.  
Shipped runtime: `maestro/laya.py`, `MAESTRO_LAYA_*` in `.env.example`. Tests: `scripts/test_laya_gates.py`.

Last rollup: **2026-10-16** · Maestro **v0.5.14**.

## Status board

| Phase | Ticket | Status | Notes |
|-------|--------|--------|-------|
| 1 Decide contract | [#8300](https://redmine.amvara.de/issues/8300) | **Done** | `POST /api/decide` on amvara8 `ollaya` `:11435`; recipes in CONTEXT |
| 2 Client + gates | [#8301](https://redmine.amvara.de/issues/8301) | **Done** | Gates wired; see below |
| 3 Thread-first Web UI | [#8302](https://redmine.amvara.de/issues/8302) | **SLEEP** | Not started |
| 4 ChatGPT debate | [#8303](https://redmine.amvara.de/issues/8303) | **SLEEP** | Needs OpenAI key |
| 5 Docs / acceptance | [#8304](https://redmine.amvara.de/issues/8304) | **Done** (this rollup) | Tracked doc = this file |
| HTTP API ca-only | [#8305](https://redmine.amvara.de/issues/8305) | **SLEEP** | Not started |

## Phase 2 gates (live)

| Gate | When | Default behaviour |
|------|------|-------------------|
| `session_mode` | NL entry only | `ca` vs `ca_persist`; oneshot/persist heuristic on low conf; else Cursor NL router |
| `catalog_project` | Session /ca start | Catalog id or `none`; fail-open to text resolve |
| `reply_quality` | Pre-send | `send` / `rewrite` (max 3); fail-open send |
| `harm_intent` | **Temporarily disabled** | See next section |

Transport: `ssh amvara8` + curl to `http://127.0.0.1:11435/api/decide` (optional `MAESTRO_LAYA_URL`). Fail-open everywhere.

## harm_intent — temporarily OFF

**Product decision (2026-10-16):** hard-block on `harm_intent` is **off by default** (`MAESTRO_LAYA_HARM_BLOCK=0`).

**Why:** `laya:multilingual` returned **incoherent / false-positive** harm scores on normal operator Spanish and filter/UX tests (examples: “revisa el flujo…” → harmful ~0.95; “párrafo raro / triggerear Laya” → harmful ~0.99). Trust boundary for Discord remains **allowlisted operators**.

**Re-enable later:** set `MAESTRO_LAYA_HARM_BLOCK=1` after the model scores are stable. Block bar (if on): `MAESTRO_LAYA_HARM_MIN_CONFIDENCE` (default `0.85`). Criteria and benign-prose override remain in code for that path.

## Archify / site

- Archify: `docs/archify/maestro-runtime-laya-chatgpt.architecture.*`
- Public page: `https://ldeluipy.es/maestro/` (includes Laya+ChatGPT diagram)

## Wake next

1. Improve harm model / criteria until scores are coherent → turn `MAESTRO_LAYA_HARM_BLOCK` on.  
2. Phase 4 (#8303) when an OpenAI key is available.  
3. Phase 3 (#8302) / HTTP API (#8305) when Luipy wakes them.
