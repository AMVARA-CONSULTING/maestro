---
name: contract-review
description: >-
  Review contracts clause-by-clause against the AMVARA playbook (GREEN/YELLOW/RED,
  impact, redlines). Use when Luipy asks to review, redline, or risk-check a
  contract; never to generate a new appointment PDF (use contract-generator).
---

# contract-review

## Rules

- Generation and review stay separate.
- Follow `/root/outils/amvara-docs-typst/references/legal-playbook.md`.
- Compare against organisation playbook; do not invent Spanish/EU law beyond references.
- Output: clause → severity → impact → proposed redline.
- If posting to Redmine: ASD-STE100 English + Textile collapse (see `redmine-notes`).

## Inspiration (do not vendor whole repos)

Anthropic skills / knowledge-work legal workflows are the pattern reference for review structure. Local playbook overrides generic advice.
