# jira

Jira Cloud, nur der Bereich „Softtesting“ (Key `SCRUM`, in der API `project`) mit Testdaten. Im Workflow steht der Vorgangstyp `Aufgabe`. Ob Jira ihn annimmt, ist noch nicht geprüft. Bis dahin nichts anlegen.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `jira/read` | `ticket.get` | `id` (`SCRUM-<Nummer>`, nicht der Titel) |
| `jira/write` | `ticket.create` | `subject`, optional `description`, `category`, `urgency`, `contact_id` |
| `jira/write` | `ticket.comment` | `id`, `text` |
| `jira/write` | `ticket.update` | `id` und **entweder** `status` (`open`, `in_progress`, `closed`) **oder** `assignee` (Jira-Account-ID, `null` hebt die Zuweisung auf) |

- Ein Statuswechsel klappt nur, wenn genau ein Übergang zur passenden Statuskategorie führt. Sonst kommt `invalid_request`.
- 502 nach einer Schreibaktion heißt: In Jira nachsehen, nicht wiederholen.
- Ein abgelaufener oder falscher Token kann auch als `not_found` erscheinen, weil Jira Vorgänge ohne Leserecht mit 404 meldet.
- Höchstens die neuesten 100 Kommentare werden gelesen.

## Einrichten

1. In `.env` die Zeile `JIRA_SITE_URL=https://<site>.atlassian.net` eintragen, ohne Schrägstrich am Ende.
2. `docker compose up -d --wait --build` ausführen. Das legt das leere Credential `jira` an und importiert die Pipelines.
3. Bei Atlassian einen API-Token **ohne Scopes** erstellen (höchstens 365 Tage gültig), am besten für ein eigenes Konto ohne Organisations-Admin-Rolle. Laut Atlassian lassen sich Bereichsberechtigungen in Jira Free nicht anpassen. Deshalb darf die ganze Site nur Testdaten enthalten. Tokens mit Scopes brauchen eine andere Basis-URL und funktionieren hier nicht.
4. Unter `https://n8n.localhost:8443` das Credential `jira` öffnen, E-Mail und API-Token eintragen und speichern. Domain und erlaubten Host nicht ändern.

Der Token steht nur in n8n, nie im Repo oder in `.env`. `docker compose --profile tools down -v` löscht ihn. Ändert sich die Site, müssen im Credential auch Domain und erlaubter Host angepasst werden.
