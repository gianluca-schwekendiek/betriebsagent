# jira

Jira Cloud, nur der Bereich „Softtesting“ (Key `SCRUM`, in der API `project`) mit Testdaten. Neue Vorgänge haben den Typ `Task` (ID `10003`).

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `jira/read` | `ticket.get` | `id` (`SCRUM-<Nummer>`, nicht der Titel) |
| `jira/read` | `ticket.list` | optional `after` (der letzte Key der vorigen Seite, `SCRUM-<Nummer>`), `limit` (1–100, Standard 50); Vorgänge nach Key aufsteigend, je mit ihren Kommentaren, für den Wissens-Sync |
| `jira/write` | `ticket.create` | `subject`, optional `description`, `category`, `urgency`, `contact_id` |
| `jira/write` | `ticket.comment` | `id`, `text` |
| `jira/write` | `ticket.update` | `id` und **entweder** `status` (`open`, `in_progress`, `closed`) **oder** `assignee` (Jira-Account-ID, `null` hebt die Zuweisung auf) |
| `jira/meta` | `metadata.issue_types`, `metadata.statuses` | keine |
| `jira/meta` | `metadata.issue_type` | `id` (`SCRUM-<Nummer>`) |
| `jira/meta` | `metadata.fields` | `id` (Typ-ID) |

- Ein Statuswechsel klappt nur, wenn genau ein Übergang zum festgelegten Status führt (siehe `mapping.md`). Sonst kommt `invalid_request`. Nach „In Überprüfung“ wechselt die Pipeline nicht.
- Typ, Prioritäten und Zielstatus stehen als IDs in den Workflows. Nach Änderungen in Jira mit `jira/meta` prüfen und bei Bedarf anpassen.
- Meldet der Connector `WriteOutcomeUnknownError` (zum Beispiel nach 500, 502 oder einer ungültigen Antwort): In Jira nachsehen, nicht wiederholen.
- Ein abgelaufener oder falscher Token kann auch als `not_found` erscheinen, weil Jira Vorgänge ohne Leserecht mit 404 meldet.
- Höchstens die neuesten 100 Kommentare werden gelesen.
- Die Liste nutzt die JQL-Suche `/rest/api/2/search/jql` (die alte `/search` entfernt Atlassian) mit `project = SCRUM AND key > <after> ORDER BY key ASC` und lädt dann je Vorgang die Kommentare (Knoten „Split Out“, Entscheidung 0018). Scheitert eines dieser Lesen, kommt für die ganze Seite `upstream_error`. Ein falscher Token ergibt eine leere Liste, wie bei `ticket.get` ein `not_found`. Ungeprüft mit echten Vorgängen (lokal fehlte ein gültiger Token); auf der Seite Pipelines angeschlossenes Jira braucht nach dem 08.12.2026 einen neuen Anschluss für die Liste.
- `jira/meta` zeigt nur Einstellungen von Softtesting (Typen, Felder, Prioritäten, Status) und ist nicht an Connector oder Agent angebunden. Die Antwort enthält `items` und `total`, aber keine kanonischen Objekte (Entscheidung 0020). Ist `total` größer als die Zahl der `items`, fehlen Einträge.
- `category` darf beim Anlegen nur Buchstaben ohne Umlaute, Ziffern, `_` und `-` enthalten (höchstens 30 Zeichen). Sonst kommt `invalid_request`.
- Zum Abschalten `JIRA_SITE_URL` leeren und die Umgebung neu starten (`docker compose up -d --wait`). Der Import nimmt die Jira-Pipelines offline. Der Token bleibt in n8n gespeichert; bei Bedarf bei Atlassian widerrufen.
- Die Anfragen in `testdata/` werden schon an der Eingabeprüfung abgelehnt. Automatische Tests führen sie nicht aus.

## Einrichten

Zwei Wege; nie beide zugleich, sonst gibt es die Webhook-Pfade doppelt:

- **Auf der Seite Pipelines** (Entscheidung 0053): Als Admin „System anschließen“, Vorlage „Jira Cloud“, Adresse `https://<site>.atlassian.net`, E-Mail und API-Token (Schritt 3 unten). Die App reicht die Zugangsdaten einmal an n8n weiter und speichert sie nicht. „Trennen“ nimmt die Pipelines offline und löscht die Zugangsdaten in n8n.
- **Über `.env`**, wie bisher:


1. In `.env` die Zeile `JIRA_SITE_URL=https://<site>.atlassian.net` eintragen, ohne Schrägstrich am Ende.
2. `docker compose up -d --wait --build` ausführen. Das legt das leere Credential `jira` an und importiert die Pipelines.
3. Bei Atlassian einen API-Token **ohne Scopes** erstellen (höchstens 365 Tage gültig), am besten für ein eigenes Konto ohne Organisations-Admin-Rolle. Laut Atlassian lassen sich Bereichsberechtigungen in Jira Free nicht anpassen. Deshalb darf die ganze Site nur Testdaten enthalten. Tokens mit Scopes brauchen eine andere Basis-URL und funktionieren hier nicht.
4. Unter `https://n8n.localhost:8443` das Credential `jira` öffnen, E-Mail und API-Token eintragen und speichern. Domain und erlaubten Host nicht ändern.

Der Token steht nur in n8n, nie im Repo oder in `.env`. `docker compose --profile tools down -v` löscht ihn. Ändert sich die Site, müssen im Credential auch Domain und erlaubter Host angepasst werden.
