# Mock-Systeme

Ein FastAPI-Dienst mit vier Mock-Systemen und ausschließlich fiktiven Daten. Er ist nur im Compose-Netz unter `http://mocks:8100` erreichbar. Jeder Aufruf braucht den Header `X-Mock-Token`, außer `/health/ready`.

| System | Endpunkte |
| --- | --- |
| CRM | `GET /crm/contacts?q=&limit=`, `GET /crm/contacts/{contact_no}` |
| ERP | `GET /erp/articles?q=&limit=`, `GET /erp/articles/{sku}`, `GET /erp/purchase-orders/{po_number}` |
| Buchhaltung | `GET /accounting/documents?number=`, `GET /accounting/documents/{doc_id}` |
| Tickets | `GET /tickets/{ticket_no}`, `POST /tickets`, `POST /tickets/{ticket_no}/comments`, `PATCH /tickets/{ticket_no}` |

- Listen kommen als `{"items": […]}`, Beträge als String.
- Die Feldnamen sind absichtlich nicht kanonisch. Die Übersetzung ist Aufgabe der n8n-Pipelines.
- `seed-mocks` setzt die Datenbank `mocks` bei jedem `docker compose up` und jedem `docker compose run --rm e2e` auf `data/seed/*.csv` zurück. Eigene Änderungen gehen dabei verloren.
