---
name: blockbench-multiblock
description: >-
  Authors Minecraft multiblock machines with coordinate manifests, format
  selection from bounds and renderer, grid validation, and export limits. Use
  when a Blockbench model occupies more than one block or needs a shared
  machine visual.
---

# Multiblock authoring

Use after `blockbench-use` and `blockbench-modeling`.

## When

Minecraft machines that occupy more than one block, or any machine whose
runtime architecture is multiblock occupancy plus a shared visual.

## Format selection

Select the authoring format from actual coordinate bounds and from the target
rendering architecture. Model dimensions alone are not enough.

Check together:

1. Measure cube bounds in model units after origin lock.
2. Name the target renderer: vanilla Java block models, segmented cell models,
   unified BER, entity or Bedrock mesh, or a hybrid static plus animated overlay.
3. Check whether bones must animate. `java_block` cannot play bone clips.
4. Check whether every delivered Java cube stays inside `-16..32` after the
   chosen origin. A 16-unit cell slice can fit even when the master does not.
5. Check whether the BER or entity path can hold the master coordinates.

Do not start every large machine as Bedrock only because one axis exceeds 32.
Do not start every machine as `java_block` only because one cell is 16 units.

## Coordinate manifest

Write and keep a manifest before final art:

- global origin
- controller cell
- local axes and front direction
- occupied cells
- exact envelope
- four horizontal orientations
- collision and selection volumes
- logical IO points

Keep cube coordinates absolute. Group origin is a pivot, not a translation of
cube `from`/`to`.

Compare the brief envelope with the live project shape. Document a mismatch.
Do not silently rebuild the live mod.

## Grid validation

After blockout, and again after correction:

- validate floating parts
- render untextured views
- overlay a visible 16-unit block grid
- confirm occupied cells and envelope

A missing grid pass is not optional on a multiblock.

## Mechanical hierarchy

Keep a component hierarchy with a mechanical purpose for each major group.
Do not merge those groups into one anonymous mesh if later animation or IO
needs the parts.

## UV and tiled textures

Keep 1 texel per model unit unless the art brief says otherwise.

`wrap_mode` `repeat` can preview tiled faces in Blockbench or bb-render. That
preview is not a Java runtime guarantee.

Do not use UV clamping as a universal solution for tiled textures. Clamping a
large tiled face to 0-16 crops or stretches the motif. It does not preserve
1:1 density.

Valid methods, chosen per target:

- split the face into tiles that each map 0-16
- rebuild UVs after cell slicing so each slice keeps density
- use a BER or Bedrock path that can sample wrapped or repeated UVs
- map a unique motif to 0-16 when the face is a unique panel, not a tile

Unique motifs such as a control panel stay full 0-16 maps.

## Export and facing

Export the format the target renderer needs.

- Record unified Java `-16..32` failures. Do not ship that failed file.
- If segmented Java models are required, slice cells and rebuild UVs.
- Do not `y`-rotate one north cell model for east, south, or west. Bake
  world-aligned models per facing, or use a BER that applies one rigid
  transform to the unified mesh.

## Unified BER is not one draw call

A unified controller BER can draw one continuous machine. That does not mean
one GPU draw call.

Draw count still depends on RenderType, texture bindings, solid/cutout/
translucent passes, separately submitted baked parts, overlay or animated
bones, and light or crumbling buffers.

When recommending a BER, state continuity, occupancy, and animation benefits.
Do not claim an automatic single draw call.

## Visual pack

Deliver textured views, exploded view, player scale, grid overlay, and a
project reference comparison.

## Do not

- Write into a live mod until the operator asks.
- Drop the coordinate manifest, controller origin, grid validation, or
  mechanical hierarchy.
- Treat UV clamp as the production rule for tiled faces.

## References

- Diesel generator envelope, format failure, and cell-slice notes: [reference.md](reference.md)
