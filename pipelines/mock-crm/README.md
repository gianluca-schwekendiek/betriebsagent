# mock-crm

Mock-CRM mit Kunden und Lieferanten, fiktive Daten. Nur lesen.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-crm/read` | `contact.get` | `id` |
| `mock-crm/read` | `contact.search` | `query` (Name, Nummer oder genau die USt-ID), optional `limit` (1 bis 100, Standard 10) |

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/crm`.
