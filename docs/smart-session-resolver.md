# Smart Session Resolver (native)

Plan source: operator brief (Discord attach). Manual UAT: `docs/smart-session-uat.md`.

## Principles

- Cursor owns persist work and generates `session_summary` (sidecar).
- `SessionStore` owns records (`data/sessions.json`).
- Python ranks candidates; **Gemma 4** decides; **Cursor ephemeral** is fallback.
- Discord NL `ca_persist` uses the resolver; VEMA shares schema later.
- Explicit `/ca`, `/ca_persist` slash, and in-thread messages **bypass** the resolver.

## Config (`config.json` → `smart_session`)

```json
"smart_session": {
  "metadata_enabled": true,
  "request_summary_on_first_turn": true,
  "mode": "off",
  "max_candidates": 5,
  "expand_candidates": 10,
  "gemma_model": "gemma4:latest",
  "gemma_timeout_s": 25,
  "cursor_fallback_enabled": true,
  "cursor_fallback_timeout_s": 90
}
```

| `mode` | Behavior |
|--------|----------|
| `off` | Metadata sidecar only (default / safe). |
| `shadow` | Full pipeline logged (rank+Gemma+fallback); **still creates** a new persist thread. |
| `active` | Executes resume / create / clarify. **Do not enable until UAT passes.** |

Override: `MAESTRO_SMART_SESSION_MODE=off|shadow|active`.

## Pipeline

1. Rank eligible sessions (owner, optional project, summary/keywords).
2. If no candidates → `create` (no LLM).
3. Gemma structured JSON (`resume` | `create` | `clarify`).
4. On Gemma failure → Cursor ephemeral JSON decide (optional).
5. On both fail → safe `clarify` (if ≥2 purposeful) or `create` (never invent resume).
6. Validate refs/ownership before return.

Shadow logs `correlation_id`, candidates, source, latencies, `production_behavior=create`.

## Session metadata

```json
"session_summary": {
  "purpose": "…",
  "current_focus": "…",
  "keywords": ["…"],
  "updated_at": "ISO-UTC"
}
```

Agent sidecar (stripped before Discord):

```text
<<<MAESTRO_SESSION_SUMMARY>>>
{"purpose":"…","current_focus":"…","keywords":["…"]}
<<<END_MAESTRO_SESSION_SUMMARY>>>
```

## Rollout stages

| Stage | Status |
|-------|--------|
| A Schema + sidecar + store | **Shipped** |
| B Python rank + shadow log | **Shipped** |
| C Gemma 4 structured decide | **Shipped** |
| D Cursor ephemeral fallback | **Shipped** |
| E Active Discord resume/clarify UX | **Shipped** (mode default off) |
| F Legacy backfill tool | **Ready** (report + `--apply`/`--dry-run`) |
| G VEMA optional `session_ref` | Pending |

## Tools

```bash
.venv/bin/python scripts/test_smart_session.py
.venv/bin/python scripts/smart_session_eval.py --self-check
.venv/bin/python scripts/smart_session_eval.py --self-check --with-gemma
.venv/bin/python scripts/smart_session_backfill.py
.venv/bin/python scripts/smart_session_backfill.py --apply --limit 5 --dry-run
```

## Rollback

Set `smart_session.mode` to `off` or `shadow` and `/restart_maestro`.
