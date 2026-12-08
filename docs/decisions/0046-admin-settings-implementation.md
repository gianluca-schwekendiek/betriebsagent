# 0046 Betriebseinstellungen: Umsetzung

Datum: 06.12.2026 · Status: angenommen · nach Meilenstein 9 (S1) · ergänzt 0034 · Löschfrist des Verlaufs durch 0049

**Kontext:** 0034 legt fest, dass ein Admin Betriebswerte in der Oberfläche ändern kann, mit Verlauf und ohne Neustart. Offen waren das Modul, die Vergabe der Rolle, der Schutz der E2E-Tests und die Löschung je Person. Die Stufe A hast du am 05.12.2026 freigegeben (Variante V1, Name `config`, dazu die Änderung bestehender Funktionen).

**Entscheidung:**
- **Modul `config`:**
  - Ein neues Backend-Modul besitzt zwei Tabellen: `config.entries` für die geänderten Werte und `config.changes` für den Verlauf. In den Verlauf wird nur angefügt.
  - Der Name ist `config` und nicht `settings`, damit er sich nicht mit `core/settings.py` verwechseln lässt.
- **Werte:**
  - Änderbar sind `TICKET_SYSTEM`, `TICKET_ASSIGNEES`, `AGENT_DAILY_COST_LIMIT_USD`, `CHAT_HISTORY_MESSAGES`, `CHAT_HISTORY_CHARS` und die Löschfrist. Seit dem 08.12.2026 dazu `TICKET_ASSIGNEES_JIRA` und `TICKET_ASSIGNEES_ZAMMAD` (eine Liste je Ticketsystem, Nachtrag in 0030).
  - Die Löschfrist bleibt in `privacy.retention_rules`; ihr Verlauf steht ebenfalls in `config.changes`.
  - Nur angezeigt werden der Modellmodus, die Region und das Modell je Aufgabe.
- **Prüfung:** Ein Wert wird nach denselben Regeln geprüft wie beim Start. Das Modul `config` nutzt dafür die Prüfungen der Module, denen der Wert gehört (`approvals`, `agent`), über deren Interface.
- **Wirkung ohne Neustart:**
  - `api` verdrahtet eine Funktion `CurrentSettings`, die die Startwerte mit den geänderten Werten liefert. Sie fragt die Datenbank bei jeder Verwendung ab und speichert nichts zwischen.
  - Die Freigaben (`ApprovalService.current_policy`), der Agent (Tagesgrenze, Ticketsystem, Zuständige), der Chat-Verlauf und das Dashboard lesen darüber.
  - So importiert kein Modul `config`, und es entstehen keine Zyklen.
- **Zurücksetzen:** Es löscht den geänderten Wert; danach gilt wieder der Startwert aus `.env`. Die Löschfrist hat keinen Startwert und wird nur gesetzt oder abgeschaltet.
- **Gleichzeitige Änderungen:** Die Oberfläche schickt den Wert mit, den sie gesehen hat. Weicht er vom aktuellen ab, antwortet die API mit 409. Das ersetzt die Versionsnummer aus der Stufe A, weil die Löschfrist in einer fremden Tabelle liegt.
- **Rolle `admin`:**
  - Eine Migration legt die Rolle an. `python -m app.auth.cli grant-role` und `revoke-role` vergeben und entziehen sie; die Oberfläche kann das nicht.
  - `admin` schließt `management` nicht ein.
  - Der Testnutzer Leitung hat `admin` lokal zusätzlich.
- **Wechsel des Ticketsystems:** Die Seite zeigt vorher die Zahl der offenen Freigaben je System und verlangt eine Bestätigung. Danach gilt 0030: Offene Freigaben für das andere System lassen sich nicht mehr freigeben, freigegebene werden nicht ausgeführt.
- **Löschung je Person:** Der Export enthält die Änderungen, die die Person gemacht hat. Beim Löschen bleibt der Verlauf; die Oberfläche zeigt dann „gelöschter Nutzer“, wie bei Freigaben (0024).
- **Schutz der E2E-Tests:** E2E- und Neustart-Tests fragen vor dem ersten Ticket `GET /api/ticket-options` ab. Steht dort nicht `mock-tickets`, brechen sie ab.

**Alternativen (Stufe A):** V2, jeder Wert bei seinem Modul, mit vier Verlaufstabellen; V3, die Werte in `auth`.

**Folgen:**
- Die Modulliste in `CLAUDE.md` und die Verträge in `pyproject.toml` nennen `config`.
- Steht ein Wert in der Datenbank, gilt er, auch wenn `.env` später etwas anderes sagt. Die Seite zeigt beide Werte.
- Die Zuständigen enthalten Namen und IDs von Personen, und der Verlauf behält alte Werte. Für Phase 1 sind das Testdaten; eine Löschfrist für den Verlauf ist offen.
- Ergänzt am 06.12.2026 (Variante R1, deine Wahl): `PrivacyService.set_retention_days` schreibt jede Änderung der Löschfrist selbst in den Verlauf, auch über `python -m app.privacy.cli set-retention`. Ohne Person zeigt die Seite „Kommandozeile“. Wert und Eintrag liegen in zwei Transaktionen; scheitert der Eintrag, steht das im Log.
