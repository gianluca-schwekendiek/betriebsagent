# mock-accounting

Mock-Buchhaltung mit Eingangsrechnungen, fiktive Daten. Seit M6 bucht sie Eingangsrechnungen und legt das Original mit ab, in einer Transaktion (Entscheidung 0037). Dubletten verhindert sie nicht; das prüft der Workflow.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-accounting/read` | `document.get` | `id` |
| `mock-accounting/read` | `document.search` | `number` (Belegnummer, 1 bis 50 Zeichen) |
| `mock-accounting/read` | `contact.search` | `query` (Name, Nummer oder genau die USt-ID), optional `limit` (1 bis 100, Standard 10); die Partner der Buchhaltung, im Mock dieselben wie im Mock-CRM (Entscheidung 0055) |
| `mock-accounting/write` | `document.create` | Buchung: `number`, `partner_id`, `reference`, `date`, `due_date`, `currency`, `net_total`, `tax_total`, `gross_total`, `account`, `lines`, `file` (`name`, `media_type`, `content` als Base64) |

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/accounting`.
