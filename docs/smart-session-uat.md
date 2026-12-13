# Smart Session Resolver — UAT (manual Shadow)

Production default remains **`mode: off`** until you flip Shadow yourself. This guide is for your acceptance tests after **v0.6.31+**.

## A. Setup

### 1. Config for Shadow Mode

In `config.json`:

```json
"smart_session": {
  "metadata_enabled": true,
  "request_summary_on_first_turn": true,
  "mode": "shadow",
  "max_candidates": 5,
  "expand_candidates": 10,
  "gemma_model": "gemma4:latest",
  "gemma_timeout_s": 25,
  "cursor_fallback_enabled": true,
  "cursor_fallback_timeout_s": 90
}
```

Or env only: `MAESTRO_SMART_SESSION_MODE=shadow`.

### 2. Restart

Runtime code changed → run **`/restart_maestro`** once after deploy so the bot loads v0.6.31+.

### 3. Inspect logs

```bash
journalctl -u maestro.service -f | grep smart_session
```

Look for: `smart_session shadow nl-persist … payload={…}`.

### 4. Session summaries

```bash
.venv/bin/python -c "
from pathlib import Path
from maestro.sessions import SessionStore
from maestro.settings import load_settings
s=load_settings(Path('.').resolve())
store=SessionStore(s.state_dir/'sessions.json')
for r in store.iter_active():
    sm=r.session_summary
    print(r.thread_id, r.project_id, (sm.purpose if sm else '')[:80])
"
```

### 5. Offline eval (no Discord)

```bash
.venv/bin/python scripts/smart_session_eval.py --self-check
.venv/bin/python scripts/smart_session_eval.py --fixtures scripts/fixtures/smart_session_cases.jsonl
.venv/bin/python scripts/smart_session_eval.py --self-check --with-gemma
```

### 6. Gemma availability

```bash
.venv/bin/python -c "
from pathlib import Path
import asyncio, aiohttp
from maestro.settings import load_settings
from maestro.ollama_tunnel import ensure_ollama_reachable
s=load_settings(Path('.').resolve())
async def main():
  ok, ran = await ensure_ollama_reachable(base_url=s.ollama_base_url, tunnel_script=s.ollama_tunnel_script)
  print('reachable', ok, 'tunnel_ran', ran)
  async with aiohttp.ClientSession() as sess:
    async with sess.get(s.ollama_base_url.rstrip('/')+'/api/tags') as r:
      names=[m.get('name') for m in (await r.json()).get('models') or []]
      print('has_gemma4', any(n.startswith('gemma4') for n in names))
asyncio.run(main())
"
```

### 7. Backfill report (do not bulk-apply yet)

```bash
.venv/bin/python scripts/smart_session_backfill.py
.venv/bin/python scripts/smart_session_backfill.py --apply --limit 3 --dry-run
```

## B. Five Shadow scenarios

In Shadow Mode the **proposed** decision is logged; Discord **still creates a new persist thread**.

| # | Send to @Maestro | Resolver should | Shadow actually does | Confirm in log | Failure |
|---|------------------|-----------------|----------------------|----------------|---------|
| 1 | Continue work that matches an existing session purpose/keywords | `resume` + that `session_ref` | Creates **new** thread | `decision":"resume"` + matching `thread_id` | Wrong thread / create when clear resume |
| 2 | Completely new durable task (new topic) | `create` | Creates new thread | `decision":"create"` | False resume |
| 3 | Vague continue with 2+ plausible sessions | `clarify` | Creates new thread | `decision":"clarify"` + `candidate_refs` | Blind resume |
| 4 | Same project, different task | `create` or `clarify` (not the other task's resume) | Creates new thread | Not a resume of the wrong purpose | Cross-task resume |
| 5 | Continue older session after a newer unrelated one | `resume` older (or clarify) | Creates new thread | `session_ref` / `thread_id` of older | Always picks newest |

**Critical:** any **false resume** in the log is an acceptance failure even though Shadow did not execute it.

## C. Acceptance criteria

- False resume rate on your labeled set: **0** for clear negatives.
- Shadow never executes resume/clarify (every NL persist still creates).
- Offline `--self-check` (Python) passes.
- With Gemma available, `--with-gemma` should not crash; note accuracy/latency from printed `t=` and `src=`.
- Fallback: if Gemma down, payload `source` may be `safe_fallback` / `cursor`; still no wrong resume execution in shadow.

Do not invent latency SLOs — record what you measure on this host.

## D. Activate (only after you approve)

1. Keep a backup of `config.json`.
2. Set `"mode": "active"` (or `MAESTRO_SMART_SESSION_MODE=active`).
3. `/restart_maestro`.
4. Retest scenarios 1–5; now resume/clarify **execute**.
5. Rollback: set `"mode": "shadow"` or `"off"` + `/restart_maestro`.

## E. What stays unchanged

- `/ca`, explicit `/ca_persist`, in-thread @Maestro continuation: resolver bypassed.
- VEMA/VEGA: not changed in this phase.
