# 0037 Eingangsrechnungen

Datum: 03.12.2026 · Status: angenommen (Stufe A von M6) · Meilenstein 6 · ergänzt 0021, 0026, 0030 und 0036

**Kontext:** M6 bringt den zweiten Workflow des Plans: Eingangsrechnungen vom Postfach oder Upload bis zur Buchung im Mock. Freigabe und Ausführung kannten bisher nur Tickets. Das kanonische Datenmodell hatte kein Objekt für E-Mails, eine echte Postfach-Domain gibt es noch nicht. Du hast am 03.12.2026 die Stufe A freigegeben, mit Mock-Postfach und neuem Objekt „Nachricht“.

**Entscheidung:**
- **Eingang:** Upload in der Web-UI (`POST /api/invoices`, die Datei als roher Body, Name im Header, kein Multipart) und das Mock-Postfach `mock-mail`. Eine Schleife in `api` liest es alle `MAILBOX_POLL_SECONDS` (Compose: 15 s) über `mock-mail/read`. Je Anhang im Format PDF oder XML entsteht ein Vorgang; der Text der Mail wird nie verarbeitet. Angenommen werden nur PDF und XML bis 5 MB, erkannt am Inhalt, nicht am Namen.
- **Prozess `INTAKE`** (`intake:<Vorgang>`), vier Schritte, jeder speichert sein Ergebnis vor dem Ende:
  1. Lesen in der Sandbox (0036): XRechnung als UBL oder CII aus dem XML, ZUGFeRD aus dem eingebetteten XML, sonst nur der Text des PDF. Ein DTD oder eine Entität führt zur Ablehnung.
  2. Nur bei einem PDF ohne XML liest das Modell die Felder aus dem Text: Aufgabe `invoice`, `BEDROCK_MODEL_INVOICE`, festes Ausgabeschema, keine Tools. Die Tageskostengrenze gilt. Die Werte sind in der Oberfläche als „von der KI gelesen, ungeprüft“ markiert.
  3. Prüfen im Code, weder im Modell noch in n8n: Pflichtangaben (vereinfacht nach § 14 UStG), Rechnung (Summen, Steuer, Positionen), Dublette (gleicher Lieferant und Nummer in der Buchhaltung, gleiche Datei, oder gleicher Lieferant und Nummer schon zur Buchung vorgeschlagen), Lieferant über die USt-ID im Mock-CRM, Bestellung im Mock-ERP mit Lieferant, Status und Toleranz `INVOICE_PO_TOLERANCE_PERCENT` (2 %).
  4. Vorschlag: `book_invoice`, wenn alles stimmt, sonst `draft_query` mit den Befunden. Gutschriften (auch ohne Typcode und laut Modell), negative Beträge, andere Währungen, unlesbare Dateien und fehlgeschlagene Extraktionen gehen an einen Menschen.
  Ein Fehler des Runners wird zweimal wiederholt; erst dann übernimmt ein Mensch (`file_sandbox_unavailable`). Als Dublette zählt dieselbe Datei nur, wenn sie zur Buchung vorgeschlagen oder gebucht ist. Werte, die eine Pipeline als ungültig ablehnt (etwa „PO 4007“), gelten als unbekannt, nicht als Ausfall. Beträge mit mehr als zwei Nachkommastellen und Rechnungsnummern über 50 Zeichen sind Befunde.
- **Aktionen** in Version 1, Bereich `finance`, entscheiden dürfen `accounting` und `management`:
  - `book_invoice` nach `mock-accounting`: bucht und legt das Original in einem Aufruf ab. Der SHA-256 der Datei gehört zur Aktion; weicht die Datei vor dem Senden ab oder gehört sie zu einem anderen Vorgang, wird nichts gesendet (`file_changed`, `file_of_other_case`). Änderbar ist nur das Sachkonto, aus `INVOICE_ACCOUNTS` (leer: 6815 Bürobedarf, 6800 Porto und Versand); der Server lehnt jede andere Änderung ab. Vorgeschlagen wird das Standardkonto des Lieferanten aus dem CRM.
  - `draft_query` nach `mock-mail`: ein Entwurf, nichts wird versendet. Der Text ist eine feste Vorlage ohne Modell; nur Betreff und Text sind änderbar, auch das prüft der Server. Empfänger ist die E-Mail-Adresse aus der Rechnung, sonst der Absender der Mail.
- **Zielsystem aus der Regel der Aktion:** Ticket-Aktionen schreiben weiter nur in `TICKET_SYSTEM`, Rechnungsaktionen in ihr festes System. Das Modell wählt kein System.
- **Ablehnung einer Buchung:** Es entsteht ein Folgevorgang (`uuid5(Vorgang, "query")`) mit dem Vorschlag `draft_query`; die Regel „eine Freigabe je Vorgang“ bleibt.
- **Kanonisches Objekt `message`** (Nachricht) als siebtes Objekt: Status `received` oder `draft`, Absender, Empfänger, Betreff, Text, Anhänge mit Inhalt als Base64. `document` bekommt `account`, `contact` bekommt `default_account`. Zum Buchen dienen `DocumentDraft` mit `FileUpload`, zum Anlegen des Entwurfs `MessageDraft`.
- **Tabellen in `workflows`:** `invoices` (Datei, SHA-256, Ergebnisse der Schritte, Schlüssel für die Dublette) und `mailbox_state` (Leseposition). Sichtbar sind Rechnungsvorgänge für den Bereich Finanzen.
- **Datenschutz:** Export je Person enthält die hochgeladenen Rechnungen mit dem, was gelesen und geprüft wurde, aber nicht die Datei selbst. Die Löschung je Person löscht ihre Rechnungsvorgänge mit der Datei, wie alle Vorgänge.

