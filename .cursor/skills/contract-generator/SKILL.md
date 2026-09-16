---
name: contract-generator
description: >-
  Generate AMVARA or Luipy service agreements / letters of appointment as PDF
  via structured JSON and Typst. Use when Luipy asks for a contract, appointment
  letter, hosting agreement, or NDA draft PDF; not for reviewing opposing paper.
---

# contract-generator

## Flow

1. Read `typst-document` skill.
2. Prefer wording from legacy samples on home: `~/Documents/amvara-docs/Amvara/contracts/` (via `ssh home`). Adapt; do not replace AMVARA clauses with generic internet templates.
3. Write JSON per `/root/outils/amvara-docs-typst/schemas/contract.schema.json`.
4. Template key: `service-agreement` (default). Future: `nda`, `subscription`, `maintenance`.
5. `./scripts/build.sh contract <file.json>`.
6. Keep source JSON + PDF. Mark fictional samples clearly.

## AMVARA appointment pattern

From legacy `letter-of-appointment-nordwind.md`: title, fees table, scope, options, parties, acceptance checkboxes, dual signature block, Spain/Barcelona law.

## Examples

```bash
cd /root/outils/amvara-docs-typst
./scripts/build.sh contract samples/contract-fictional.json           # AMVARA EN
./scripts/build.sh contract samples/contract-luipy-fictional.json     # Luipy ES
```

Luipy pattern (from legacy `test-hosting-care-contract.md`): Spanish, alcance / fuera de alcance, tarifas, aceptación, firmas Luipy | contraparte.

Review is a **separate** skill: `contract-review`.