# Multiblock reference

On-demand evidence. Do not paste this file into a global prompt.

## Approved generator

Path: `~/blockbench-workspace/benchmark-phase2/references/phase2d-multiblock/`

Master format: Bedrock, box UV false, resolution 16x16.
Coordinates: X 0..48, Y 0..32, Z 0..32. 16 units per block.
Origin `[0,0,0]` is the controller cell minimum corner. Front face is low Z.
Controller occupies x 0-16, y 0-16, z 0-16.
Occupied cells: x 0..2, y 0..1, z 0..1.
Envelope: 48 x 32 x 32.

The live Infinity Factory diesel generator is `BOX_2x2x3`, not 3x2x2. Document
that mismatch. Do not silently rebuild the live mod.

## Format evidence

Unified Java export failed: 37 of 75 cubes outside `-16..32`.

Twelve north Java cell slices exist. Their UVs were clamped to 0-16 as a slice
demonstration, not as a universal tile rule.

Recommended runtime for that master: unified controller BER. A BER is not
automatically one draw call. `SteamRotorRenderer` submits a shaft and then each
blade.

## Groups

frame, radiator, fan, engine, coupling, alternator, exhaust, fuel, electrical,
control, maintenance.
