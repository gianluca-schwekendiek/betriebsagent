# Feldzuordnung mock-accounting

| Kanonisch (`document`) | Mock-Buchhaltung |
| --- | --- |
| `external_id`, `number` | `doc_id`, `doc_number` |
| `type`, `status` | `doc_type`, `posting_state` |
| `partner_id`, `reference` | `partner_no`, `po_number` |
| `date`, `due_date`, `currency` | `doc_date`, `due_date`, `currency` |
| `net_total`, `tax_total`, `gross_total`, `account` | gleiche Namen |
| `file` | `file.file_name` des abgelegten Originals, sonst `null` |
| `lines[].position`, `.description` | `line_no`, `line_text` |
| `lines[].quantity`, `.unit_price`, `.tax_rate` | `quantity` als String, `unit_price`, `tax_rate` |
| `lines[].article_number` | `null` (nicht vorhanden) |

`partner_vat_id` ist immer `null`: Die Buchhaltung nennt die USt-IdNr. am Beleg nicht. Partner (`contact.search`) wie in `pipelines/mock-crm/mapping.md`, mit `source_system` `mock-accounting` (Entscheidung 0055).

Beim Buchen (`document.create`): `number`, `partner_id`, `reference`, `date` werden zu `doc_number`, `partner_no`, `po_number`, `doc_date`; `lines[].description` zu `line_text`; `file.name` zu `file.file_name`. Die Menge muss eine ganze Zahl sein, sonst lehnt die Buchhaltung ab (400).
