# Blockbench capability

Maestro skill: `.cursor/skills/blockbench/SKILL.md`.
Host pack: `contexts/blockbench/CONTEXT.md` (host-local).
Local production skills `1.0.0`: `blockbench-handheld-calibration`,
`blockbench-mechanical-animation`, `blockbench-multiblock`, `blockbench-wearable`.
Rollback: home `~/outils/blockbench-local/ROLLBACK.md`.

Modeling runs on PC Home Ubuntu (`ssh home`). See
`~/outils/blockbench-mcp/README.md` on that host for install paths,
pins, and troubleshooting.

Known desktop-plugin note: the GitHub **release** asset `mcp.js` for
`v1.11.0` fails to load in Blockbench 5.2.4 (Zod `.def` vs `._def`).
The pinned Pages build of the same version loads and is what this
install uses. Headless MCP uses the pinned git tag checkout.

Other limits from the 2026-12-29 validation:

- Headless renders need Node 24. Keep nvm default on Node 22.
- Desktop MCP `tools/list` is short until a project is open. After
  `create_project` or opening a `.bbmodel`, modeling tools appear.
- `blockbench_launch` needs a display. On the home PC, prefer the
  already running Blockbench instance and open the `.bbmodel` path
  on that display. A second launch without `DISPLAY` exits `SIGTRAP`.
- Java Block/Item export does not include bbmodel keyframe animation.
- `bbmodel_contact_sheet` returns per-view PNGs. Assemble a sheet if
  Discord needs one image.
- Desktop MCP stays on `127.0.0.1:3000`. Start Blockbench only when
  desktop reopen or GUI tools are required.
