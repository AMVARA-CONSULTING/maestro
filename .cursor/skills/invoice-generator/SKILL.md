---
name: invoice-generator
description: >-
  Generate AMVARA or Luipy invoices as PDF via structured JSON and Typst.
  Use when Luipy asks for a factura/invoice, billing PDF, or VAT line items
  for AMVARA/Luipy; not for contract drafting or legal review.
---

# invoice-generator

## Flow

1. Read `/root/bots/maestro/.cursor/skills/typst-document/SKILL.md`.
2. Collect mandatory fields (see schema). Do not invent tax data.
3. Write JSON conforming to `/root/outils/amvara-docs-typst/schemas/invoice.schema.json`.
4. Run `./scripts/build.sh invoice <file.json>`.
5. Deliver PDF (+ keep `data.json`). For Discord: copy to `data/outbound/<thread_id>/`.

## Defaults (AMVARA)

- Seller: AMVARA CONSULTING S.L. · ES-B65707994 · Barcelona · contabilidad@amvara.de
- VAT: 21% unless told otherwise
- Currency: EUR
- Payment: 14 days

References: `/root/outils/amvara-docs-typst/references/company-amvara.md`, `invoicing-spain.md`.

## Examples

```bash
cd /root/outils/amvara-docs-typst
./scripts/build.sh invoice samples/invoice-fictional.json          # AMVARA
./scripts/build.sh invoice samples/invoice-luipy-fictional.json    # Luipy (ES)
```

Luipy defaults: Spanish, black brand, `yoelberjaga@gmail.com` / `www.ldeluipy.es`. See `references/company-luipy.md`.