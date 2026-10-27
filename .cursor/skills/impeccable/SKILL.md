---
name: impeccable
description: >-
  Opt-in frontend design process (review, critique, audit, craft). Use ONLY
  when Luipy names impeccable / "/impeccable" or clearly asks to use that
  skill on a web or app UI. Do NOT use for fleet ops, SSH, Redmine, Discord,
  HyperFrames, or inspect-only host work.
disable-model-invocation: true
license: Apache-2.0
metadata:
  upstream: "https://github.com/pbakaus/impeccable"
  upstream_commit: "d34c87e1a00989ae8dbdd7f6b30b70f23319e860"
  clone: "/root/outils/impeccable"
  note: "Markdown playbooks only. No npm, no engine binary, no hooks."
---

# Impeccable (Maestro opt-in)

Upstream: [pbakaus/impeccable](https://github.com/pbakaus/impeccable) (Apache-2.0).
Pinned clone: `/root/outils/impeccable` @ `d34c87e` (near skill-v4.8.0 / cli-v4.8.0).

Same gate as Archify / Brag / Humanizer / code-task: load this skill **only**
when the operator names it.

## Hard no

- `npm`, `npx impeccable`, `impeccable install`, engine launcher, browser
  extension, Cursor/Claude hooks, `~/.impeccable/`
- Fleet ops, SSH, Redmine, Discord runtime, HyperFrames, Typst, OpenCloud wipe
- Mutating product UI unless Luipy clearly asks to apply / polish / change
- Writing `PRODUCT.md` / `DESIGN.md` unless Luipy asks **and** a catalog web
  project is bound (never under `/root` or Maestro)
- `/impeccable live` / generate variants (fleet Chrome: max 1 window, 2 tabs)

## When to use

Luipy names impeccable and asks for UI work, typically:

- **review / critique / audit** of a catalog web project or a URL
- later: shape / polish / harden **only if** they ask to change code

Default for “haz un review”: **critique** then **audit**. Stay read-only.

## Paths

- Playbooks: `/root/outils/impeccable/skill/reference/`
- Source skill (do not copy into `~/.cursor`): `/root/outils/impeccable/skill/SKILL.src.md`
- Catalog id: `impeccable` on lu-zero
- Context: `contexts/impeccable/CONTEXT.md`
- Pair lookup (only if Luipy also names it): `ui-ux-pro-max`

## Agent workflow

1. Confirm the operator named this skill. If they only said “review this web”
   without the name, do a short generic review or ask; do not load upstream.
2. Name the target: bound catalog project path, or a URL. URL-only = visual/UX
   via chrome-mcp; no source audit.
3. Read existing `PRODUCT.md` / `DESIGN.md` in the **target** tree if present.
   Do not invent them. Do not run the upstream launcher.
4. Load the matching playbook from `skill/reference/` (usually `critique.md`
   and/or `audit.md`). For a mutate ask, read `craft-floor.md` before edits.
5. Browser: Maestro chrome-mcp (amvara2), **1 window / ≤2 tabs**. No cookies
   or passwords on Discord. Screenshots to outbound only if Luipy asks.
6. Discord: concise bullets (no Markdown pipe tables). Long reports → outbound
   `.md` / `.txt` under the session outbound dir.
7. Maestro safety still wins: smallest change, no secrets, reply language
   matches the operator, no em dash (U+2014).

## Uninstall

See [UNINSTALL.md](UNINSTALL.md) in this folder (covers Impeccable + Pro Max).
