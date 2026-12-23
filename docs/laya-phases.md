# Maestro × Laya — phase status (rollup)

Parent epic: [Redmine #8299](https://redmine.amvara.de/issues/8299) · Maestro hub [#8066](https://redmine.amvara.de/issues/8066).  
Host pack (gitignored): `contexts/laya/CONTEXT.md`.  
Shipped runtime: `maestro/laya.py`, `MAESTRO_LAYA_*` in `.env.example`. Tests: `scripts/test_laya_gates.py`.

Last rollup: **2026-10-19** · Maestro **v0.5.14** (Phase 4 plan redesign).

## Status board

| Phase | Ticket | Status | Notes |
|-------|--------|--------|-------|
| 1 Decide contract | [#8300](https://redmine.amvara.de/issues/8300) | **Done** | `POST /api/decide` on amvara8 `ollaya` `:11435`; recipes in CONTEXT |
| 2 Client + gates | [#8301](https://redmine.amvara.de/issues/8301) | **Done** | Gates wired; see below |
| 3 Thread-first Web UI | [#8302](https://redmine.amvara.de/issues/8302) | **SLEEP** | Not started |
| 4 Plan debate | [#8303](https://redmine.amvara.de/issues/8303) | **Implementing** (v0.5.15) | Ephemeral second Cursor (`gpt-5.6-sol`); `/debate`; **no** OpenAI API key |
| 5 Docs / acceptance | [#8304](https://redmine.amvara.de/issues/8304) | **Done** (this rollup) | Tracked doc = this file |
| HTTP API ca-only | [#8305](https://redmine.amvara.de/issues/8305) | **SLEEP** | Not started |

## Phase 4 redesign (2026-10-19)

Former plan used a direct OpenAI ChatGPT API key. **New plan:**

* Maestro spawns a **second ephemeral** `cursor-agent` session (new chat; not the persist resume id).
* Default peer model: `gpt-5.6-sol` (`MAESTRO_DEBATE_CURSOR_MODEL`).
* Strict role: senior plan refiner + **web research** (docs, best practices). No fleet SSH / Discord / secrets.
* Same loop: scrubbed bundle → `{verdict: needs_work|ok, critique, maestro_prompt}` → debate-only reviser chat → TTL **3**.
* The reviser chat is created for that debate and dropped when the debate ends. It is never the persist `--resume` id, so a later debate in the same thread does not inherit the previous topic.
* **Triggers (persist thread only):** Discord slash **`/debate`** (optional focus text). **No NL trigger** (Maestro runtime; Laya does not start debate).
* **Final reply:** Maestro posts decisions + **changes to the current idea/plan** (not a raw peer transcript).
* **Peer injection (locked):** Maestro first drafts an **English topic brief** on the persist chat (`prompts/debate-brief.md` + Discord excerpts); preflight requires an actionable `## Current plan`. Peer workspace = **tmp dir only**; inject brief + plan (+ optional `/debate` focus); **unrestricted web**; scrubbed bundle; JSON verdict out. No project tree, no secrets, no full Discord dump.
* **Busy:** queue `/debate` (do not reject). **Mid-loop UI:** status only (`peer 1/3` …); final reply = decisions + plan deltas.

## Phase 2 gates (live)

| Gate | When | Default behaviour |
|------|------|-------------------|
| `session_mode` | NL entry only | `ca` vs `ca_persist`; trust Laya only at **0.70** (`MAESTRO_LAYA_SESSION_MODE_MIN_CONFIDENCE`); confident pick is followed (heuristics do not veto); below 0.70 → heuristic then Cursor NL router |
| `catalog_project` | Session /ca start | Catalog id or `none`; fine-tune sidecar `:11437` (v6 ckpt + ticket/#NNNN→`redmine` unless another project is named); fail-open to text resolve |
| `reply_quality` | Pre-send | `send` / `rewrite` (max 3); fine-tune sidecar `:11438` (v0.5.21); fail-open send |
| `harm_intent` | **Temporarily disabled** | See next section |

Transport: `ssh amvara8` + curl to `http://127.0.0.1:11435/api/decide` (optional `MAESTRO_LAYA_URL`). Fail-open everywhere.

## harm_intent — temporarily OFF

**Product decision (2026-10-16):** hard-block on `harm_intent` is **off by default** (`MAESTRO_LAYA_HARM_BLOCK=0`).

**Why:** `laya:multilingual` returned **incoherent / false-positive** harm scores on normal operator Spanish and filter/UX tests (examples: “revisa el flujo…” → harmful ~0.95; “párrafo raro / triggerear Laya” → harmful ~0.99). Trust boundary for Discord remains **allowlisted operators**.

**Harm model (v0.5.18):** fine-tune `laya:harm-intent-multilingual` served by a PyTorch sidecar on amvara8 `:11436` (`scripts/laya_harm_serve_decide.py`). Other gates stay on ollaya `laya:multilingual` `:11435`. Hard-block still defaults off.

**Re-enable later:** set `MAESTRO_LAYA_HARM_BLOCK=1` after the model scores are stable. Block bar (if on): `MAESTRO_LAYA_HARM_MIN_CONFIDENCE` (default `0.85`). Criteria and benign-prose override remain in code for that path.

## Archify / site

- Archify: `docs/archify/maestro-runtime-laya-chatgpt.architecture.*` (filename legacy; node = **debate peer** 2nd cursor-agent, not ChatGPT API)
- Also: `maestro-runtime.architecture.*`, `maestro-fleet.architecture.*` (fleet includes CMDIP via amvara8 / howtocmdip)
- Public page: `https://ldeluipy.es/maestro/`

## Wake next

1. Improve harm model / criteria until scores are coherent → turn `MAESTRO_LAYA_HARM_BLOCK` on.  
2. Phase 4 (#8303): runtime shipped in **v0.5.15** — `/restart_maestro` then try `/debate` in a persist thread.  

3. Phase 3 (#8302) / HTTP API (#8305) when Luipy wakes them.
