---
name: blockbench
description: >-
  Blockbench 3D modeling, texturing, UV, animation, render, and Minecraft export
  on PC Home Ubuntu. Use when Luipy asks for Blockbench, .bbmodel, Minecraft
  block/item/entity models, model texturing, UV mapping, keyframe animation, or
  Infinity Factory 3D assets. Load on demand. Do not paste the full Blockbench
  docs into the global prompt.
---

# Blockbench (Maestro)

Reusable Blockbench capability. **All modeling work runs on PC Home Ubuntu**
(`ssh home` / `luipy-PC`). Maestro discovers the skill, picks the host, and
delegates. Cursor Agent on the home PC does the model work.

Do **not** invent a custom Blockbench API or a second MCP server.

## When to load

Load this skill when the ask is about any of:

- Blockbench, `.bbmodel`, Minecraft Java/Bedrock models
- modeling, texturing, UV, animation, particles, Blockbench render/export
- Infinity Factory 3D assets (blocks, items, machines)

Do **not** load it for unrelated Fabric coding, fleet ops, or inspect-only host work.

## Architecture

| Role | Where |
|------|--------|
| Discovery / orchestration | Maestro on **lu-zero** |
| Blockbench, MCP, skills, GPU render | **PC Home Ubuntu** via `ssh home` |
| Model create / edit / inspect | Home `cursor-agent` in `~/blockbench-workspace` |
| Infinity Factory assets | `~/Repos/Luipy56/project-infinity-factory` (do not edit unless Luipy asks) |

Tunnel check: `ss -tln | grep 2222`. If down, stop and report. No WoL.

## Pins (home)

Read `ssh home 'cat ~/outils/blockbench-mcp/PIN.txt'`.

| Piece | Pin |
|-------|-----|
| Plugin source | `~/outils/blockbench-mcp-plugin` tag `v1.11.0` commit `e6d0faeb2cee251b9ef2f9e99fe70c0a3cdeedbb` |
| Skills | `~/outils/blockbench-mcp-project` commit `dfeaaeea186e10478c092dd53bbb4d1f0f993f32` |
| Desktop plugin | `~/outils/blockbench-mcp/plugin/mcp.js` sha256 `f2f8821b762ed1b0bae62078f2b4dd231d613ecaf52897487e56d4735d93598f` |
| License | plugin GPL-3.0-only; skills Apache-2.0 |

## How Maestro delegates

1. Read this skill only. Do not dump upstream skill bodies into Discord.
2. Confirm `ssh home` works.
3. Prefer a **home Cursor Agent** so skills and MCP load on the modeling host:

```bash
ssh home 'cd ~/blockbench-workspace && ~/.local/bin/cursor-agent --print --trust --force --approve-mcps --workspace ~/blockbench-workspace --model auto "…task…"'
```

4. Tell that agent to load `blockbench-use` first, then the domain skill
   (`blockbench-modeling`, `blockbench-texturing`, `blockbench-animation`, …).
   Also load a local skill when the ask matches:
   - handheld item hold: `blockbench-handheld-calibration`
   - machine, tool, or robot clips: `blockbench-mechanical-animation`
   - multiblock machine: `blockbench-multiblock`
   - armor or player-attached equipment: `blockbench-wearable`
5. Keep files under `~/blockbench-workspace` unless Luipy names another path.
6. Copy preview PNGs back to the Maestro outbound dir when Discord needs them.

lu-zero MCP id **`bbmodel`** is an SSH stdio wrapper to the same home headless
server (`scripts/blockbench-mcp-stdio.sh`). Use it for tool calls from a Maestro
session when the wrapper is loaded. Modeling still happens on the home PC.

## Modes

- **Headless (default):** stdio MCP, no Blockbench GUI. Node 24 + GTX 1050 Ti for renders.
- **Desktop:** Blockbench 5.2.4 plugin MCP at `http://127.0.0.1:3000/bb-mcp` only.
  Never bind `0.0.0.0`. `risky_eval` stays off. Start it only when GUI reopen
  or desktop tools are required. `blockbench_launch` needs `DISPLAY`. If an
  instance is already running, open the `.bbmodel` path on that display.

Status:

```bash
ssh home '~/outils/blockbench-mcp/bin/status.sh'
```

## Infinity Factory

If the bound project is Infinity Factory and the ask is a 3D model, texture, or
animation: use this skill. Follow the live PC `AGENTS.md` and pixel/style docs.
Do **not** modify existing Infinity Factory assets unless Luipy asks.

## Safety

- No public MCP. Desktop server stays on localhost.
- Do not enable `risky_eval`.
- Do not write secrets to Discord.
- Do not reboot the home PC unless Luipy explicitly asks.

## Docs on the modeling host

- `ssh home 'cat ~/outils/blockbench-mcp/README.md'`
- Upstream skills live in `~/.cursor/skills/blockbench-*` on the home PC.
- Local production skills, version `1.0.0`: `blockbench-handheld-calibration`,
  `blockbench-mechanical-animation`, `blockbench-multiblock`, `blockbench-wearable`.
  Installed on the home PC in `~/.cursor/skills/` and on Maestro in
  `.cursor/skills/`. Rollback: `~/outils/blockbench-local/ROLLBACK.md`.
