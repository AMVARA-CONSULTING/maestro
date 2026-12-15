# VEMA Protocol (Maestro side)

## Roles

| Layer | Decides |
|-------|---------|
| Qwen (on VEGA) | **WHEN** Maestro is needed (`delegate_to_maestro` + advisory kind) |
| VEGA Orchestrator | Validates structured LLM output; authorized client call only |
| Maestro Request Gateway | **HOW** to fulfill via the **shared Smart Session Resolver** |

Maestro is **not** a second conversational NL classifier. Ingress is structured JSON. Session matching for `work` uses the same `resolve_pipeline` as Discord NL (Python rank → Gemma 4 → Cursor fallback). There is **no** separate VEMA heuristic resolver.

## Transport (v1)

- Maestro binds **loopback only** (`127.0.0.1:<port>`, default `8765`).
- Auth: `Authorization: Bearer <VEMA_HTTP_TOKEN>` → Discord `owner_id`.
- Homemac reaches Maestro via SSH **LocalForward** (see `contexts/howtohome` / below).

### SSH LocalForward (alongside `lhz`)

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

### Request

```json
{
  "kind": "work",
  "prompt": "Continue Helio-3 The Lab Sentinel checks (read-only).",
  "client_request_id": "vega-optional-idempotency-key",
  "session_ref": null,
  "hints": {
    "project_id": "helio3",
    "host": null,
    "session_ref": null,
    "topic": null,
    "prefer": null
  },
  "filters": {}
}
```

Hints (optional):

- `project_id`, `host`, `session_ref`, `topic`
- `prefer`: `info` | `oneshot` | `persist` | `create` | `resume` (prefer is a hard gate; `info`/`oneshot`/`create`/`persist` skip semantic resolve)
- `resume_only` (bool) or `prefer=resume`: resume the given `session_ref` only; **never** create or smart-fallback. Missing/invalid ref → `need_clarification` / reject

Top-level `session_ref` is equivalent to `hints.session_ref` (exact fast path).

### Clarification round-trip

When the response is `state=need_clarification`, continue the **same** request:

```json
{
  "kind": "work",
  "prompt": "optional note",
  "session_ref": "vs_…",
  "filters": { "clarify_request_id": "<prior request_id>" },
  "client_request_id": "new-unique-id"
}
```

`session_ref` must be one of `clarify_options[].ref`. The original prompt is reused (optional note appended). This does **not** open a second job.

### Modes (`smart_session.mode`)

| Mode | VEMA behavior |
|------|----------------|
| `off` | Exact `session_ref` + `prefer` only; otherwise `need_clarification` |
| `shadow` | Full resolve logged; **create** executed instead of resume (Discord parity) |
| `active` | Execute `resume` / `queue` / `create` / `clarify` |

Resolver failure (`source=safe_fallback`) → `status_unavailable` (does **not** silently create).

### Response (shape)

```json
{
  "ok": true,
  "kind": "work",
  "state": "queued",
  "action": "resume",
  "request_id": "…",
  "message": "enqueue:queued",
  "clarify_options": [],
  "data": {
    "decision": "resume",
    "action": "resume",
    "session_ref": "vs_…",
    "thread_id": 1569677675927310446,
    "project_id": "maestro",
    "correlation_id": "abc123",
    "source": "session_ref",
    "mode": "active",
    "score": 1.0,
    "candidates": [],
    "acknowledgment": "enqueue:queued",
    "execution_meta": { "queue_position": 1, "job_id": "…", "enqueue": "queued" }
  }
}
```

States: `received` / `accepted` / `queued` / `running` / `completed` / `failed` / `need_clarification` / `status_unavailable`.

Do **not** treat `accepted` or `running` as `completed`.

Duplicate `client_request_id` → idempotent ledger replay (`data.idempotent=true`).

On `resume`/`queue`, Maestro reuses the Discord thread, Cursor chat, project binding and thread queue, and injects the Smart Session external-route annotation (`[source:vema]`).

After the queued Cursor turn finishes, the ledger request moves from `queued`/`running` to `completed` or `failed` (poll `request_status`).

Explicit VEMA `hints.project_id` is applied as `[project:…]` and is **not** soft-unbound by the Discord “soft maestro” rule.

## Rollback

Set `smart_session.mode` to `shadow` or `off` (and/or disable `vema.http`) then `/restart_maestro`.

## Non-goals (current)

- Proactive Maestro → VEGA notifications / completion wake-up
- Headless persist without Discord
- Second session registry
- Fabricated progress percentages
