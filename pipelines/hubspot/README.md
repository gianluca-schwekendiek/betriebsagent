# hubspot

HubSpot als CRM, nur lesend: Firmen als Kunden und Lieferanten (Entscheidung 0055). Es gibt HubSpot nur angeschlossen: Die Vorlage liegt unter `templates`, ein Admin schließt sie auf der Seite **Pipelines** an. In den Einstellungen wird es dann unter **CRM** wählbar.

| Pipeline | Objekt und Operation | Parameter | Aufruf bei HubSpot |
| --- | --- | --- | --- |
| `hubspot/read` | `contact.get` | `id` (ID der Firma, Ziffern) | `GET /crm/objects/2026-09/companies/<id>?properties=…` |
| `hubspot/read` | `contact.search` | `query` (genau die USt-IdNr. oder ein Teil des Namens, 1 bis 100 Zeichen), optional `limit` (1 bis 100, Standard 10) | `POST /crm/objects/2026-09/companies/search` mit zwei Filtergruppen (ODER): `ust_idnr` `EQ` und `name` `CONTAINS_TOKEN` mit `*` |

Eine Suche nach der Nummer gibt es hier nicht: Das Filtern nach der ID einer Firma ist in der Doku nicht beschrieben.

## Einrichten in HubSpot

1. Service Key mit dem Recht `crm.objects.companies.read` anlegen ([Account service keys](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/authentication/account-service-keys)).
2. Zwei eigene Eigenschaften für Firmen anlegen ([Eigenschaften anlegen](https://knowledge.hubspot.com/properties/create-and-edit-properties)), beide als einzeiliger Text:
   - `ust_idnr`: USt-IdNr.
   - `aufwandskonto`: Aufwandskonto für Eingangsrechnungen.
3. Lieferanten bekommen den Typ „Vendor“.

Zugang: Der Service Key geht als `Authorization: Bearer <Key>` nur an `api.hubapi.com`.

Mock: `http://mocks:8100/hubspot` mit dem Token der Mock-Systeme als Key. Es liefert die Firmen des Mock-CRM; die ID ist die Nummer des Kontakts (L-2003 → 2003).

Ungeprüft gegen ein echtes HubSpot:
- die internen Namen `address`, `zip`, `country` und `type`;
- der Wert `VENDOR` für Lieferanten;
- die Antwort auf eine unbekannte ID (das Mock antwortet mit 404).

Prüfen lässt sich das mit `GET /crm/properties/2026-09/companies`. Ist `type` anders benannt, findet die Rechnungsprüfung keinen Lieferanten, und ein Mensch übernimmt.
