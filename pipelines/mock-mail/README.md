# mock-mail

Mock-Postfach des Agenten, fiktive Daten (Entscheidungen 0037 und 0060). Eingang mit Anhängen; Entwürfe werden nur angelegt. „Senden“ legt die Mail im Ordner `sent` ab, nach außen geht nichts. Anders als die übrigen Mocks behält es seine Nachrichten beim Neustart, damit sich Nummern nie wiederholen. Für Tests liefert `POST /mail/inbox` eine Nachricht von außen ein, auch als Antwort (`in_reply_to`) oder Massenmail (`bulk`); das ist keine Pipeline.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-mail/read` | `message.list` | `after` (Nummer, optional), `limit` (1 bis 100, optional); nur der Eingang, ohne Inhalte der Anhänge |
| `mock-mail/read` | `message.get` | `id`; mit den Inhalten der Anhänge (Base64) |
| `mock-mail/write` | `message.create` | `recipients`, `cc` (optional), `subject`, `text`, `in_reply_to` (optional); legt einen Entwurf an |
| `mock-mail/write` | `message.send` | wie `message.create`; legt die Mail in `sent` ab, mit `in_reply_to` im selben Verlauf |

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/mail`.
