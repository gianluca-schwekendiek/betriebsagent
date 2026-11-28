# jira

Jira Cloud, nur Projekt `TEST` mit Testdaten. Neue Vorgänge haben den Typ `Aufgabe`.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `jira/read` | `ticket.get` | `id` (`TEST-<Nummer>`) |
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
3. Bei Atlassian einen API-Token **ohne Scopes** erstellen (höchstens 365 Tage gültig), am besten für ein eigenes Konto, das nur auf das Testprojekt zugreifen darf. Tokens mit Scopes brauchen eine andere Basis-URL und funktionieren hier nicht.
4. Unter `https://n8n.localhost:8443` das Credential `jira` öffnen, E-Mail und API-Token eintragen und speichern. Domain und erlaubten Host nicht ändern.

Der Token steht nur in n8n, nie im Repo oder in `.env`. `docker compose --profile tools down -v` löscht ihn. Ändert sich die Site, müssen im Credential auch Domain und erlaubter Host angepasst werden.
