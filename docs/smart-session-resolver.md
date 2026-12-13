# Smart Session Resolver (native)

Plan source: operator brief (Discord attach). This doc tracks what is **shipped** vs next.

## Principles

- Cursor owns persist work and generates `session_summary` (sidecar).
- `SessionStore` owns records (`data/sessions.json`).
- Python ranks candidates; Gemma 4 semantic step is **not** wired yet.
- Discord NL `ca_persist` and VEMA share the same Maestro resolver (VEMA active routing later).
- Explicit `/ca`, `/ca_persist` slash, and in-thread messages bypass the resolver.

## Config (`config.json` → `smart_session`)

```json
"smart_session": {
  "metadata_enabled": true,
  "request_summary_on_first_turn": true,
  "mode": "off",
  "max_candidates": 5,
  "expand_candidates": 10
}
```

| `mode` | Behavior |
|--------|----------|
| `off` | Metadata sidecar only (default). |
| `shadow` | Rank+heuristic decision logged; still creates a new persist thread. |
| `active` | Reserved; today same as shadow for routing (safe). Resume/clarify UX next. |

Override: `MAESTRO_SMART_SESSION_MODE=off|shadow|active`.

## Session metadata

```json
"session_summary": {
  "purpose": "…",
  "current_focus": "…",
  "keywords": ["…"],
  "updated_at": "ISO-UTC"
}
```

Agent appends (stripped before Discord):

```text
<<<MAESTRO_SESSION_SUMMARY>>>
{"purpose":"…","current_focus":"…","keywords":["…"]}
<<<END_MAESTRO_SESSION_SUMMARY>>>
```

## Rollout stages

| Stage | Status |
|-------|--------|
| A Schema + sidecar + store | **Shipped** |
| B Python rank + shadow log | **Shipped** (heuristic; no Gemma yet) |
| C Gemma 4 structured decide | Pending |
| D Cursor ephemeral fallback | Pending |
| E Active Discord resume/clarify UX | Pending |
| F Legacy backfill tool | Stub/list only |
| G VEMA optional `session_ref` fast path | Pending (opaque refs already exist) |

## Tests

```bash
.venv/bin/python scripts/test_smart_session.py
.venv/bin/python scripts/test_idle_sweep.py
```
