# Postfach über IMAP und SMTP (GMX, WEB.DE, IONOS, STRATO)

Stand: 09.12.2026. „Du“ meint den Projektinhaber. Grundlage sind die Hilfeseiten der Anbieter (Links unten); Menünamen stehen wie dort.

- **Nur ein Testkonto in Phase 1:** Die Ausnahme „echte Daten“ gilt nur für das Gmail-Postfach des Agenten (Entscheidung 0060). Ein Postfach über IMAP ist ein Testkonto mit Testmails (Entscheidung 0055).
- **Wo das Passwort liegt:** Adresse und Passwort gibst du nur auf der Seite Pipelines ein, nie in den Chat, ins Repo oder in `.env`. Gespeichert werden sie nur verschlüsselt in n8n. Der Mail-Adapter `mail-bridge` bekommt sie mit jeder Anfrage und speichert nichts (Entscheidung 0061).
- **Keine Tests mit echtem Postfach:** Solange in den Einstellungen das Postfach `imap` gewählt ist, laufen lokal keine E2E- und Neustart-Tests. Sie würden Mails senden. Die Tests prüfen das selbst und brechen vor der ersten Anfrage ab.
- **Ungeprüft:** die genauen Beschriftungen in den Oberflächen der Anbieter.

## 1. Postfach vorbereiten

| Anbieter | IMAP einschalten | App-Passwort | Ordner „Gesendet“ laut Hilfe |
| --- | --- | --- | --- |
| GMX | ab Werk aus: **E-Mail-Einstellungen → POP3/IMAP** | nötig mit Zwei-Faktor-Authentifizierung: **Account → Login & Sicherheit → App-Passwörter** | `Gesendet` |
| WEB.DE | wie GMX, ab Werk aus | wie GMX | `SENT` |
| IONOS | nicht beschrieben, vermutlich an | nötig mit Zwei-Schritt-Verifizierung: **Webmail → Login & Sicherheit** | nicht beschrieben |
| STRATO | nicht beschrieben | das Passwort des Postfachs | `Sent Items` |

GMX und WEB.DE schalten IMAP nach langer Nichtnutzung wieder ab. Dann liest die App nichts mehr; du schaltest es wieder ein.

Server und Ports trägst du nirgends ein. Sie stehen fest im Adapter (`mailbridge/mail_bridge/providers.py`):

| Anbieter | IMAP | SMTP |
| --- | --- | --- |
| GMX | `imap.gmx.net:993` | `mail.gmx.net:465` |
| WEB.DE | `imap.web.de:993` | `smtp.web.de:465` |
| IONOS | `imap.ionos.de:993` | `smtp.ionos.de:465` |
| STRATO | `imap.strato.de:993` | `smtp.strato.de:465` |

## 2. Ordner und Filterregel für Rechnungen

Der Rechnungseingang nimmt aus dem Postfach nur Mails im Ordner **Rechnungen** (Einstellung `MAILBOX_INVOICE_LABEL`).

1. Lege den Ordner `Rechnungen` an. Als Unterordner des Posteingangs gilt er auch.
2. Lege eine Filterregel an, die Mails deiner Lieferanten in diesen Ordner verschiebt: bei GMX und WEB.DE **Filterregeln → Verschiebe in Ordner**, bei IONOS und STRATO im Webmail **Regeln** mit der Aktion „in Ordner ablegen“.

Die Regel muss beim Eingang greifen. Verschiebst du eine Mail erst, nachdem die App sie gelesen hat, wird sie keine Rechnung mehr; dann lädst du sie auf der Seite Rechnungen hoch.

Fehlt der Ordner, verbindet die App trotzdem. Im Log von `mail-bridge` steht dann „no folder for invoices yet“, und keine Mail wird eine Rechnung.

## 3. Postfach verbinden

1. Melde dich in der App als Admin an und öffne **Pipelines**.
2. Wähle unter **System anschließen** die Vorlage **Postfach über IMAP/SMTP**.
3. Wähle den **Anbieter** und gib die **E-Mail-Adresse** und das **Passwort oder App-Passwort** ein. Dann **Anschließen**.
4. Die App legt die Pipelines in n8n an. Der Adapter meldet sich dabei einmal bei IMAP und SMTP an. Danach steht dort „angeschlossen“.

