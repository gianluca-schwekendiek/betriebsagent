# Feldzuordnung mock-tickets

| Kanonisch (`ticket`) | Mock-Tickets |
| --- | --- |
| `external_id` | `ticket_no` |
| `subject`, `description` | `title`, `body` |
| `category` | `topic` |
| `urgency`, `status` | `priority`, `state` (gleiche Werte) |
| `contact_id`, `assignee` | `contact_no`, `assignee` |
| `comments[].author`, `.text`, `.created_at` | `author`, `body`, `created_at` |

Beim Schreiben gilt dieselbe Zuordnung umgekehrt. Kommentare haben immer den Autor `betriebs-agent`. Nicht übernommen: `created_at` und `updated_at` des Tickets.
