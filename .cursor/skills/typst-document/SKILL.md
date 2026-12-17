---
name: typst-document
description: >-
  Shared Typst compile pipeline for AMVARA/Luipy PDFs (JSON → template → typst
  compile → validate). Use when generating invoices, contracts, reports, or other
  branded business PDFs via amvara-docs-typst; when fixing Typst build errors;
  or when checking Typst CLI version/fonts.
---

# typst-document

## Canonical install

| What | Where |
|------|--------|
| Tree | `/root/outils/amvara-docs-typst` |
| Typst CLI | `/root/.local/bin/typst` (v0.13.1) |
| Build | `/root/outils/amvara-docs-typst/scripts/build.sh` |
| PDF text QA | `/root/outils/amvara-docs-typst/scripts/validate_pdf_text.py` |
| Legacy reference | `ssh home` → `~/Documents/amvara-docs` (Pandoc/LaTeX; do not delete) |

## Rules

1. **Data ≠ layout.** Agent writes/edits JSON (or YAML converted to JSON). Typst templates only render.
2. **No full-repo clones** of Anthropic/Typst into Maestro. Use this tree + official Typst CLI.
3. **Always keep** `data.json` + PDF in the output folder (for invoice/contract). One-off reports: keep `.typ` source next to the PDF under `output/` or outbound work dir.
4. **Never invent** fiscal IDs, IBANs, clauses, or client facts. If `fictional` is false and a field is missing, stop and ask.
5. **Never mix brands** (AMVARA navy/red vs Luipy black).
6. **No em dash** (U+2014) in generated document text.
7. Mark samples with `"fictional": true` and SAMPLE badge.
8. **Prefer templates** (`templates/amvara|luipy` + `common.typ`). Avoid inventing a full one-off layout unless Luipy asks for a non-invoice/contract doc; then reuse brand tokens/helpers from `common.typ`.
9. **Typst markup vs code (critical):** Inside content brackets `[...]`, function calls need `#` (`[#text(fill: black)[x]]`). Bare `text(...)` / `align(...)` / `grid(...)` inside `[...]` is emitted as **literal text** (compile still succeeds). That text often wraps in a narrow column and **overlaps** the next cell. Prefer `#list` / `#enum` for bullets; or put helpers in **code** blocks `{ ... }` / `#let` bodies without nesting bare calls inside `[...]`.
10. **Classification (mandatory for AMVARA non-invoice docs):** Every AMVARA report / proposal / investigation / technical note must show the **classification type** on the document (not only in Discord). Reference: Redmine attachment [12772](https://redmine.amvara.de/attachments/12772) (`#7952` proposal) — cover line `Classification Confidential - …` and footer mark. Use helpers in `templates/amvara/common.typ`:
    - `#classification-line("Confidential - AMVARA internal / <project>")` on the cover / title block
    - `#classification-row(...)` inside Document control `kv-table` (label **Classification**)
    - `#amvara-page(..., classification: "…")` so the **footer** repeats the mark
    - Put `"classification": "…"` in `data.json` and render from it; do not invent a weaker marking than the audience requires
    - Default when Luipy does not specify: `Confidential - AMVARA internal`
    - Client-facing: e.g. `Confidential - for <client> operations stakeholders`
    - ASCII hyphen `-` only (never U+2014). Invoices may keep the default footer mark; proposals/reports must not omit Classification.
11. **Always run PDF text QA** after `typst compile` (and after `build.sh`):

```bash
python3 /root/outils/amvara-docs-typst/scripts/validate_pdf_text.py path/to/file.pdf
```

Do not deliver a PDF that fails this check. Install `pypdf` if missing (`pip3 install --break-system-packages pypdf`).

## Compile

```bash
export PATH="/root/.local/bin:$PATH"
cd /root/outils/amvara-docs-typst
./scripts/build.sh invoice samples/invoice-fictional.json
./scripts/build.sh contract samples/contract-fictional.json
```

`build.sh` runs `validate_pdf_text.py` on the output PDF.

For Discord delivery, copy PDFs to `data/outbound/<thread_id>/`.

## Sibling skills

- `invoice-generator` — invoices
- `contract-generator` — contracts / letters of appointment
- `contract-review` — clause review / redlines (no PDF generation)
