# Invoicing notes (Spain / AMVARA docs)

- Default VAT rate for domestic B2B services in samples: **21%** unless operator specifies otherwise.
- Always set `fictional: true` for demo documents and label SAMPLE / FICTIONAL on the PDF.
- Required invoice fields: number, issue date, seller (name, tax_id, address, email), buyer (name, tax_id, address), line items, vat_rate, currency.
- Totals are computed by the Typst template and cross-checked in `scripts/build.sh` (subtotal, VAT, total).
- Do not invent IBAN, tax IDs, or client data. Use placeholders only when `fictional: true` and mark them clearly.
- Payment terms default wording: 14 days; invoices to contabilidad@amvara.de.
- Keep JSON as the source of truth; never hand-edit only the PDF.
