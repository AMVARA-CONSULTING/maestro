# Smart Session Resolver — UAT (manual Shadow)

Live NL UAT may use **`mode: active`** (resume/clarify execute). Rollback anytime to `shadow`/`off` + `/restart_maestro`. This guide is for acceptance after **v0.6.34+**.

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
  "gemma_timeout_s": 20,
  "cursor_fallback_enabled": true,
  "cursor_fallback_timeout_s": 90
}
```

Or env only: `MAESTRO_SMART_SESSION_MODE=shadow`.

### 2. Restart

Runtime code changed → run **`/restart_maestro`** once after deploy so the bot loads v0.6.34+.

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

In Shadow Mode the **proposed** decision is logged and Discord gets a short **Shadow · would …** ack; Discord **still creates a new persist thread**.

Do not assume "sounds like a new chat" means create. Operators may not know a matching session exists. Explicitly different work → create; ambiguous → clarify.

1. Match existing purpose/keywords (even with fresh wording) → expect log `resume` + that thread; Shadow still creates.
2. Completely new durable task → expect `create`.
3. Vague continue with 2+ plausible sessions → expect `clarify`.
4. Same project, different task → `create` or `clarify` (not the wrong purpose).
5. Continue older session after a newer unrelated one → `resume` older or clarify (not always newest).

**Critical:** any **false resume** in the log is an acceptance failure even though Shadow did not execute it.

Offline live prompts:

```bash
.venv/bin/python scripts/smart_session_eval.py --self-check --with-gemma --live
```

## C. Acceptance criteria

- False resume rate on your labeled set: **0** for clear negatives.
- Shadow never executes resume/clarify (every NL persist still creates); status shows Shadow ack.
- Offline `--self-check` (Python) passes.
- With Gemma available, `--with-gemma` should return valid JSON decisions once warm (~1–2s); cold load may be slower then retry.
- Fallback: if Gemma down, payload `source` may be `safe_fallback` / `cursor`; still no wrong resume execution in shadow.
- Accidental Shadow test threads stay in history with `smart_session_exclude: true` (not ranked).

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
