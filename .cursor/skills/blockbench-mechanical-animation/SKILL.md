---
name: blockbench-mechanical-animation
description: >-
  Authors rigid mechanical and articulated Blockbench animation with mechanical
  pivots, parent-child hierarchy, pose versus velocity continuity, and Minecraft
  playback limits. Use when animating machines, tools, robots, joints, grippers,
  or clip transitions.
---

# Mechanical and articulated animation

Use after `blockbench-use` and `blockbench-animation`. Do not edit the pinned
upstream animation skill.

## Format

Confirm the target format can play bones. `java_block` cannot. Use Bedrock or
another bone-capable format when the asset needs shaft spin, trigger pull,
housing vibration, or jointed motion.

Keep player-arm motion, camera motion, recoil, and gameplay transforms out of
the asset clips.

## Pivots and hierarchy

Place a rotating group pivot on the real shaft or joint axis. Give a hinge its
own pivot. A trigger hinge is not the handle origin.

Parent every part that must travel with a moving housing or joint under that
bone. Sibling bones keep world rest and separate from the parent.

For an articulated chain, use one parent-child hierarchy. Give each joint its
own pivot and a rotation limit. Keep gripper jaws as child bones so they can
open and close without moving the wrist.

Every animated bone needs an explicit t=0 key on every clip. If a bone has only
a later key, Blockbench holds that later value backward.

## Pose continuity versus velocity continuity

These are different checks. Passing one does not pass the other.

Pose continuity:

- sampled position and rotation at the join are equal, or equal modulo 360
- world pivots and bounds match
- a 360 degree key equals 0

Angular velocity continuity:

- degrees per second on the driven axis match across the join
- a pose match with a sudden speed change is a hitch

Linear velocity continuity:

- units per second of the housing or root match across the join
- a pose match with a sudden translation speed change is a hitch

Measure velocity from neighbouring keys or dense pose samples on both sides of
the join. Equal endpoints do not prove equal velocity.

## Phase, loops, and transitions

Document clip phase before export. Record the join times at which a runtime may
switch clips.

For a full spin loop, end at 360 degrees on the same axis and treat 360 as 0.
Start and end translation offsets must match. Then sample velocity on both
sides of the loop seam. A closed pose loop can still hitch.

Author startup so its last pose matches the first working pose. Author shutdown
so its first pose matches working, and its last pose matches idle rest modulo
360. Inspect join frames and join velocity, not only each clip in isolation.

Hold the start and end pose of each clip if the runtime will switch clips at
those joins. The holds make boundary velocity 0. A pose match without equal
velocity is still a hitch.

Keep driven parts on the same phase unless the machine has a real gear ratio.

## Cargo and pick-and-place

If a cargo cube must sit on a pad before pickup and after drop, keep cargo as a
sibling root group. Key its world position and yaw so it follows the gripper
only while carried. Do not parent the cargo to the gripper for that
demonstration.

Yaw around pivot `[cx, y, cz]` by angle `a`:

- `x_new = cx + dx * cos(a) + dz * sin(a)`
- `z_new = cz - dx * sin(a) + dz * cos(a)`

Cargo yaw must match arm yaw while the crate is carried.

On a model centred at x=8, run the mirror check with `mirror_x` 8. The default
plane x=0 will falsely fail left and right jaws.

Confirm held and dropped cargo with a side view. An isometric render can hide
the crate behind the gripper.

A sampled keyframe solution is enough. Do not write a custom IK framework
unless a later operator request requires runtime IK.

## Idle readability

A hidden rotor tick is not visible idle motion. Either open the housing or add
a small housing rock that changes the silhouette. Check pixel difference, not
only keyframe values. Auto-framed renders can cancel pure translation.

Render posed frames with MCP `clip` and `time`. The parameter is `clip`, not
`animation`.

## Blockbench validation versus Minecraft playback

Blockbench animation validate, pose samples, GIF previews, and Bedrock JSON
export prove authoring. They do not prove Minecraft runtime playback.

Vanilla Minecraft Java item models do not play Blockbench skeletal clips. A
static Java item export is a comparison mesh only.

A Block Entity Renderer can spin parts from game time. That is runtime
playback. A Blockbench preview is not that playback.

Do not mark a mechanical clip runtime-ready from Blockbench validate alone.
Runtime proof needs the actual target player: custom renderer, approved
animation library, or an isolated Minecraft client.

Do not add a runtime dependency unless the operator asks.

## Do not

- Edit pinned upstream skills.
- Treat pose continuity as velocity continuity.
- Treat Blockbench playback as Minecraft playback.
- Flatten a validated parent-child hierarchy because one isolated clip looks correct.

## References

- Clip evidence, drill hierarchy, and articulated arm notes: [reference.md](reference.md)
