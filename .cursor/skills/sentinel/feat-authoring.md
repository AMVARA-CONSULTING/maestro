# Sentinel — task authorship (Maestro)

Use this shape, then **rename/prefix** to match the bound project's `TASKS-README.md`.
Mirror recent CLOSED tasks under that install's `tasks/done/` when unsure.

## Filename (common Helio / FEAT style)

```text
FEAT-0-YYYYMMDD-NNNN-short-slug.md
```

Example: `FEAT-0-20261108-0090-ui-pause-safe-area-android.md`

Other installs may require `NEW-0-YYYYMMDD-HHMM-slug.md` or issue-tied `FEAT-<n>-…`.
**Always follow the local README.**

## Body template

```markdown
# FEAT-0-YYYYMMDD-NNNN-short-slug

## GitHub Issue
- **Number:** 0
- **Title:** <player- or user-facing one line>
- **URL:**
- **Labels:** `<area>,<priority>,<platform?>,<type>`
- **Created:** YYYY-MM-DD

## Meta
- **Status:** `ready-for-dev`
- **Generated:** YYYY-MM-DDThh:mmZ
- **Priority:** P0 | P1 | P2
- **Assigned Agent:** `<coder> → <test> → <review> → <commit>` (project roles)
- **Depends on:** <prior task or none>
- **Source:** Human (YYYY-MM-DD) — <one-line dump>
- **Human refs:** <paths to screenshots / notes>
- **Version at dump:** `<x.y.z or n/a>`
- **Sentinel watch:** <watch-set id or none>
- **Catalog project:** `<project_id>`
- **Host:** `<ssh alias / local>`

## Research (required when non-trivial / multi-platform)
- Takeaway 1 — <URL>
- Takeaway 2 — <URL>
- Platform / host notes: <divergences>
- Local wins: <AGENTS.md / design / code cards>

## What's wrong / Why
<Short symptom from human or gap analysis.>

## One-sentence diff
<What changes for the user or ship shell.>

## Plan (coder)
**Root cause / approach:** <researched choice, not vibes>
**Files (likely):**
- `…`
**Skills / docs to skim:**
- `…`
**Out of scope:** <explicit>

## Acceptance Criteria
- [ ] …
- [ ] Project smoke / harness / tests as applicable
- [ ] Desktop A/B green when mobile/chrome touched (if relevant)
- [ ] Respect project human locks

## Testing instructions
1. <project smoke / test commands>
2. Capture / Read required PNGs if visual.
3. FAIL if …
4. Platforms / hosts to consider: <list>

## Status
| Phase | Status |
|-------|--------|
| Created | ready |
| Development | |
| Testing | |
| Closed | |
```

## Sizing rules

- One task = one verifiable slice (coder can finish in one step when possible).
- Split multi-surface dumps into ordered hold-queue tasks.
- Visual tasks: require PNG Read in Testing instructions; name human dump paths.
- Economy / billing / auth tasks: point at project locks; never invent currencies or secrets.
- Platform tasks: list each target OS/host and what “done” means per target.

## Queue placement

| Intent | Path |
|--------|------|
| Start immediately | `<aa_dir>/tasks/<TASK>.md` (only if root has no colliding active WIP/UNTESTED, or human overrides) |
| Ordered backlog | `<aa_dir>/tasks/hold/<queue>/` + README row when present |
| Frozen until human says go | `hold/sentinel-parked/` (or project equivalent); do **not** auto-promote |
| Not for loop yet | keep in hold; do not drop half-baked tasks in the active root |

Update the project agents `MEMORY.md` (if present) with a short “Sentinel filed …” note when you add a watch set.
