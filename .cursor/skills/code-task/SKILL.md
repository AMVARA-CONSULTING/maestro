---
name: code-task
description: >-
  Opt-in product-coding loop: short spec, small plan with paths, implement,
  then verify before claiming done. Use ONLY when Luipy names code-task /
  Superpowers (harvest) / "/code-task", or clearly asks to code a product
  change (web page, SEO markup in a repo, Helio3, Maestro git feature).
  Do NOT use for fleet ops, SSH, Redmine, Discord, inspect-only, or
  "do this now" host work.
disable-model-invocation: true
license: MIT
metadata:
  inspired_by: "https://github.com/obra/superpowers"
  note: "Practices only. Not the upstream plugin or SessionStart hook."
---

# code-task (Maestro opt-in)

Harvest of a few Superpowers *practices* (MIT). **Not** the obra/superpowers
plugin, worktrees, mandatory TDD, or "invoke before any reply".

Same gate as Archify / Brag / Humanizer: load this skill only when the
operator names it or the request is clearly **product code** in a git tree.

## Hard no

Do **not** use this skill for:

- Fleet ops (SSH, systemd, Docker, HAProxy, nginx reload)
- Redmine journals, Discord replies, catalog inspect
- OpenCloud / mail / user-data cleanup
- Ask-mode / inspection-only turns
- Archify, Brag, Humanizer, Impeccable, UI/UX Pro Max, Typst invoices/contracts (those skills own verify)

If both ops and code appear, do the ops path first without this loop. Switch
here only for the coding slice.

## Live DocumentRoot (deploy gate)

If the project is a **live DocumentRoot** (see rule
`.cursor/rules/maestro-live-docroot-deploy.mdc`): writing the served path
**is deploy**. Do not treat “implement” as deploy auth.

- Hard stops in the prompt (read-only / no deploy / review only) → patch in a
  **git worktree** (or non-served workspace), show the diff, do not write live.
- Deploy to the live path only with **explicit or unequivocal** authorization
  from that rule.
- Commit stays separate (only if Luipy asks).

## Loop (keep it short)

1. **Spec (few lines).** What changes, which repo/path/host, what "done" means.
   If the ask is already that specific, do not interrogate. If scope is wide,
   ask **one** clarifying question or state the smallest slice you will do.
2. **Plan.** 3-8 bullets. Each bullet: file path(s) + what you will change +
   how you will check it. No essay. On `live_docroot` without deploy auth,
   plan the worktree path first.
3. **Implement** the smallest change that matches the spec. Follow project
   `AGENTS.md` / `.cursor/` / catalog CONTEXT over this skill. On
   `live_docroot` without deploy auth, implement in the worktree only.
4. **Verify before done.** Run the check you named. Examples:
   - tests / linter the repo already uses
   - `curl` or browser flow for a web change (live only after deploy auth)
   - HyperFrames `check` / Typst `validate_pdf_text.py` when those skills apply
   - Helio3: exercise the page or game path you touched
   If the check fails, fix or say it failed. Do not claim success.
5. **Report** on Discord: paths, result of the check, what you did not do.

## Debug (when it is a product bug)

1. Reproduce (command or failing test).
2. Name the cause (file + why).
3. Patch the cause, not a symptom nearby.
4. Re-run the same reproduction. Stop when it passes.

## Git

Normal Maestro git rules: commit only if Luipy asks (except Maestro shipping
per `maestro-version-bump.mdc`). Identity `Luipy56` per command. No
`--force`. Worktrees are allowed when required by
`maestro-live-docroot-deploy.mdc` (not Superpowers ceremony).

## Anti-patterns

- Installing `/add-plugin superpowers` on lu-zero
- Brainstorming 20 questions before a one-file patch
- TDD on ops or on a repo with no test harness
- Declaring done because the code "looks right"
- Copying upstream Superpowers `SKILL.md` files verbatim
