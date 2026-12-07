# Feldzuordnung zammad

Gelesen wird `GET /api/v1/tickets/<id>?expand=true` (Zustand, Priorität und Gruppe als Namen) und `GET /api/v1/ticket_articles/by_ticket/<id>`. Geschrieben wird mit `POST /api/v1/tickets`, `POST /api/v1/ticket_articles` und `PUT /api/v1/tickets/<id>` (Zammad-Doku: api/ticket, api/ticket/articles). Anmeldung: Header `Authorization: Token token=<Token>`.

| Kanonisch (`ticket`) | Zammad |
| --- | --- |
| `external_id` | `id` als Text (nicht `number`) |
| `subject` | `title` |
| `description` | Text des ersten Artikels, ohne Artikel leer |
| `comments` | alle weiteren Artikel: `author` = `created_by_id` (Nutzer-ID statt E-Mail, Datensparsamkeit), `text` = `body`, `created_at` in UTC |
| `urgency` lesen | `1 low` → `low`, `2 normal` → `normal`, `3 high` → `high` |
| `urgency` schreiben | umgekehrt; ohne Angabe `2 normal` |
| `status` lesen | `new` → `open`; `open` → `in_progress`; `pending reminder`, `pending close` → `waiting`; `closed`, `merged` → `closed` |
| `status` schreiben | `open` → `new`, `in_progress` → `open`, `closed` → `closed`; `waiting` nicht (Zammad verlangt dafür eine Wiedervorlagezeit) |
| `assignee` | `owner_id` als Text; `1` ist der Systemnutzer „-“ und heißt: niemand (`null`) |
| `category`, `contact_id` | nicht übertragen, beim Lesen `null` |

- Beim Anlegen wird `description` der erste Artikel (Typ `note`, nicht intern). Ist sie leer, steht dort der Betreff.
- Kommentare legt die Pipeline als interne Notiz an (`type: note`, `internal: true`), damit nichts ungeprüft beim Kunden landet.
- Artikel aus E-Mails sind oft HTML. Die Pipeline gibt den Text unverändert weiter.
- Unbekannte Prioritäten und Zustände werden nicht geraten: Das Feld fehlt dann, und der Connector lehnt die Antwort ab.
