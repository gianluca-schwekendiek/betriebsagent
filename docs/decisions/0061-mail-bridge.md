# 0061 Mail-Adapter für IMAP und SMTP

Datum: 09.12.2026 · Status: angenommen · ergänzt 0060 (M5) · Abweichung von der Regel „Zugangsdaten zu Fremdsystemen bleiben in n8n“ in CLAUDE.md

**Kontext:** Nach Gmail (0060) soll der Agent Postfächer bei GMX, WEB.DE, IONOS und STRATO nutzen. Microsoft bleibt vorerst draußen. Die Pipelines eines Postfachs sind Webhooks:
- **Lesen:** `message.list` ab der ID der zuletzt gelesenen Mail und `message.get`.
- **Schreiben:** `message.send` nach Freigabe, auch als Antwort im selben Verlauf, und `message.create` für Entwürfe.

Fakten aus dem Quellcode von n8n 2.49.8, gelesen im gepinnten Image:
- IMAP gibt es nur als Trigger (`emailReadImap`). Er hält eine Dauerverbindung, setzt ohne Änderung `\Seen` und merkt sich die letzte UID in den Static Data des Workflows. UIDVALIDITY beachtet er nicht. Kein Node liest IMAP auf Abruf.
- Der SMTP-Node `emailSend` (2.1) kennt keine eigenen Header. `In-Reply-To` und `References` sind also nicht setzbar. Er legt keine Kopie in „Gesendet“ und keinen Entwurf an.
- Die Zugangsarten `imap` und `smtp` arbeiten nur mit Passwort.

Mit den Bord-Nodes ginge eine Antwort im Verlauf, wie 0060 sie verlangt, also nicht.

**Entscheidung (Dialog vom 09.12.2026):**
- **Mail-Adapter `mail-bridge`:**
  - Ein eigener kleiner Dienst (`mailbridge/`) spricht IMAP und SMTP. Er nutzt nur die Standardbibliothek (`imaplib`, `smtplib`, `email`) und FastAPI aus dem Lockfile; es gibt keine neue Abhängigkeit.
  - n8n ruft ihn mit `httpRequest` und der Zugangsart `httpBasicAuth` auf. Es kommt kein neuer n8n-Node dazu.
- **Abweichung von CLAUDE.md:** Adresse und Passwort liegen verschlüsselt in n8n. Mit jeder Anfrage gehen sie aber an den Adapter, der sie nur für diese Anfrage im Speicher hält.
- **Speicher und Logs:** Der Adapter speichert nichts, hat kein Volume und keine Datenbank. Er loggt nur Operation, Anbieter, Status, Zahl der Mails und Dauer. Fehlertexte der Mailserver bildet er auf feste Codes ab, weil sie den Nutzernamen enthalten können.
- **Netz:** Ein eigenes Netz `mail` verbindet nur `n8n`, `mail-bridge` und in Tests `greenmail`. Der SSRF-Schutz von n8n erlaubt den Host `mail-bridge`.
- **Vier feste Anbieter:**
  - Hosts und Ports stehen fest im Adapter, mit TLS und geprüftem Zertifikat:

    | Anbieter | IMAP | SMTP |
    | --- | --- | --- |
    | GMX | `imap.gmx.net:993` | `mail.gmx.net:465` |
    | WEB.DE | `imap.web.de:993` | `smtp.web.de:465` |
    | IONOS | `imap.ionos.de:993` | `smtp.ionos.de:465` |
    | STRATO | `imap.strato.de:993` | `smtp.strato.de:465` |

  - Auf der Seite Pipelines wählt ein Admin den Anbieter aus einer Liste; einen Host kann man nicht eingeben.
  - Den Test-Server GreenMail kennt der Adapter nur über `MAIL_BRIDGE_TEST_SERVER`, und `compose.prod.yml` leert diese Variable.
