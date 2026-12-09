# imap

Das Postfach des Agenten bei GMX, WEB.DE, IONOS oder STRATO über IMAP und SMTP (Entscheidungen 0060 und 0061): Mails lesen, Entwürfe anlegen, Mails senden und beantworten. Es gibt das Postfach nur angeschlossen: Die Vorlagen liegen unter `templates`.

Ein Admin wählt auf der Seite **Pipelines** den Anbieter und gibt Adresse und Passwort (oder App-Passwort) ein (`docs/IMAP.md`). In den Einstellungen wird `imap` dann unter **Postfach** wählbar.

n8n spricht nicht selbst IMAP: Die HTTP-Nodes rufen den Mail-Adapter `mail-bridge` (`mailbridge/`) im Netz `mail`. Adresse und Passwort liegen verschlüsselt in n8n (Zugangsart `httpBasicAuth`). n8n schickt sie nur an `mail-bridge`, und zwar mit jeder Anfrage; der Adapter speichert nichts.

| Pipeline | Objekt und Operation | Parameter | Aufruf an `mail-bridge` |
| --- | --- | --- | --- |
| `imap/read` | `message.get` | `id` (ID der Mail) | `GET /<Anbieter>/messages/<id>?folder=<Rechnungsordner>` |
| `imap/read` | `message.list` | optional `after` (ID der zuletzt gelesenen Mail), `limit` (1 bis 100, Standard 50) | `GET /<Anbieter>/messages?after=&limit=&since=<Anschluss>&folder=` |
| `imap/write` | `message.create` | `recipients`, `cc`, `subject`, `text`, optional `in_reply_to` | `POST /<Anbieter>/drafts?folder=` |
| `imap/write` | `message.send` | wie `create` | `POST /<Anbieter>/send?folder=` |

Antworten des Adapters: 200 mit `{"items": […]}` geht unverändert zurück, 400 wird `invalid_request`, 404 wird `not_found`, alles andere `upstream_error`.

## Was gelesen wird

- INBOX und der Ordner für Rechnungen. Sein Name kommt beim Anschließen aus `MAILBOX_INVOICE_LABEL` (Standard `Rechnungen`); auch `INBOX/Rechnungen` oder `INBOX.Rechnungen` gelten.
- Nur Mails ab dem Anschluss: Die Zeit des Verbindens steht beim Anschließen in der Pipeline (`since`).
- Der Adapter öffnet die Ordner nur lesend und holt Mails mit `BODY.PEEK`. Der Status „gelesen“ im Postfach ändert sich also nie.
- **IDs:** `<Ankunft in ms>-<i|r>-<UIDVALIDITY>-<UID>`, mit `i` für INBOX und `r` für den Rechnungsordner. Sie sind nach Zeit geordnet. Die Mails nach dem Lesezeiger findet der Adapter darum ohne die Mail des Zeigers; eine gelöschte oder verschobene Mail stört nicht.
- **Ordner als Label:** Eine Mail aus dem Rechnungsordner hat den Ordnernamen als Label. Liegt dieselbe Mail (gleiche Message-ID) in beiden Ordnern, zählt nur die Kopie im Rechnungsordner.
- **Volle Seiten:** Eine Seite ist nie kürzer als `limit`, solange es weitere Mails gibt. Das Wissen hört bei einer kurzen Seite auf und hielte den Rest sonst für gelöscht.
- `bulk` ist wahr bei `List-Unsubscribe` oder `Precedence: bulk`, `list` oder `junk`.

## Was geschrieben wird

- Nur Text (`text/plain`, UTF-8), keine Anhänge. Absender ist die angemeldete Adresse.
- Eine Antwort bekommt `In-Reply-To` und `References` der beantworteten Mail und bleibt so im Verlauf.
- Gesendet wird per SMTP. Danach legt der Adapter eine Kopie per `APPEND` in „Gesendet“ ab: in den Ordner mit `\Sent`, sonst in den bekannten Namen des Anbieters. Fehlt die Kopie, ist die Mail trotzdem gesendet; der Adapter schreibt eine Warnung ohne Inhalt ins Log.
- Ein Entwurf (`message.create`) kommt per `APPEND` mit `\Draft` in den Ordner „Entwürfe“. Gesendet wird er nicht.
- Ein Betreff mit Zeilenumbruch wird abgelehnt (`invalid_request`), bevor etwas gesendet wird.

## Verbindungstest

Die App liest beim Anschließen die Mail `0-i-0-0`. Diese ID gibt es nie. Der Adapter meldet sich dafür bei IMAP und SMTP an, öffnet INBOX und antwortet dann `not_found`; das zählt als bestanden. Ein falsches Passwort ergibt `upstream_error`, die Verbindung gilt dann als gestört. Fehlt der Rechnungsordner, steht im Log von `mail-bridge` eine Warnung; die Verbindung gilt trotzdem.

## Grenzen

- Anhänge haben Inhalt nur bis 5 MB. Größere haben nur Name, Größe und Prüfsumme.
- Eine Mail über 25 MB liest der Adapter nur bis zum Kopf. Ihr Text sagt das.
- Text über 200.000 Zeichen wird gekürzt.
- Ein Zeichensatz, den Python nicht kennt, ergibt Ersatzzeichen statt eines Fehlers.
- Nach `upstream_error` beim Senden ist der Ausgang unklar; ein Mensch prüft im Ordner „Gesendet“ (Entscheidung 0021).
- Jede Anfrage meldet sich neu beim Anbieter an. Der Abruf läuft jede Minute, das Wissen alle 5 Minuten und liest dabei alle Mails seit dem Anschluss.

Test-Server: Unter dem Anbieter `greenmail` erreicht der Adapter GreenMail, aber nur lokal und in der CI (`MAIL_BRIDGE_TEST_SERVER`). Auf dem Server ist das leer.
