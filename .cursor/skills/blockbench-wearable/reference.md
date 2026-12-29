# Wearable equipment reference

On-demand evidence. Do not paste this file into a global prompt.

## Steve anchors

- player root `[8, 0, 8]`
- head `[8, 24, 8]`, cube `[4,24,4]` to `[12,32,12]`
- body `[8, 24, 8]`, cube `[4,12,6]` to `[12,24,10]`
- arm_r `[4, 22, 8]`, cube `[0,12,6]` to `[4,24,10]`
- arm_l `[12, 22, 8]`, cube `[12,12,6]` to `[16,24,10]`
- leg_r `[6, 12, 8]`, cube `[4,0,6]` to `[8,12,10]`
- leg_l `[10, 12, 8]`, cube `[8,0,6]` to `[12,12,10]`

## Alex slim

- arm_r cube `[1,12,6]` to `[4,24,10]`, pivot `[4, 21.5, 8]`
- arm_l cube `[12,12,6]` to `[15,24,10]`, pivot `[12, 21.5, 8]`

## Phase 2F experimental exo

Path: `~/blockbench-workspace/benchmark-phase2/phase2f-wearable-equipment/`

Hierarchy:

```
player
  head
  body
    neck_collar
    back_frame
      power_module
    hip_rig
  arm_r / arm_l
    shoulder pads
  leg_r / leg_l
    thigh, knee, shin, boot
```

Pose evidence from that benchmark is simulated Blockbench playback. Isolated
Minecraft runtime wear was not captured.

Known limits:

- sneak can show a residual hip gap because vanilla legs are not children of body
- extra knee bones need a custom renderer
- vanilla armor overlay covers the exo from the front and lets a back pack punch through
- Java export of the equipment-only mesh can fit `-16..32` and still have no skeletal playback

## Infinity Factory note

The live industrial wearable is the Industrial Mobility Rig, not a Blockbench
player model.

- Chest-slot item. Inventory model is a vanilla generated 2D icon.
- Third-person limbs use `LimbLayer`. First and third person world draw uses `RigVisuals`.
- `Grips.body(entity)` is the bounding-box center.
- Limbs attach from body position in world space, not from Blockbench bones.

A later wearable renderer would need PlayerModel part inheritance, Steve/Alex
slim offsets, first-person hiding, and a chest-slot armor rule. Do not replace
the Mobility Rig from an art benchmark.
