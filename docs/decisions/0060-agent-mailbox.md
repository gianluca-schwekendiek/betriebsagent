# 0060 Postfach des Agenten: echte Mails, Entwürfe, Senden nach Freigabe

Datum: 09.12.2026 · Status: angenommen · ergänzt 0037 und 0055 · Ausnahme von der Phase-1-Regel in CLAUDE.md

**Kontext:** Du willst Gmail und später weitere Anbieter anschließen. Die Mails des Postfachs sollen im Wissen stehen, der Agent soll selbst Mails schreiben, und es soll einen Menüpunkt „Mail“ geben. Bisher gab es nur das Mock-Postfach: Es lieferte Anhänge an den Rechnungseingang, und die Freigabe `draft_query` legte dort Entwürfe an, ohne zu senden. Phase 1 erlaubte nur Testdaten und Mock-Systeme, echte Programme laut 0055 nur mit Testkonten.

**Entscheidung (Dialoge vom 09.12.2026):**
- **Ausnahme für ein Postfach:**
  - Echte Daten verarbeitet die App nur aus dem Gmail-Postfach des Agenten, das du für softtesting angelegt hast. Es ist ein Firmenpostfach des Agenten, kein persönliches.
  - Alles andere bleibt bei Testdaten und Mocks.
  - Inhalte dieses Postfachs kommen nie in Code, Tests, Seeds, Logs oder die CI; die CI nutzt nur Mocks.
- **Anbieter:**
  - Gmail kommt zuerst, mit dem Gmail-Node von n8n und der Zugangsart `gmailOAuth2`. Ihr Scope `https://mail.google.com/` gibt vollen Zugriff; die Pipelines nutzen nur Lesen, Senden und Antworten. Die Option „Append n8n attribution“ ist in jeder Pipeline aus.
  - Danach kommt IMAP/SMTP mit einer eigenen kurzen Stufe A. Microsoft vorerst nicht.
- **Senden nur nach Freigabe:**
  - Die neue Freigabe `send_mail` sendet eine Mail an eine oder mehrere Empfänger, auch mit CC und als Antwort im selben Verlauf.
  - Empfänger, CC, Betreff und Text sind vor dem Freigeben änderbar.
  - Freigeben darf `management`.
  - Ein Entwurf liegt bis zur Freigabe nur in der App; im Postfach entsteht er nicht. Auch ein Entwurf im Postfach wäre eine Schreibaktion nach außen.
- **Entwürfe:**
  - Automatisch zu jeder neuen Mail, die laut Agent eine Antwort braucht, und auf Wunsch im Chat und auf der Mail-Seite.
  - Übersprungen werden: Mails des eigenen Absenders, `no-reply`-Absender, Mails mit `List-Unsubscribe` und Mails, sobald das Tageslimit für Kosten erreicht ist.
- **Wissen:** Mails kommen ab dem Anschluss ins Wissen, nur ihr Text. Sichtbar sind sie für alle Mitarbeitenden (Rollen employee, accounting, management; Bereiche support, finance).
- **Rechnungseingang:** Aus Gmail liest er nur Mails mit dem Label „Rechnungen“.
- **Tests:** Solange `mail_system=gmail` gilt, laufen lokal keine E2E- und Neustart-Tests, denn sie würden echte Mails senden.
- **Reihenfolge:** M1 Unterbau mit Mocks, M2 Wissen, M3 Seite „Mail“, M4 Gmail, M5 IMAP/SMTP; je ein PR.

**Alternativen:**
- Nur ein Testpostfach (keine Regeländerung).
- Mails nur für den Besitzer sichtbar.
- Gmail mit eigenen, engeren Scopes über `httpRequest`.
- Entwürfe nur auf Wunsch.

**Folgen:**
- Mail-Inhalte liegen in n8n-Ausführungen 7 Tage, in Backups bis 3 Monate (0043) und gehen zur Verarbeitung an Bedrock in der EU. Sie enthalten Daten von Absendern, die der App nicht bekannt sind.
- Mails können Anweisungen enthalten. Sie gelten als Daten (0048); jede Mail nach außen braucht eine Freigabe.
- Der volle Scope erlaubt auch Löschen. Ein Angriff auf n8n hätte vollen Zugriff auf das Postfach.

**Nachtrag M2 (09.12.2026, per Dialog):**
- Das Wissen hat je eingerichtetem Postfach eine Quelle (`mails`, `mails_gmail`). Sie enthält nur empfangene Mails, Anhänge nur mit Namen.
- Datenschutz je Absender als eigener PR:
  - Export und Löschung erfassen die Vorgänge aus dem Postfach samt Freigaben und die Mails im Wissen.
  - Das Wissen schließt gelöschte Absender künftig aus und speichert dafür nur einen HMAC der Adresse.
  - In Gmail selbst löschst du; die App schreibt dort nichts ohne Freigabe.
- Die Löschfrist `mails` löscht erledigte Vorgänge der Aufgabe `mail` nach N Tagen, anfangs aus.

**Umsetzung des Datenschutzes (09.12.2026, eigener PR nach M2):**
- `workflows.mail_cases` hält den Absender jedes Mail-Vorgangs.
- `export-person --email` liefert zusätzlich den Abschnitt `mailbox`, auch ohne Konto. Er enthält die Vorgänge aus dem Postfach mit Mail von dieser Adresse (Antworten und Rechnungen), ihre Freigaben und die Mails im Wissen.
- `delete-person --email` legt dafür einen eigenen Löschauftrag an. Der Auftrag hält die Adresse in Kleinbuchstaben, bis er fertig ist; danach steht in der Zeile keine Adresse mehr. Eine laufende Ausführung blockiert den Auftrag wie bei Konten, offene Freigaben werden zurückgezogen.
- Nach dem Löschen merkt sich das Wissen nur den HMAC der Adresse (`knowledge.mail_exclusions`, Schlüssel wie bei Anrufern, 0038). Der nächste Abgleich entfernt die Mails dieses Absenders und nimmt sie nie wieder auf, auch über die CLI.
- Die Löschfrist `mails` (Einstellungsseite und `set-retention --type mails`) löscht erledigte Vorgänge der Aufgabe `mail`, unabhängig von der Frist der übrigen Vorgänge.
- Migration 0029.

**Nachtrag M3 (09.12.2026, per Dialog):**
- **Seite „Mail“** im Menü für alle Angemeldeten:
  - Posteingang aus dem Wissen mit Verlauf; die Mail-Quelle schreibt dafür die Zeile „Verlauf …“ in den Text.
  - Offene Entwürfe mit Freigeben, Ändern und Ablehnen, dazu die gesendeten Mails.
- **Drei Wege zu einer Mail; gesendet wird immer erst nach der Freigabe durch `management`:**
  - „Antwort entwerfen“ legt einen Vorgang der Aufgabe `mail` an, auch für eine Mail, die der Agent ohne Antwort ließ.
  - Das Formular „Neue Mail“ erzeugt die Freigabe direkt, ohne Modell. Der Vorgang wartet sofort und wird nie dem Agenten übergeben (`create_proposal`).
  - „Von der KI schreiben lassen“ legt einen Vorgang mit „Auftrag: Schreibe eine neue Mail.“ an.
- **Mailvorlagen:**
  - Sie sind Wissensartikel der Art `mail_template` (Spalte `kind`, Migration 0030) und werden bearbeitet wie Artikel.
  - Im Wissen tragen sie den Titel „Mailvorlage: …“. Der Agent sucht sie, füllt Platzhalter in geschweiften Klammern und nennt die Vorlage in der Begründung.
  - Im Formular füllt eine gewählte Vorlage Betreff und Text vor.
