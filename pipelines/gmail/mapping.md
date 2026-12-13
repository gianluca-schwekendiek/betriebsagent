# Feldzuordnung gmail

| Kanonisch (`message`) | Gmail (Message, `format=full`) |
| --- | --- |
| `external_id`, `thread_id` | `id`, `threadId` |
| `status` | Label `DRAFT` → `draft`, Label `SENT` → `sent`, sonst `received` |
| `sender` | Adresse aus dem Kopf `From` |
| `recipients`, `cc` | Adressen aus `To` und `Cc` |
| `subject` | Kopf `Subject` |
| `text` | erster Teil `text/plain` ohne Dateinamen, sonst `text/html` ohne Tags |
| `created_at` | `internalDate` (Millisekunden) |
| `in_reply_to` | `null` (Gmail kennt nur die Message-ID der anderen Mail) |
| `bulk` | Kopf `List-Unsubscribe` vorhanden oder `Precedence` ist `bulk`, `list`, `junk` |
| `authenticated` | Der oberste Kopf `Authentication-Results` stammt von `mx.google.com` und meldet `dmarc=pass` mit `header.from` gleich der Domain des Absenders; Kommentare in Klammern und Text in Anführungszeichen zählen nicht (Entscheidung 0063). Ungeprüft: an einer echten Mail. |
| `labels` | Namen der `labelIds` aus `GET …/labels` |
| `attachments[].name`, `.media_type`, `.size` | `filename`, `mimeType`, `body.size` der Teile mit `attachmentId` |
| `attachments[].sha256` | leer |
| `attachments[].content` | bei `message.get` Base64 aus `…/attachments/<id>`, in Listen `null` |

Beim Anlegen und Senden:
- `recipients`, `cc`, `subject`, `text` werden zu den Köpfen `To`, `Cc`, `Subject` und dem Text einer Mail im Format RFC 2822, als `raw` in Base64url.
- `in_reply_to` ist die ID einer Mail des Postfachs: Die Antwort bekommt deren `threadId` und ihre Message-ID in `In-Reply-To` und `References`.
- Die Antwort der Pipeline ist die Mail, wie sie gesendet oder als Entwurf angelegt wurde; `sender` ist die Adresse des Postfachs aus `GET …/profile`.
