# Blockbench local skills 1.0.0

Production capability after the 2026-12-29 benchmark close-out.

## Inventory

| Skill | Maestro | Home Cursor |
|-------|---------|-------------|
| `blockbench-handheld-calibration` | `.cursor/skills/blockbench-handheld-calibration/` | `~/.cursor/skills/blockbench-handheld-calibration/` |
| `blockbench-mechanical-animation` | `.cursor/skills/blockbench-mechanical-animation/` | `~/.cursor/skills/blockbench-mechanical-animation/` |
| `blockbench-multiblock` | `.cursor/skills/blockbench-multiblock/` | `~/.cursor/skills/blockbench-multiblock/` |
| `blockbench-wearable` | `.cursor/skills/blockbench-wearable/` | `~/.cursor/skills/blockbench-wearable/` |

Upstream pins stay unchanged. See `~/outils/blockbench-mcp/PIN.txt`.

## Supported asset families

- Static Minecraft-style models and native 16x16 textures
- Handheld items with calibrated display transforms
- Mechanical and articulated clips in a bone-capable format
- Industrial multiblock machines with a coordinate manifest
- Wearable equipment parented to Steve or Alex body parts

## Runtime limits

Blockbench validate, pose samples, and GIF previews prove authoring.
They do not prove Minecraft runtime playback or wearable wear.

Vanilla Java does not play Blockbench skeletal clips.
Do not add GeckoLib, AzureLib, or playeranimator unless asked.

## Rollback

Home: `~/outils/blockbench-local/ROLLBACK.md`
Maestro: revert the git commit that registered these skills, then `/restart_maestro`.
