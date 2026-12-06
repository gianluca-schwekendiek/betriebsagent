# 0034 Betriebseinstellungen über die Oberfläche

Datum: 02.12.2026 · Status: angenommen, umgesetzt nach Meilenstein 9 (S1, Entscheidung 0046) · ergänzt 0030 und 0032

**Kontext:** Betriebswerte wie das Ticketsystem, die Zuständigen und die Tagesgrenze stehen heute in `.env`. `api` liest sie einmal beim Start (`Settings`, eingefroren). Wer sie ändern will, braucht Zugriff auf den Server und einen Neustart. Du willst sie als Admin in der Oberfläche einstellen können.

**Entscheidung (Variante A, von dir am 02.12.2026 gewählt):**
- Eine Seite „Einstellungen“ für eine neue Rolle `admin`.
- Freigegebene Werte liegen in der Datenbank, mit Verlauf: wer, wann, alter und neuer Wert. Geprüft wird nach denselben Regeln wie beim Start.
- Änderungen wirken ohne Neustart. `.env` liefert den Startwert; „Zurücksetzen“ führt zu ihm zurück.
- Kandidaten: `TICKET_SYSTEM`, `TICKET_ASSIGNEES`, `AGENT_DAILY_COST_LIMIT_USD`, die Verlaufsgrenzen des Chats und die Löschfrist (heute per CLI).
- Nie in der Oberfläche: Secrets (Bedrock-Schlüssel, Slack- und Jira-Tokens).
- Vorerst nicht in der Oberfläche: Werte, die nur beim Start greifen oder Grundregeln sichern: `APP_ENV`, `JIRA_SITE_URL`, Region und erlaubte Modelle.

**Offen für die Stufe A von Meilenstein 9:**
- Neues Modul `settings` für die Tabelle. Die Modulliste in `CLAUDE.md` ändert sich damit; die Alternative wäre `auth`.
- Vergabe der Rolle `admin`, voraussichtlich per CLI.
- Ob `AGENT_MODEL_MODE` nur angezeigt wird. Empfehlung: ja, denn ein Wechsel auf `bedrock` kostet Geld, und die EU-Prüfung läuft heute beim Start.
- Schutz gegen E2E-Tests, während `TICKET_SYSTEM=jira` gilt.
- Export und Löschung je Person für den Verlauf der Einstellungen.

**Alternativen:** B, Werte in der Datenbank, wirksam erst nach einem Neustart (zeitweise gilt ein anderer Wert, als die Oberfläche zeigt); C, nur lesende Seite, die die Zeilen für `.env` erzeugt.

**Folgen:** Bis Meilenstein 9 bleiben die Werte in `.env`, und nach einer Änderung muss `api` neu starten.
