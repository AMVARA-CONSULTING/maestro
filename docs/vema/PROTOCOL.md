# VEMA Protocol (Maestro side) — Phase 1

## Roles

| Layer | Decides |
|-------|---------|
| Qwen (on VEGA) | **WHEN** Maestro is needed (`delegate_to_maestro` + advisory kind) |
| VEGA Orchestrator | Validates structured LLM output; authorized client call only |
| Maestro Request Gateway | **HOW** to fulfill (info / oneshot / resume / queue / create / clarify) |

Maestro is **not** a second conversational NL classifier. Ingress is structured JSON.

## Transport (v1)

- Maestro binds **loopback only** (`127.0.0.1:<port>`, default `8765`).
- Auth: `Authorization: Bearer <VEMA_HTTP_TOKEN>` → Discord `owner_id`.
- Homemac reaches Maestro via SSH **LocalForward** (see `contexts/howtohome` / below).

### SSH LocalForward (alongside `lhz`)

Current `lhz` typically uses RemoteForward so lu-zero can SSH the Mac (`-R 127.0.0.1:2223:127.0.0.1:22`).

For VEGA → Maestro HTTP, baked into Mac `lhz` / `lhzv` (`~/.zsh_home_tunnel`):

```bash
-L 127.0.0.1:18765:127.0.0.1:8765
```

Then VEGA talks to `http://127.0.0.1:18765/vema/v1/...`. Do not public-bind the gateway.

## HTTP routes

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/vema/v1/health` | no | Liveness + coarse counters |
| POST | `/vema/v1/query` | yes | Read-only ops |
| POST | `/vema/v1/work` | yes | Work resolve + lifecycle |
| GET | `/vema/v1/events?after=` | yes | Poll sequence events |

## Query ops (`kind=query`)

`health` · `list_projects` · `list_sessions` · `session_meta` · `queue_state` · `request_status`

Session DTOs use opaque `ref` (`vs_…`). Never expose Cursor transcripts or other operators' sessions. **active ≠ busy/running.**

## Work (`kind=work`)

Body: `{ "kind": "work", "prompt": "…", "client_request_id": "…", "hints": { … } }`

Hints (optional): `project_id`, `host`, `session_ref`, `topic`, `prefer` (`info|oneshot|persist|resume`).

Maestro resolves conservatively; weak or multi matches → `need_clarification`. Duplicate `client_request_id` → idempotent ledger replay.

## Non-goals (Phase 1)

- Live VEGA client / enabling homemac `[vema]` transport
- Headless persist without Discord
- Second session registry
- Fabricated progress percentages
