---
name: blockbench-wearable
description: >-
  Rigs Blockbench wearable equipment to player body-part pivots for Steve and
  Alex. Use when modeling armor, helmets, backpacks, exoskeletons, or other
  player-attached equipment that must follow character animation.
---

# Wearable player equipment

Use after `blockbench-use` and `blockbench-modeling`.

## Dummy and pivots

Keep native 16x16 textures.

Build a player dummy with anatomical pivots, not cube centers.

Steve:

- head and body pivot y 24
- arm pivots y 22
- leg pivots y 12
- player center x=8, z=8
- front is low Z; player right is low X

Alex slim arms are 3 wide with pivots y 21.5.

## Attachment

Parent each wearable group to the associated body part: head, body, arm_r,
arm_l, leg_r, leg_l.

Do not leave worn equipment as a sibling of the player root.

Head is a sibling of body. Parts that must follow torso lean belong on body,
not head.

Vanilla legs are siblings of body. A body-only sneak or swim can open a hip
gap unless the legs inherit the same root pitch.

Extra knee or elbow bones are equipment joints. Vanilla player animation does
not drive them.

Wearable attachment transforms are not held-item display transforms. A held
item still uses Minecraft item display slots.

## Pose checks

Check standing, walk, sneak, sit, swim, hold, and use on the dummy. Label those
previews as simulated.

Do not claim Minecraft runtime wear from Blockbench renders alone.

Vanilla armor overlays clip back-mounted equipment. Do not assume a chestplate
can cover a back pack.

Vanilla Java cannot play Blockbench skeletal clips. Do not add an animation
library unless asked.

## Safety

- Do not terminate a live Minecraft client to capture a wearable proof.
- Do not modify Infinity Factory unless asked.
- Do not edit pinned upstream Blockbench skills.

## References

- Steve and Alex anchors, 2F hierarchy, and runtime notes: [reference.md](reference.md)
