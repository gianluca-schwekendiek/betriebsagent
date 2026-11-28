# mock-accounting

Mock-Buchhaltung mit Eingangsrechnungen, fiktive Daten. Nur lesen; Schreiben und Suche nach Belegnummer folgen mit M6.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-accounting/read` | `document.get` | `id` |

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/accounting`.
