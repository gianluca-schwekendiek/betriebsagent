# Feldzuordnung lexware

| Kanonisch (`document`) | Lexware (Voucher) |
| --- | --- |
| `external_id` | `id` |
| `type` | `purchaseinvoice` und `purchasecreditnote` → `incoming_invoice`, Verkaufsbelege → `invoice` |
| `number`, `status` | `voucherNumber`, `voucherStatus` |
| `partner_id` | `contactId` (Sammelkontakt → leer) |
| `partner_vat_id`, `reference` | `null` |
| `date`, `due_date` | `voucherDate`, `dueDate` (Datum ohne Uhrzeit) |
| `currency` | fest `EUR` |
| `net_total`, `tax_total`, `gross_total` | `totalGrossAmount − totalTaxAmount`, `totalTaxAmount`, `totalGrossAmount` |
| `account` | `categoryId` der ersten Position |
| `file` | erste Datei-ID in `files` |
| `lines` | je Position: Menge 1, `amount` als Preis, `taxRatePercent` |

In der Belegliste (`document.search`) fehlen Positionen, Steuer und Konto: `net_total`, `tax_total`, `account` und `file` sind dort `null`, `gross_total` ist `totalAmount`.

| Kanonisch (`contact`) | Lexware (Kontakt) |
| --- | --- |
| `external_id`, `name` | `id`, `company.name` (bei Personen Vor- und Nachname) |
| `type` | Rolle `vendor` → `supplier`, sonst `customer` |
| `address` | erste Rechnungsadresse: `street`, `zip`, `city`, `countryCode` |
| `vat_id` | `company.vatRegistrationId` |
| `default_account` | `null` |

Beim Buchen (`document.create`):
- `number`, `date`, `due_date` werden zu `voucherNumber`, `voucherDate`, `dueDate`.
- `partner_id` wird zu `contactId`, die Bestellung zu `remark` („Bestellung PO-4007“).
- Die Summen gehen als `totalGrossAmount` und `totalTaxAmount`, dazu eine Position aus `net_total`, `tax_total`, dem gemeinsamen Steuersatz und `account` als `categoryId`.
- Das Original wird als Datei hochgeladen.
