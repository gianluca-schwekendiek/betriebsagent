# zammad

Zammad über seine REST-API (`/api/v1`). Die Workflows liegen in `templates/`, nicht in `workflows/`: Der Import beim Start fasst sie nie an. Ein Admin schließt Zammad auf der Seite **Pipelines** an (Entscheidung 0053); erst dann gibt es die Webhooks.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `zammad/read` | `ticket.get` | `id` (Ticket-ID aus der API, nicht die angezeigte Nummer) |
| `zammad/read` | `ticket.list` | optional `after` (die letzte Ticket-ID der vorigen Seite), `limit` (1–100, Standard 50); Tickets nach ID aufsteigend, je mit ihren Artikeln, für den Wissens-Sync |
| `zammad/write` | `ticket.create` | `subject`, optional `description`, `urgency`; `category` und `contact_id` werden geprüft, aber nicht übertragen |
| `zammad/write` | `ticket.comment` | `id`, `text` (als interne Notiz) |
| `zammad/write` | `ticket.update` | `id` und **entweder** `status` (`open`, `in_progress`, `closed`) **oder** `assignee` (Zammad-Nutzer-ID, `null` hebt die Zuweisung auf) |

- Nach jedem Schreiben liest die Pipeline das Ticket mit allen Artikeln neu und gibt es kanonisch zurück. Scheitert dieses Lesen, kommt `upstream_error`: Dann in Zammad nachsehen, nicht wiederholen.
- Die Liste fragt die Ticketsuche (`/api/v1/tickets/search?query=id:[<after+1> TO *]&sort_by=id&order_by=asc&per_page=<limit>&expand=true`) und lädt dann je Ticket die Artikel (Knoten „Split Out“, Entscheidung 0018). Scheitert eines dieser Lesen, kommt für die ganze Seite `upstream_error`. Ungeprüft gegen ein echtes Zammad: ob die Suche das Feld `id` so annimmt; die Zammad-Doku zeigt Bereiche mit `[N TO *]`, nennt `id` aber nicht ausdrücklich.
- Wer Zammad vor dem 08.12.2026 angeschlossen hat, schließt es einmal neu an: Erst dann bekommt n8n die Vorlage mit der Liste.
- Neue Tickets landen in der Gruppe `Users` (Standardgruppe von Zammad).
- Die Zuständigen für Zammad stehen in einer eigenen Liste (`TICKET_ASSIGNEES_ZAMMAD`, auch auf der Seite Einstellungen), mit den Nummern der Konten ab 2, zum Beispiel `Team Support=3`.
- Die Anfragen in `testdata/` laufen im E2E-Test gegen das Mock, solange es angeschlossen ist.

## Anschließen

**An das Mock** (lokal und auf dem Server): Als Admin auf der Seite Pipelines „System anschließen“ wählen, Vorlage „Zammad“, Adresse genau `http://mocks:8100/zammad`. Als Zugriffstoken dient der Token der Mock-Systeme; anzeigen nur für Menschen:

```powershell
docker compose exec mocks cat /run/secrets/mocks_api_token
```

**An ein echtes Zammad**: Adresse `https://<host>` ohne Pfad. In Zammad unter Profil → Token-Zugriff einen Token mit der Berechtigung `ticket.agent` anlegen, am besten für ein eigenes Konto mit Zugriff nur auf Testgruppen. Die App reicht den Token einmal an n8n weiter und speichert ihn nicht. „Trennen“ nimmt die Pipelines offline und löscht den Token in n8n; widerrufen lässt er sich nur in Zammad.

Ungeprüft: der Anschluss an ein echtes Zammad, insbesondere ob es Tickets ohne `customer` anlegt und den Zustand `new` per API wieder setzen lässt (siehe `mapping.md`).

Damit die App in Zammad schreibt, auf der Seite **Einstellungen** das Ticketsystem `zammad` wählen. Der Server bleibt bei `mock-tickets`.
