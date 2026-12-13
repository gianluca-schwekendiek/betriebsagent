# Feldzuordnung mock-mail

| Kanonisch (`message`) | Mock-Postfach |
| --- | --- |
| `external_id` | `message_no` |
| `status` | `received` im Ordner `inbox`, `draft` im Ordner `drafts`, `sent` im Ordner `sent` |
| `sender`, `recipients`, `cc`, `subject`, `in_reply_to`, `bulk`, `authenticated`, `labels` | gleiche Namen; `authenticated` setzt nur die Test-Hilfe `/mail/inbox` (Entscheidung 0063) |
| `thread_id` | `thread_no` (Nummer der ersten Nachricht des Verlaufs) |
| `text`, `created_at` | `body`, `created_at` |
| `attachments[].name`, `.media_type`, `.size`, `.sha256` | `file_name`, `media_type`, `size`, `sha256` |
| `attachments[].content` | `content` (Base64), in Listen `null` |

Beim Anlegen und Senden: `recipients`, `cc`, `subject`, `text`, `in_reply_to` werden zu `recipients`, `cc`, `subject`, `body`, `in_reply_to`; `create` schreibt nach `/mail/drafts`, `send` nach `/mail/sent`.