- **Lesen:**
  - Gelesen werden INBOX und der Ordner für Rechnungen, nur Mails ab dem Anschluss.
  - Der Adapter öffnet die Ordner nur lesend (`EXAMINE`) und holt die Mails mit `BODY.PEEK`. So ändert sich der Gelesen-Status im Postfach nie.
  - Die ID hat die Form `<Ankunft in ms>-<i|r>-<UIDVALIDITY>-<UID>`. Die nächsten Mails findet der Adapter also ohne die Mail des Lesezeigers.
  - Eine Seite ist nie kürzer als verlangt, solange es weitere Mails gibt. Sonst hielte das Wissen den Rest für gelöscht.
- **Rechnungen über einen Ordner:** Der Ordner mit dem Namen aus `MAILBOX_INVOICE_LABEL` (Standard `Rechnungen`) ersetzt das Gmail-Label. Er wird zum Label der Mail, und `imap` gehört zu den Postfächern mit Labels. Liegt eine Mail in beiden Ordnern, zählt sie einmal, als Rechnung.
- **Senden:**
  - Der Adapter sendet per SMTP mit `In-Reply-To` und `References`.
  - Danach legt er eine Kopie per `APPEND` in „Gesendet“ ab: in den Ordner mit `\Sent`, sonst in die bekannten Namen. Laut Hilfeseiten legt keiner der vier Anbieter selbst eine Kopie ab.
  - Ein Entwurf (`draft_query`) kommt per `APPEND` mit `\Draft` in den Ordner „Entwürfe“.
- **Tests mit GreenMail:** `greenmail/standalone` 2.1.17 (Apache-2.0, amd64 und arm64), gepinnt mit Digest, läuft nur lokal und in der CI. Auf dem Server ist er durch ein Profil ausgeschlossen.

**Alternativen:**
- **Eigener n8n-Node:** Die Zugangsdaten blieben strikt in n8n. Dafür bräuchte es ein eigenes n8n-Image statt des gepinnten und JS-Code mit npm-Abhängigkeiten (imapflow, nodemailer) im n8n-Prozess, gepflegt bei jedem Update.
- **Nur Bord-Nodes:** IMAP-Trigger, dazu eine Data Table in n8n als Speicher und Send Email. Das hätte keinen Verlauf, keine Kopie in „Gesendet“ und keinen Entwurf gebracht, dafür eine zweite Kopie aller Mails in n8n.
- **IMAP-Trigger mit Push in die App:** Er hätte dieselben Lücken beim Senden, dazu eine neue Eingangsroute und eine Tabelle.
- **Test-Server:**
  - Dovecot kann SMTP nicht selbst zustellen.
  - Ein eigener Mock hätte `aiosmtpd` gebraucht und einen selbst geschriebenen IMAP-Teil.
  - Mailpit hat kein IMAP.
- **Freier Host:** Ein frei eingegebener Server neben den vier Anbietern hätte einen SSRF-Weg und mehr Fehlerbilder gebracht.

**Folgen:**
- Die Ausnahme von der Regel „nur Testdaten“ (0060) gilt nur für das Gmail-Postfach des Agenten. Ein Postfach über IMAP ist in Phase 1 ein Testkonto mit Testmails (0055).
- Ein Angreifer mit Zugriff auf n8n oder auf das Netz `mail` könnte Postfächer der vier Anbieter mit bekannten Zugangsdaten nutzen; ein beliebiges Ziel erreicht er über den Adapter nicht. Ein Angriff auf den Adapter selbst sieht die Passwörter der laufenden Anfragen.
- Jede Anfrage meldet sich neu an: der Abruf jede Minute, das Wissen alle 5 Minuten. Das Wissen liest dabei alle Mails seit dem Anschluss. Ob ein Anbieter das bremst, ist ungeprüft. Ein Cache oder ein Zeitfenster folgt bei Bedarf.
- Eine Mail, die erst nach dem Lesen in den Rechnungsordner verschoben wird, wird keine Rechnung; dafür bleibt der Upload.
- Das Image `mail-bridge` kommt zu den Server-Images; der erste Deploy zieht es neu.

**Nachtrag (13.12.2026):** Der Adapter liest Mails in Gruppen von höchstens 5 MB und eine Seite der Liste bis höchstens 30 MB, immer mindestens eine Mail. Eine Seite kann deshalb kürzer sein als verlangt; erst eine leere beendet die Liste.
