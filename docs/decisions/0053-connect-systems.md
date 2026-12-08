# 0053 Systeme auf der Seite Pipelines anschließen

Datum: 07.12.2026 · Status: angenommen · nach Meilenstein 9 · ergänzt 0018, 0020 und 0040

**Kontext:** Ein Fremdsystem ließ sich nur auf dem Server anbinden. Für Jira hieß das: `JIRA_SITE_URL` in `.env`, Neustart, Zugangsdaten im n8n-Editor über einen SSH-Tunnel (0020). Du willst Systeme auf der Seite **Pipelines** anschließen, aus geprüften Vorlagen.

**Entscheidung (Dialoge vom 07.12.2026):**
- **Vorlagen statt freier Workflows (V1):** Eine Vorlage ist die Pipeline eines Systems im Repo (`pipelines/<system>/workflows`), mit Platzhalter für die Adresse wie bisher bei Jira. Der Katalog steht in `app/connectors/catalog.py`. Erste Vorlage: Jira Cloud.
- **Formular in der App (V1a):** Ein Admin gibt Adresse und Zugangsdaten ein. Die App gibt die Zugangsdaten einmal an n8n weiter. Sie speichert und loggt sie nicht und schickt sie nicht zurück. Gespeichert bleiben sie nur in n8n, verschlüsselt mit dessen Schlüssel.
- **Hilfsdienst `n8n-connect` statt n8n-API:** Ein kleiner Node-Server im n8n-Image legt Zugangsdaten und Workflows mit der n8n-Kommandozeile an, wie `n8n-import` beim Start. Er läuft nur im Compose-Netz, ohne Port nach außen, und antwortet nur mit dem neuen Geheimnis `n8n_connect_token`. Damit hält `api` keinen n8n-API-Schlüssel (0040, Alternative B2 bleibt abgelehnt). Er lässt sich in CI und E2E mit dem echten n8n prüfen.
- **Eigene IDs:** Zugangsdaten und Workflows einer Verbindung haben IDs mit dem Präfix `Conn`. Der Hilfsdienst lehnt alle anderen ab, auch `PipelineToken001` und die IDs der Repo-Workflows. Der Import beim Start fasst nur Repo-IDs an, angeschlossene Workflows überleben also jeden Neustart. Webhooks bekommen das Präfix `conn-`; die Webhook-Pfade bleiben gleich (`jira/read`), der Connector ruft das System also wie bisher.
- **Ablauf:**
  1. Zugangsdaten und Workflows importieren, veröffentlichen.
  2. Warten, bis die Lese-Pipeline eine leere Anfrage mit `invalid_request` ablehnt (höchstens `CONNECT_WAIT_SECONDS`, 40 s).
  3. Ein Testticket lesen; „nicht gefunden“ zählt als Erfolg.
  - Trennen nimmt die Workflows offline und überschreibt die Zugangsdaten ohne Werte.
- **Nebeneinander mit `.env`:** Der Weg über `JIRA_SITE_URL` bleibt unverändert. Ist die Variable gesetzt, bietet die Seite Jira nicht an und sagt warum; `api` liest dafür nur, ob sie gesetzt ist.
- **Rechte:** Anschließen und Trennen nur mit der Rolle `admin` und CSRF-Prüfung, wie die Einstellungen (0046). Die Leitung sieht Vorlagen und Verbindungen. Die Seite Pipelines erscheint auch für Admins; die Aufrufe der Pipelines sieht weiter nur die Leitung (0040).
- **Daten:** `connectors.connections` (aktueller Stand) und `connectors.connection_changes` (nur anfügbar) halten System, Adresse, Status, Code, wer und wann, nie Zugangsdaten (Migration 0024). Export je Person nennt die eigenen Änderungen (`pipeline_connections`); die Löschung behält sie wie `decided_by` (0024).
- **Lizenz:** Die Sustainable Use License von n8n erlaubt das für den eigenen Betrieb. Kunden ihre Systeme über das Produkt anschließen oder Workflows bauen zu lassen, bräuchte laut [License FAQ](https://github.com/n8n-io/n8n-docs/blob/main/docs/n8n-community-license/license-faq.md) einen OEM-Vertrag mit n8n.

**Alternativen:**
- V2, den n8n-Editor für Admins öffnen: Er wäre aus dem Internet erreichbar, und unsere Regeln (kein Modellaufruf, keine Geschäftsregeln, kanonisches Format) ließen sich nicht erzwingen.
- V3, ein eigener Connector ohne n8n: widerspricht „Fremdsysteme nur über n8n“.
- n8n-API mit Schlüssel in `api`: Ohne Anmeldung im Editor gibt es keinen Schlüssel, also auch keinen Test in CI. Dazu 0040 B2.
- V1b, Zugangsdaten weiter im Editor eintragen; V1c, ein Befehl auf dem Server.

**Folgen:**
- Neuer Dienst `n8n-connect` mit Healthcheck; er braucht dieselben Rechte an der n8n-Datenbank wie `n8n-import`. Die Zugangsdaten liegen nur im Speicher und kurz als Datei mit 0600 im `tmpfs` des Dienstes.
- Ein angeschlossenes System erscheint unter „Pipelines“ mit seinen Aufrufen, sobald die App es nutzt; welches Ticketsystem die App nutzt, bestimmt weiter `TICKET_SYSTEM`. Seit dem 08.12.2026 (Nachtrag in 0030) lässt es sich nur auf ein angeschlossenes System stellen, und offene Freigaben behalten ihr System, solange es angeschlossen bleibt.
- Wird `JIRA_SITE_URL` gesetzt, während Jira über die Seite angeschlossen ist, kämen zwei Workflows mit denselben Webhook-Pfaden. Vorher auf der Seite trennen.
- Ungeprüft: ein Anschluss an ein echtes Jira. E2E prüft den Hilfsdienst mit der echten n8n-Kommandozeile, aber ohne Aufruf nach außen.

**Nachtrag Zammad (PR 2, 07.12.2026):**
- **Mock:** Ein kleines Zammad im Dienst `mocks` unter `/zammad/api/v1` (Tickets mit Artikeln, Felder nach der Zammad-Doku, Header `Authorization: Token token=…` mit dem Token der Mock-Systeme). Neues Schema `zammad` mit Testdaten. Damit der Server es bekommt, ohne seine übrigen Mock-Daten zu verlieren, befüllt `seed-mocks --keep-existing` jetzt auch ein später hinzugekommenes System (`seed_new_schemas`).
- **Vorlage:** `pipelines/zammad/templates` statt `workflows`: Der Import beim Start fasst sie nie an, Zammad gibt es nur angeschlossen. Erlaubte Adresse: ein öffentlicher Hostname über `https` ohne Port und Pfad oder genau `http://mocks:8100/zammad`. Der Token geht nur an diesen Host.
- **Ticketsystem `zammad`:** wählbar in den Einstellungen; Ticket-IDs `^[1-9][0-9]{0,9}$`; Zuweisen braucht Zammad-Nutzer-IDs in `TICKET_ASSIGNEES`. Feldzuordnung in `pipelines/zammad/mapping.md` (Kategorie und Kontakt werden nicht übertragen, Kommentare sind interne Notizen). Der Server bleibt bei `mock-tickets`.
- Ungeprüft: ein echtes Zammad (Tickets ohne `customer`, Zustand `new` wieder setzen).
