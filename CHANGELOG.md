# Changelog

All notable Maestro releases. Version source: `maestro/__init__.py` (`__version__`).
Discord presence shows `Watching vX.Y.Z` after `/restart_maestro`.

The **0.5.x** line began at **v0.5.2** (git had no literal `0.5.0` tag; this document covers the full 0.5 series through **0.6.0**).

## [0.6.53] - 2026-12-31

- Persist `/ca` has no wall-clock cap by default (`persist_timeout_seconds` 0). Soft checkpoints every 25 min still auto-continue the same chat. Oneshot `/ca` stays **3600s**. Stop remains the manual kill. A positive persist cap is still optional.

## [0.6.52] - 2026-12-30

- Inbound Discord attachments now accept `.ogg` and `.wav` (including Discord voice notes). Files save under `data/attachments/` and the path is injected for the agent.

## [0.6.51] - 2026-12-30

- Persist `/ca` checkpoints auto-continue the same Cursor chat. Maestro no longer hard-stops after 3 soft walls. Persist wall-clock cap is **7200s** (2h) so long coding turns can finish. Oneshot `/ca` stays **3600s**.

## [0.6.50] - 2026-12-29

- Register local Blockbench skills `blockbench-handheld-calibration`, `blockbench-mechanical-animation`, `blockbench-multiblock`, and `blockbench-wearable`. `/list_skills` lists them under tools.

## [0.6.49] - 2026-12-29

- Blockbench skill + home-PC MCP wrapper. `/list_skills` lists `blockbench` under tools.

## [0.6.48] - 2026-12-23

- Laya `session_mode` trusts `ca` / `ca_persist` only at confidence **0.70**. A confident pick is followed; Python oneshot heuristics no longer veto persist. Below 0.70: heuristics (thread / Create thread cues; no bare `?` oneshot) then Cursor NL router.

## [0.6.33] - 2026-12-13

- Smart Session pipeline merges on-disk `session_summary` before ranking so backfill is visible without waiting for a bot restart.

## [0.6.32] - 2026-12-13

- SessionStore `save()` merges on-disk `session_summary` when memory lacks purpose, so external backfill is not wiped by touch_activity/upsert/restart races.

## [0.6.31] - 2026-12-13

- Smart Session Resolver complete for UAT: Gemma 4 structured decide, Cursor ephemeral fallback, full shadow pipeline logging, active resume/clarify (Discord buttons + ThreadQueue enqueue with external-route provenance). Backfill `--apply`/`--dry-run` (metadata+Gemma, no Cursor resume). Offline eval CLI. Default mode remains `off`. UAT guide: `docs/smart-session-uat.md`.

## [0.6.30] - 2026-12-13

- Smart Session Resolver Stage A/B: `session_summary` on persist sessions, Cursor sidecar strip/persist, Python candidate rank + shadow logging for NL `ca_persist` (`smart_session.mode` off|shadow|active). Active resume UX and Gemma decide still pending.

## [0.6.29] - 2026-12-12

- Persist `/perpetual` toggle: `sessions.json` → `perpetual` skips idle TTL auto-close. Manual `/thread_end` unchanged.

## [0.6.27] - 2026-12-11

- Persist thread scope for `howtohome`: display middle segment is `lu-zero` (Luipy home), not `AMVARA`. Catalog `thread_host_label` + built-in default aligned.

## [0.6.26] - 2026-12-09

- Idle TTL home-channel close label restored: after `/doc_and_thread_end` the parent post uses `Session closed (idle TTL · Nd)` instead of the generic doc+thread_end header.

## [0.6.25] - 2026-12-09

- Catalog `redmine_project_identifier` (CMDIP `howtocmdip` → `dip-re`): new billed tickets must not land in `amvara_internal`; session inject + skills forbid MaestroBot time entries on those tickets.

## [0.6.24] - 2026-12-07

- Discord delivery UX: Busy/status edit becomes a short **Done** line with elapsed + cursor stamp; the agent reply is always a **new** message (chunked as before). No operator @mention on that reply.

## [0.6.23] - 2026-12-06

- Catalog bind guards: alias hits ignore path segments (`home` no longer matches `/home/…`); host journal/disk alerts prefer `<host>-ops`; Laya fail-open soft-accepts an under-bar choice on the hinted host after force hits.

## [0.6.22] - 2026-12-05

- Persist queue UX: busy status **Run next** (blue) stops the in-flight resume but keeps the FIFO; each queued ack gets **Cancel** to drop that one item. **Stop** / `/stop_ca` still clear the whole queue.

## [0.6.20] - 2026-12-02

- Persist thread titles: middle segment is display scope via catalog `thread_host_label` (e.g. `AMVARA`, `SKILLs`); unbound / `none` uses literal `?????`. SSH/catalog `host` unchanged.

## [0.6.16] - 2026-11-28

- Schedules: reload registry each tick (CLI adds visible without restart); `discord_post` optional `guild_id` / `--guild-id` for non-primary home.

## [0.6.8] - 2026-11-24

- Schedules NL + agent path: `schedule_add`/`list`/`remove` in NL router; skill `schedules`; CLI `scripts/maestro_schedule.py`; `ca-lu-zero` guidance.

## [0.6.7] - 2026-11-24

