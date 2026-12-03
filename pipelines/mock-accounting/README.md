# mock-accounting

Mock-Buchhaltung mit Eingangsrechnungen, fiktive Daten. Seit M6 bucht sie Eingangsrechnungen und legt das Original mit ab, in einer Transaktion (Entscheidung 0037). Dubletten verhindert sie nicht; das prüft der Workflow.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-accounting/read` | `document.get` | `id` |
| `mock-accounting/read` | `document.search` | `number` (Belegnummer, 1 bis 50 Zeichen) |
| `mock-accounting/write` | `document.create` | Buchung: `number`, `partner_id`, `reference`, `date`, `due_date`, `currency`, `net_total`, `tax_total`, `gross_total`, `account`, `lines`, `file` (`name`, `media_type`, `content` als Base64) |

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/accounting`.
