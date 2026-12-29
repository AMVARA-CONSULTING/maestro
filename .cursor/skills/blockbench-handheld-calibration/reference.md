# Handheld calibration reference

On-demand evidence. Do not paste this file into a global prompt.

## Utility

Preserved solver:

`~/outils/blockbench-local/calibration/calib_build.py`

Original benchmark workspace, kept intact:

`~/blockbench-workspace/benchmark-phase2/calibration/`

## Diagnostic colors

If the model is a calibration probe:

- brown: grip
- red: functional end or forward face
- cyan: upper surface
- gray: body

## Validated Minecraft 1.21.1 idle holds

These numbers belong to the diagnostic models. A new item needs a new solve.

- staff third person `[-108, 0, -180] / [0, -1.4438, 2.7119] / 0.72`
- staff first person `[-70.71, 0, 0] / [0, 0.4542, -1.2978] / 0.55`
- hammer third person `[-108, 0, -180] / [0, -1.3974, 2.8546] / 0.78`
- hammer first person `[-180, 0, -180] / [0, 1.45, 0] / 0.58`
- pistol third person `[-108, 0, -180] / [0, 0.1301, 3.6726] / 0.80`
- pistol first person `[-180, 0, -180] / [0, 2.32, -0.87] / 0.58`

Runtime contact sheets from that validation:

- first person pitch 35, both hands
- third person front pitch 0, both hands
- third person rear: left readable, right arm can occlude

## Common mistakes

- First person can look correct while third person points the tool down if the Euler order is wrong.
- Placing a diagnostic color where the fist or another cube hides it.
- Capturing first person at pitch 0 in a short window.
- Sending Escape during capture. That opens the pause menu.