**Abweichung von der Stufe A (bei der Umsetzung):** Vorgänge aus dem Postfach gehören keiner Person und keinem Konto, sondern der festen ID `MAILBOX_USER`; die Oberfläche zeigt „Postfach des Agenten“. Geplant war ein technisches Konto ohne Anmeldung im Modul `auth`. So gibt es kein Konto, das missbraucht werden könnte, und `auth` bleibt unverändert.

**Alternativen:** nur Upload; Rückfrage nur als Text im Vorgang; Beleg ablegen als eigene Aktion mit zweiter Freigabe; Multipart-Upload mit `python-multipart`; `factur-x` oder `drafthorse` statt eigener Zuordnung; das ganze PDF an Bedrock; ein Mensch statt Folgevorgang nach einer Ablehnung.

**Folgen:**
- Mengen müssen beim Buchen ganze Zahlen sein (Mock); sonst wird die Rechnung als eine Position mit ihrem Nettobetrag gebucht.
- Ohne Fälligkeitsdatum gilt das Rechnungsdatum plus `INVOICE_PAYMENT_DAYS` (30).
- Kleinbetragsrechnungen werden wie volle Rechnungen geprüft. Ob ZUGFeRD-XML vor dem PDF-Text gilt, ist rechtlich nicht geprüft; der Workflow liest nur das XML.
- Die Aufbewahrungspflicht für Belege steht gegen die Löschung je Person; vor dem Echtbetrieb zu klären.
- Der Rückbau der Migration 0012 löscht alle Rechnungsvorgänge.
- Das Mock-Postfach übersteht das Zurücksetzen der Mocks (`seed-mocks` setzt nur die vier Schemas aus 0015 zurück): `api` merkt sich, bis zu welcher Nummer es gelesen hat, und Nummern dürfen sich deshalb nie wiederholen. Gefunden im E2E-Test am 03.12.2026. Leer wird es nur mit `docker compose --profile tools down -v`.
- Ein echtes Postfach braucht eine Domain und eine IMAP-/SMTP-Pipeline in n8n (Phase 2 oder später).

**Nachtrag (09.12.2026):** Das echte Postfach kommt mit 0060 als Gmail-Postfach des Agenten, ohne eigene Domain; IMAP/SMTP folgt später. Aus Gmail liest der Rechnungseingang nur Mails mit dem Label „Rechnungen“.

**Nachtrag (13.12.2026): Steuersätze, Positionen und Bestellwert**

Schritt 3 prüft zusätzlich, jeder Punkt ist ein Befund und führt wie bisher zur Rückfrage oder zur Übergabe:
- **Steuersatz** (`unusual_tax_rate`): Üblich sind 0, 7 und 19 %. Jeden anderen Satz, auch auf einer einzelnen Position, sieht sich ein Mensch an.
- **Mehrere Steuersätze** (`tax_mismatch`, `tax_not_verifiable`): Der erwartete Steuerbetrag ist je Satz die Summe der Netto-Positionen mal Satz, je Satz auf den Cent gerundet. Er darf um einen Cent je Satz über 0 % abweichen. Fehlen Netto oder Satz einer Position oder steht ein genannter Satz auf keiner Position, ist das ein eigener Befund. Bei genau einem Satz bleibt die bisherige Prüfung.
- **Positionen** (`line_mismatch`): Menge mal Einzelpreis ergibt den Nettobetrag der Position, auf einen Cent genau, wenn alle drei Werte bekannt sind.
- **Bestellung ohne Bestellwert** (`order_without_total`): Ohne Bestellwert über null gibt es keinen Vergleich, und der Vorgang sagt das.
- **Mehrere Rechnungen zu einer Bestellung** (`order_exceeded`): Andere Rechnungen zur selben Bestellung zählen mit ihrem Nettobetrag, wenn sie zur Buchung vorgeschlagen oder gebucht sind. Zusammen dürfen sie den Bestellwert höchstens um `INVOICE_PO_TOLERANCE_PERCENT` überschreiten. Abgelehnte, abgelaufene und nicht ausgeführte zählen nicht. Der Schritt `propose` vergleicht erneut, je Bestellung nacheinander, damit zwei gleichzeitige Rechnungen nicht beide durchkommen.
- **Bankverbindung:** Die Begründung des Buchungsvorschlags und die Seite des Vorgangs sagen, dass die Bankverbindung nicht geprüft ist. Die freigegebenen Werte, ihre Version und ihr Fingerabdruck bleiben gleich.

**Grenzen dieser Prüfungen:**
- Der Parser liest den Einzelpreis einer XRechnung ohne Preisbasis (`BaseQuantity`, `BasisQuantity`) und ohne Zu- und Abschläge der Position. Eine Rechnung mit „Preis je 100“ ist deshalb ein Befund; der Text der Rückfrage nennt Preisbasis und Rabatt als möglichen Grund.
- Verglichen wird nur mit den Rechnungsvorgängen des Agenten. Belege, die anders in die Buchhaltung kamen, und gelöschte Vorgänge zählen nicht.
- Teilrechnungen bleiben ein Befund (`amount_differs`), wie bisher.
