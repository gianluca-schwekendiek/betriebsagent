# erpnext

ERPNext (Frappe) als ERP, nur lesend (Entscheidung 0055). Es gibt ERPNext nur angeschlossen: Die Vorlage liegt unter `templates`, ein Admin schließt sie auf der Seite **Pipelines** an. In den Einstellungen wird es dann unter **ERP** wählbar.

| Pipeline | Objekt und Operation | Parameter | Aufrufe bei ERPNext |
| --- | --- | --- | --- |
| `erpnext/read` | `article.get` | `id` (Item Code) | `GET /api/resource/Item/<id>`, `GET /api/resource/Item Price` (Verkaufspreis), `GET /api/resource/Bin` (Bestand je Lager) |
| `erpnext/read` | `document.get` (Bestellung) | `id` (Name der Purchase Order) | `GET /api/resource/Purchase Order/<id>`, dann `GET /api/resource/Supplier/<Lieferant>` für die USt-IdNr. |

Zugang: API Key und API Secret eines ERPNext-Nutzers, gesendet als `Authorization: token <Key>:<Secret>` ([Frappe REST API](https://docs.frappe.io/framework/user/en/api/rest)). Der Nutzer braucht Leserechte auf Item, Item Price, Bin, Purchase Order und Supplier. Die Zugangsdaten gehen nur an den Host der Adresse.

Mock: `http://mocks:8100/erpnext` mit API Key `mock` und dem Token der Mock-Systeme als Secret. Es liefert die Daten von Mock-ERP und Mock-CRM in der Form der ERPNext-API.

Ungeprüft gegen ein echtes ERPNext:
- die Antwort bei einem unbekannten Dokument (das Mock antwortet mit 404);
- das Feld `currency` am Item Price;
- der Filter `selling` am Item Price.
