# Feldzuordnung imap

Die Zuordnung macht `mail-bridge` (`mailbridge/mail_bridge/parse.py`). Die Pipeline reicht die Antwort durch.

| Kanonisch (`message`) | IMAP |
| --- | --- |
| `external_id` | `<INTERNALDATE in ms>-<i oder r>-<UIDVALIDITY>-<UID>` |
| `status` | `received`; nach dem Senden `sent`, nach einem Entwurf `draft` |
| `sender` | Adresse aus `From`, ohne Anzeigename |
| `recipients`, `cc` | Adressen aus `To` und `Cc` |
| `subject` | `Subject`, RFC 2047 dekodiert, auf eine Zeile gebracht |
| `text` | erster Teil `text/plain`, sonst `text/html` als Text; im angegebenen Zeichensatz dekodiert |
| `created_at` | `INTERNALDATE` (Ankunft im Postfach) |
| `thread_id` | Hash der ersten Message-ID aus `References`, sonst aus `In-Reply-To`, sonst der eigenen |
| `in_reply_to` | `null` |
| `bulk` | `List-Unsubscribe` vorhanden oder `Precedence` ist `bulk`, `list`, `junk` |
| `authenticated` | immer `false`: Der Adapter weiß nicht, welcher Server des Anbieters welches Prüfergebnis geschrieben hat. Für Absender über IMAP gilt deshalb höchstens „Nur Öffentliches“ (Entscheidung 0063). |
| `labels` | Name des Rechnungsordners, wenn die Mail dort liegt; sonst leer |
| `attachments[].name`, `.media_type`, `.size` | Dateiname, Inhaltstyp und Größe der dekodierten Anhänge |
| `attachments[].sha256` | SHA-256 des dekodierten Anhangs |
| `attachments[].content` | bei `message.get` Base64 bis 5 MB, sonst und in Listen `null` |

Beim Anlegen und Senden:
- `recipients`, `cc`, `subject`, `text` werden zu `To`, `Cc`, `Subject` und dem Text einer Mail (RFC 5322); `From` ist die angemeldete Adresse.
- `in_reply_to` ist die ID einer Mail des Postfachs. Die Antwort bekommt deren Message-ID in `In-Reply-To`. `References` ist der Verlauf der Mail plus ihre Message-ID, höchstens 20 Einträge.
- Die Antwort der Pipeline ist die Mail, wie sie gesendet oder als Entwurf angelegt wurde. Ihre ID ist `m` mit einem Hash ihrer Message-ID; `in_reply_to` ist die beantwortete ID.
