# gmail

Das Gmail-Postfach des Agenten (Entscheidung 0060): Mails lesen, Entwürfe anlegen, Mails senden und beantworten. Es gibt Gmail nur angeschlossen: Die Vorlagen liegen unter `templates`. Ein Admin verbindet sie auf der Seite **Pipelines** mit **Mit Google verbinden**; den OAuth-Client gibt vorher ein Mensch mit `google-key` ein (`docs/GMAIL.md`). In den Einstellungen wird Gmail dann unter **Postfach** wählbar.

| Pipeline | Objekt und Operation | Parameter | Aufrufe bei Gmail |
| --- | --- | --- | --- |
| `gmail/read` | `message.get` | `id` (ID der Mail) | `GET /gmail/v1/users/me/messages/<id>?format=full`, `GET …/labels`, je Anhang `GET …/messages/<id>/attachments/<Anhang>` |
| `gmail/read` | `message.list` | optional `after` (ID der zuletzt gelesenen Mail), `limit` (1 bis 100, Standard 50) | `GET …/labels`, `GET …/messages/<after>?format=minimal`, `GET …/messages?q=in:inbox after:<Sekunden>&maxResults=100` mit allen Seiten, je Mail `GET …/messages/<id>?format=full` |
| `gmail/write` | `message.create` | `recipients`, `cc`, `subject`, `text`, optional `in_reply_to` | `GET …/profile`, bei Antworten `GET …/messages/<in_reply_to>?format=metadata`, dann `POST …/drafts` |
| `gmail/write` | `message.send` | wie `create` | wie `create`, dann `POST …/messages/send` statt `…/drafts` |

Zugang: n8n-Zugangsart `gmailOAuth2`. n8n schickt das Token nur an `gmail.googleapis.com` (beim Mock nur an `mocks`) und erneuert es selbst, wenn Gmail mit 401 antwortet.

## Was gelesen wird

- Nur der Posteingang (`in:inbox`), nur Mails ab dem Anschluss: Die Zeit des Verbindens steht beim Anschließen in der Pipeline.
- Der Lesezeiger der App ist die ID der zuletzt gelesenen Mail. Die Pipeline sucht deren Empfangszeit und liefert die Mails danach, die ältesten zuerst.
- Gibt es die Mail des Lesezeigers nicht mehr (endgültig gelöscht), liest die Pipeline wieder ab dem Anschluss. Das Anlegen von Vorgängen ist idempotent, es entsteht nichts doppelt.
- Labels kommen mit ihren Namen, etwa `Rechnungen`. Der Rechnungseingang nimmt aus Gmail nur Mails mit diesem Label (`MAILBOX_INVOICE_LABEL`, Standard `Rechnungen`).
- `bulk` ist wahr bei `List-Unsubscribe` oder `Precedence: bulk`, `list` oder `junk`.

## Was geschrieben wird

- Nur Text (`text/plain`, UTF-8), keine Anhänge; der Betreff als RFC 2047, wenn er nicht nur ASCII enthält.
- Antworten gehen in den Verlauf der Mail (`threadId`) mit `In-Reply-To` und `References`.
- Ein Betreff mit Zeilenumbruch wird abgelehnt (`invalid_request`), bevor etwas gesendet wird.

## Grenzen

- Höchstens 50 Seiten zu 100 Mails seit dem Lesezeiger; Gmail listet die neuesten zuerst.
- Text aus `text/html` wird nur grob von Tags befreit. Ein anderer Zeichensatz als UTF-8 wird nicht umgewandelt.
- `sha256` der Anhänge ist leer: Gmail liefert keine Prüfsumme, die App bildet ihre eigene.
- Nach `upstream_error` beim Senden ist der Ausgang unklar; ein Mensch prüft im Ordner „Gesendet“ (Entscheidung 0021).

Mock: `http://mocks:8100/gmail` (nur für Tests). Die Anmeldung beim Mock nimmt einen festen Test-Client und gibt den Code `mock-code`; das Token ist das der Mock-Systeme. Mails von außen liefert der Test über `POST /gmail/test/deliver`.

Ungeprüft gegen ein echtes Gmail:
- ob `after:` mit Sekunden die Grenze einschließt (die Pipeline sucht deshalb ab einer Sekunde vorher und filtert genau);
- ob Gmail für eine unbekannte ID 404 oder 400 meldet (beides gilt als `not_found`).
