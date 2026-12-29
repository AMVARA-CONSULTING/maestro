# Mechanical animation reference

On-demand evidence. Do not paste this file into a global prompt.

## Approved tool animation

Path: `~/blockbench-workspace/benchmark-phase2/references/phase2c-tool-animation/`

Hierarchy that passed after correction:

```
root
  body
    housing parts
    rotor
    spindle
    handle
      trigger
```

Spindle pivot `[0, 8, 0]` sits on the shaft axis.

Spindle Z, linear keys:

- `working` loop runs at 720 deg/s for the whole 0.5 s clip
- `startup` last segment also runs at 720 deg/s
- `shutdown` first segment also runs at 720 deg/s

Body linear velocity:

- `startup` ends at body y = 0.1, last vy = 0.08 units/s
- `working` starts at body y = 0.1, first velocity = (0.48, 0.48, 0)
- pose matches; linear velocity does not
- `working` loop seam pose closes; body velocity at the seam does not

Overload return:

- `overload` ends on the `working` start pose
- last overload spin is about 467 deg/s, not 720 deg/s
- pose matches; angular velocity does not

Treat those clips as pose-synced references. Do not claim they are fully
velocity-continuous.

Phase joins:

- `startup` t=1 pose equals `working` t=0 pose
- `working` t=0.5 pose equals `working` t=0 pose, modulo 360
- `working` t=0 and t=0.5 equal `shutdown` t=0 pose
- `shutdown` t=1 pose equals idle rest, modulo 360
- `overload` t=0 and t=1 equal `working` t=0 pose

A later runtime that starts `shutdown` in the middle of `working` will not keep
pose continuity. Either wait for a `working` loop boundary, or author a blend.

## Articulated arm

Path: `~/blockbench-workspace/benchmark-phase2/phase2e-robotic-arm/`

The approved arm uses idle, reach, grip, lift, transfer, release, and
return_to_idle. Clip joins are pose-continuous. Holds of 0.15 s make boundary
velocity 0. Java export is a static mesh only.

## Infinity Factory note

Infinity Factory currently has no GeckoLib, AzureLib, or playeranimator path.
Held Heavy rendering draws a baked vanilla model. It does not play these clips.
`SteamRotorRenderer` can spin parts from game time. That is a separate runtime
path.
