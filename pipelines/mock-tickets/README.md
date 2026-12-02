# mock-tickets

Mock-Ticketsystem, fiktive Daten. Lesen und schreiben.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-tickets/read` | `ticket.get` | `id` |
| `mock-tickets/write` | `ticket.create` | `subject`, optional `description`, `category`, `urgency`, `contact_id` |
| `mock-tickets/write` | `ticket.comment` | `id`, `text` |
| `mock-tickets/write` | `ticket.update` | `id` und mindestens `status` oder `assignee` (`null` hebt die Zuweisung auf) |

- Schreiben ist nicht idempotent: Wer `create` wiederholt, legt ein zweites Ticket an.
- Wer schreiben darf, entscheidet nicht die Pipeline, sondern der Core: Jede Schreibaktion braucht eine Freigabe (`approvals`).

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/tickets`.