- Durable schedules (#8524): in-bot ticker, `data/schedules/registry.json`, slash `/schedule`, actions `discord_post` / `redmine_note` / `script` / `thread_prompt` with runtime envelope + DONE/STOP tokens; thread orphans and `/thread_end` delete bound entries (no reopen).

## [0.6.6] - 2026-11-24

- Reply inject skips Discord URL/website preview cards (e.g. Redmine OG unfurls); never injects embed images. App embeds with fields (CMDIP) still inject.

## [0.6.5] - 2026-11-24

- Reply inject includes Discord embed title/description/fields (capped) so CMDIP APP-style alerts are not empty when `content` is blank.

## [0.6.4] - 2026-11-24

- Soft-delete joker DNS account/provider (deferred); `accounts --all` to inspect; hide from default list and catalog aliases.

## [0.6.3] - 2026-11-24

- DNS ownership split: `cdmon-1` = Luipy only, `cdmon-2` = AMVARA only (never mix); aliases `luipy` / `amvara`; CLI stderr owner banner; skill/context hardened.

## [0.6.2] - 2026-11-24

- Multi-account DNS prep: `config/dns/providers.json` + `config/dns/accounts.json` (cdmon-1 ready, cdmon-2 + joker-1 placeholders); CLI `--account` / `accounts`; skill + catalog aliases; `.env` placeholders `CDMON_API_KEY_2` / `JOKER_*`.

## [0.6.1] - 2026-11-20

- Idle TTL sweep uses `/doc_and_thread_end` (doc check + clean:Yes) instead of bare `/thread_end`.
- If Cursor is out of quota during that resume, the sweep **aborts** and leaves remaining idle threads open.

## [0.6.0] - 2026-11-20

Minor release: batch of the 0.5.x Discord Watching line into a numbered milestone.

### Discord runtime

- Dual-home Discord (`homes[]`), guild-wide NL for allowlisted operators; reply-alone does not wake (need explicit `@Maestro`).
- Persist threads: FIFO queue, `/stop_ca`, Stop button on busy status; follow-ups require leading `@Maestro`.
- Thread titles: `project|slug · host · cursor-stamp`; unbound / soft-maestro slug from first operator message.
- Idle TTL: daily restart-safe sweep on `last_activity_at` (default **7d**); CLI reuses `/thread_end` path.
- `/thread_end clean`: **No** / **Yes** / **Super** / **Ultra**.
- `/doc_and_thread_end` `[note]`: Redmine doc/status check resume, then close as clean:Yes.
- Inject cited Discord reply/forward into NL/agent prompts; inbound ZIP + JSONL; outbound attach pipeline.
- Fence-aware Discord chunking; heartbeat settle before final status edit; soft wall / reliable delivery.
- `/ca_usage` (Cursor spend, no LLM); per-thread `/ca_model` (Cursor + Ollama via agent-local); retire `/pi` / `/pi_pers`.
- ASK MODE via CLI; reset sticky Cursor chat mode after ask turns.
- `/list_skills` slash + NL inventory.
- `/debate` slash-only: Maestro English brief → ephemeral peer (`gpt-5.6-sol`); NL debate cues disabled.

### Laya (amvara8)

- Decide gates: harm, session_mode, catalog_project, reply_quality (sidecars / fine-tunes).
- Catalog bind: prefer named projects; `#NNNN` → redmine unless another project named; CMDIP/Cognos → howtocmdip.
- Atomic Redmine status flips and clear ticket/status NL → oneshot `/ca` (not always persist).
- Harm false-positive tuning; reply_quality for clarity (not language).

### Ops desks and skills

- **Fleet CVE** (`fleet-cve`): five phases (Discord report → confirm tickets → apply → restart+healthy → YAML ship); auto on CVE/Heise fleet asks; never host reboot/shutdown.
- **no-host-reboot** absolute rule + skill.
- **Sentinel** FEAT desk; **Weekly** Yoel time; **Octopus** (ex helio-outreach) + MMS tandem.
- **MMS** (km0-mail-read): Mailcow, send, IMAP Sent copy.
- **howtocmdip**, **cdmon-dns**, **code-task**, Impeccable / UI/UX Pro Max (gated, no npm).
- Hyperframes / Brag skill packs; Archify runtime/fleet maps refreshed.
- Live DocumentRoot deploy gate (`maestro-live-docroot-deploy`).

### Safety and ship policy

- No secrets on Discord; protect end-user data; no host reboot/shutdown.
- Version bump + commit + push after shipping changes; agents never `/restart_maestro`.
- Dependabot: aiohttp / Pillow bumps on the 0.5 line.

### Not in 0.6.0 (still open / planned)

- Discord allowlist by **role/group** (today: `allowed_user_ids` only) — checklist on [#8066](https://redmine.amvara.de/issues/8066).
- Fleet CVE / Maestro **schedules** registry (design only; not shipped as runtime).

## [0.5.x] - 2026-11 (summary)

Patch train from **v0.5.2** … **v0.5.40** on `main` (see git history). Themes above; presence tracked each patch via `__version__`.

## [0.4.x] and earlier

Pre-0.5 line (through **v0.4.24** soft wall / table rewrite). See `git log` before `f606ed2`.
