# Feldzuordnung mock-mail

| Kanonisch (`message`) | Mock-Postfach |
| --- | --- |
| `external_id` | `message_no` |
| `status` | `received` im Ordner `inbox`, `draft` im Ordner `drafts` |
| `sender`, `recipient`, `subject` | gleiche Namen |
| `text`, `created_at` | `body`, `created_at` |
| `attachments[].name`, `.media_type`, `.size`, `.sha256` | `file_name`, `media_type`, `size`, `sha256` |
| `attachments[].content` | `content` (Base64), in Listen `null` |

Beim Anlegen: `recipient`, `subject`, `text` werden zu `recipient`, `subject`, `body`.
