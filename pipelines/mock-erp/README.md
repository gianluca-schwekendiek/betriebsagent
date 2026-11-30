# mock-erp

Mock-ERP mit Artikeln und Bestellungen, fiktive Daten. Nur lesen.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-erp/read` | `article.get` | `id` |
| `mock-erp/read` | `document.get` (Bestellung) | `id` |

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/erp`.
