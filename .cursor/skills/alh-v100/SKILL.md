---
name: alh-v100
description: >-
  How Maestro works on ALH V100 / Aristoteles / Hybrid (Ala). Use when Luipy
  mentions V100, Aristoteles, ALH GPU box, Hybrid browser agent for ALH,
  Filter+Laya gateway, #7952, #8156, or peer/gateway scorecards. Hard rules:
  never edit V100; never post V100 ops detail to Discord/Redmine; write under
  amvara8 Yoel team repo. Catalog id alh.
---

# ALH V100 / Aristoteles

## Bind

Catalog project **`alh`** on host **amvara8** → path `/data/alh-team-repos/yoel`.  
Pack: `contexts/alh/CONTEXT.md` (read it when bound). Hub ticket **#7203**.

## Hard rules (always)

1. **Never edit V100** (config, files, podman, services) unless Luipy gives an explicit scoped order.
2. **No V100 operational detail on Discord** (logs, headers, model/VRAM tables, IPs/ports, SSH with host detail, OWUI internals). One-line status only.
3. **No discovery scrapbook on Redmine.** Short Take / Do not / Focus + links OK when asked.
4. **Write substance** to `amvara8:/data/alh-team-repos/yoel` (`notes/`, `discoveries/`). Teammates: `anand/`, `haseeb/`.
5. **Aristoteles repo / mirror = inspect-only** unless Luipy says edit **and** confirms in-thread. Refresh mirror with fetch + hard-reset to `origin/main` only when needed.

## Product thesis (do not reinvent)

```text
Hybrid / OWUI → OpenAI-compat /v1 gateway (WIP) → Filter → Laya
  → V100 tools | Hybrid SSO tools | vLLM | fenced OpenAI
```

- **Keep Hybrid** (SSO in user’s Chrome). Steal UX from peers; do not replace Hybrid.
- **Compose** a known `/v1` gateway (LiteLLM-class preferred after #8589 AIplane reject). Put **Filter+Laya** on it.
- Hybrid tools need a **tool round-trip** (gateway ↔ extension under SSO).
- Prefer live SSO over RAG-first corp ACL copies.
- Not a full Copilot/ChatGPT replacement claim.

SoT pages (team clones often fresher than `/data/alh/aristoteles` mirror):

- `decision-aristoteles-target-understanding-2026-12-17.md`
- `research-enterprise-ai-gateway-browser-agent-landscape-2026-12-17.md`
- `design-compat-gateway-filter-laya-2026-12-17.md`

Look under:

- `/data/alh-team-repos/haseeb/aristoteles/`
- `/data/alh-team-repos/anand/issue-investigation/issue#8156/`
- `/data/alh/aristoteles/` (Maestro mirror; may lag)

## Investigation / documentation pattern (#8156)

1. One peer or gateway per **child ticket** under **#8156** (parent box **#7952**).
2. Scorecard: keep / adapt / reject.
3. Deep write → Yoel (or Anand issue folder). Wiki page when publishing SoT. Redmine: full on child, short pointer on parent.
4. Close weak candidates fast; chain the next child.
5. SSO hard requirement: same signed-in Chrome profile (isolation ≠ logged-out).

Not the Cognos validator investigation skill (MIF reports).

## Useful reads before acting

```bash
ssh amvara8 'head -40 /data/alh-team-repos/yoel/RULES.md'
ssh amvara8 'ls /data/alh-team-repos/anand/issue-investigation/issue#8156/'
ssh amvara8 'ls /data/alh-team-repos/haseeb/aristoteles/*2026-12-17*.md | head'
```

## Do not

- Bind `gitlab` / `laya` / `amvara-ai` for ALH V100 work unless the ask is clearly those products.
- Dump OWUI DBs, chat bodies, or host inventories into Discord.
- Mutate Aristoteles or V100 “to be helpful.”