Gelesen werden nur Mails, die ab diesem Zeitpunkt ankommen, aus dem Posteingang und dem Ordner `Rechnungen`.

## 4. Postfach umschalten

Unter **Einstellungen → Postfach** wählst du `imap`. Ab dann gilt:
- Neue Mails kommen auf die Seite **Mail** und ins Wissen (Quelle `mails_imap`).
- Der Agent schlägt Antworten vor; gesendet wird erst nach der Freigabe durch `management`.
- Was der Agent dabei nutzen darf, legt die Stufe des Absenders im Reiter **Kontakte** fest (Entscheidung 0063). Über IMAP gilt höchstens „Nur Öffentliches“: Die App kann die Absenderprüfung dieser Anbieter noch nicht auswerten.
- Eine gesendete Mail bekommt `In-Reply-To` und `References` und steht beim Empfänger im selben Verlauf. Eine Kopie liegt in deinem Ordner „Gesendet“.
- Der Status „gelesen“ deiner Mails ändert sich durch die App nie.

Zurück auf das Mock-Postfach geht es mit `mock-mail`.

## Trennen und neu verbinden

- **Pipelines → Trennen** nimmt die Pipelines vom Netz und leert Adresse und Passwort in n8n.
- Nach einem neuen Passwort verbindest du neu wie in Schritt 3. Die App liest dann ab dem neuen Anschluss.

## Fehlerbilder

| Meldung | Bedeutung | Was tun |
| --- | --- | --- |
| „Testabruf fehlgeschlagen“ | Anmeldung bei IMAP oder SMTP abgelehnt, oder IMAP ist aus | Schritt 1: IMAP einschalten, mit 2FA ein App-Passwort nehmen; dann Schritt 3 |
| Keine neuen Mails mehr | IMAP hat sich abgeschaltet oder das Passwort ist geändert | Schritt 1, dann Schritt 3 |
| Keine Rechnungen aus dem Postfach | Ordner fehlt oder die Filterregel greift nicht | Schritt 2 |
| Im Log von `mail-bridge`: „sent, but no copy in the sent folder“ | Mail gesendet, Kopie nicht abgelegt | Ordner „Gesendet“ prüfen; die Mail ist trotzdem draußen |

Der Adapter loggt je Anfrage nur Operation, Anbieter, Status, Zahl der Mails und Dauer. Adressen, Betreffs und Texte stehen dort nie.

## Datenschutz

- Mails dieses Postfachs liegen im Wissen, in Vorgängen und Freigaben, in n8n-Ausführungen 7 Tage und in Backups bis 3 Monate (Entscheidung 0060).
- Auskunft und Löschung je Absender: `export-person --email` und `delete-person --email` (CLAUDE.md), samt Kontakt-Eintrag der Adresse. Die Mails im Postfach selbst löschst du von Hand.

## Quellen

- GMX: https://hilfe.gmx.net/pop-imap/imap/imap-serverdaten.html, https://hilfe.gmx.net/pop-imap/einschalten.html, https://hilfe.gmx.net/sicherheit/2fa/anwendungsspezifisches-passwort.html, https://hilfe.gmx.net/email/filterregeln/aktionen.html
- WEB.DE: https://hilfe.web.de/pop-imap/imap/imap-serverdaten.html, https://hilfe.web.de/pop-imap/einschalten.html, https://hilfe.web.de/sicherheit/2fa/anwendungsspezifisches-passwort.html, https://hilfe.web.de/email/filterregeln/aktionen.html
- IONOS: https://www.ionos.de/hilfe/e-mail/allgemeine-themen/serverinformationen-fuer-imap-pop3-und-smtp/, https://www.ionos.com/help/email/using-webmail/email-activate-and-configure-two-step-verification/
- STRATO: https://www.strato.de/faq/article/74/So-lauten-die-STRATO-E-Mail-Server.html, https://www.strato.de/faq/mail/was-ist-imap-und-wie-kann-ich-es-nutzen/
