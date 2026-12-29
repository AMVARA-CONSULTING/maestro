---
name: blockbench-handheld-calibration
description: >-
  Calibrates Minecraft Java item display transforms so a custom 3D Blockbench
  item sits in the player hand. Use when a handheld model needs grip, forward
  axis, first-person or third-person hold, or left and right hand slots.
---

# Handheld item calibration

Use after `blockbench` and `blockbench-use`. Modeling stays on PC Home Ubuntu.

Do not copy vanilla `handheld.json` Euler angles as the solution. Vanilla items
are control references.

## When

Use this procedure when a custom Java item model must sit in a Minecraft player
hand with a defined grip, forward axis, and upper surface.

## Coordinate conventions

Model space is Blockbench Java item space. One unit is one Minecraft pixel.
Origin is `[0, 0, 0]`. Cube coordinates are later divided by 16.

Every item needs:

- origin: model origin, usually Blockbench center after the renderer `-0.5` shift
- grip anchor: the point that must sit on the hand
- grip axis: the handle axis
- forward: functional direction
- up: upper surface

## Minecraft hand pipeline

Facts the solver must keep:

- JSON translation is multiplied by `0.0625`
- translation is clamped to +/-5 after that multiply
- scale is clamped to +/-4
- left hand negates rotation Y, rotation Z, and translation X
- rotation is `Quaternionf.rotationXYZ`, matrix `Rx * Ry * Rz`
- `ItemRenderer` translates by `-0.5` after the display transform
- PoseStack post-multiplies, so vertex order is scale, then rotation, then translation
- first-person idle hand is `translate(i * 0.56, -0.52, -0.72)`
- third-person hand uses `translateToHand`, X -90, Y 180, then `((left ? -1 : 1) / 16, 0.125, -0.625)`
- first-person grip anchor is `[0, 0, 0]`
- third-person fist in item frame is `[0, -0.125, 0.0625]`

Camera forward in first person is -Z.

## Classification

Classify the hold before solving.

1. Longitudinal grip: handle axis is the functional axis. Forward is the shaft.
2. Perpendicular centered grip: functional axis crosses the handle at the grip.
3. Perpendicular offset grip: functional axis is offset from the grip.

Choose desired first-person and third-person forward and up from that class.
Do not use one vanilla template for all three classes.

## Procedure

1. Record grip, forward, and up in model space.
2. Choose scale so the hold stays readable.
3. Build the desired hand-relative forward and up.
4. Compute rotation `R` that maps model axes onto those desired axes.
5. Extract Euler angles for `R = Rx * Ry * Rz`.
6. Solve translation:

```
centered = grip / 16 - 0.5
T = hand_anchor - R * (scale * centered)
JSON translation = T * 16
```

7. Write right-hand slots.
8. Write left-hand slots as `[rx, -ry, -rz]` with the same translation and scale.
9. Simulate grip, forward, and up after the full hand pipeline.
10. Check Blockbench Display.
11. Check isolated Minecraft runtime. Display alone is not acceptance.

The validated solver lives at `~/outils/blockbench-local/calibration/calib_build.py`
on the home PC. A new item needs a new solve. Do not reuse another model's
numbers.

## Handedness

- Missing left slot copies the right slot. Write both slots.
- Stored left Euler values are the pre-image of Minecraft left-hand negation.
- Runtime and Blockbench both apply the left-hand negation when the left slot is used.
- Confirm the left hold is an X mirror.

## Runtime checklist

- Isolated client matching the target Minecraft version.
- Pack override for the test item. Do not edit a live player world for first proof.
- First person right and left. Wait for chat to fade. Use a downward pitch if the hold sits under the window.
- Third person front and rear, both hands, pitch 0 on open ground.
- Check grip in the fist, functional direction, upper surface, mirror, clipping, and camera consistency.
- Vanilla item in the same camera as a control.
- Do not accept Blockbench Display alone.
- Direct F5 rear can hide the right-hand item behind the right arm.

## Do not

- Use `Rz * Ry * Rx` while Minecraft uses `Rx * Ry * Rz`.
- Copy vanilla handheld angles.
- Solve rotation and then guess translation.
- Forget the `-0.5` center shift.
- Treat JSON translation as already in block units.
- Write the same left and right Euler values.
- Claim runtime hold from Blockbench Display alone.
- Edit pinned upstream Blockbench skills.

## References

- Validated examples and diagnostic colors: [reference.md](reference.md)
