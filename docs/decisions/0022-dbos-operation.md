# 0022 Betrieb von DBOS

Datum: 30.11.2026 · Status: angenommen · Meilenstein 3

**Kontext:** DBOS speichert Workflow-Zustände in Postgres und hält seinen Zustand im Prozess global. Nach Abstürzen und Neustarts müssen Workflows verlässlich weiterlaufen. Inhalte gehören nicht in die DBOS-Daten.

**Entscheidung:**
- Eigene Datenbanken `business_agent_dbos` und `business_agent_dbos_test`. DBOS migriert sie selbst (`python -m app.workflows.cli migrate`, Dienst `migrate-workflows`), nicht Alembic. `api` migriert nichts und startet nicht, wenn das DBOS-Schema fehlt oder veraltet ist.
- Nur `app/workflows/dbos_engine.py` importiert `dbos`. Prozesse hängen am Interface `WorkflowEngine`.
- Feste Anwendungsversion `1`, fester Executor `api`, feste Workflow-IDs (`propose:<Vorgang>`, `execute:<Freigabe>`) und das portable JSON-Format. Gespeichert werden nur IDs und Codes. Fehler werden vorher durch einen Fehler ersetzt, der nur den Namen des Schritts enthält.
- Conductor und OTLP sind aus. Umgebungsvariablen, die mit `DBOS__` beginnen, verhindern den Start, weil sie die Konfiguration ändern könnten. Der Verbindungspool hat 5 Verbindungen.
- Genau ein `api`-Prozess führt Workflows aus. Keine CLI startet DBOS.
- Nach 3 Wiederanläufen eines Vorschlags-Workflows übernimmt ein Mensch. Das gilt auch, wenn der Workflow fehlgeschlagen ist und DBOS das nicht speichern konnte.
- Beim Stoppen gilt diese Reihenfolge: keine neue Arbeit annehmen, einen laufenden Schreibaufruf abwarten (höchstens 45 s), offene Workflows abbrechen (sie laufen nach dem Neustart weiter), DBOS beenden, einen neuen Standard-Threadpool setzen, Datenbankverbindungen schließen. `stop_grace_period` ist 90 s; gemessen wurden 10,4 s mit einem hängenden Mock-System.

**Alternativen:** Schema in der App-Datenbank; zusätzlich eine eigene DB-Rolle (wird in M9 geprüft); automatische Version oder Git-Commit als Version; `DBOSDurability` von Pydantic AI.

**Folgen:**
- Nach einer unverträglichen Änderung an einem Workflow muss `APPLICATION_VERSION` erhöht werden. Workflows mit alter Version laufen dann nicht weiter: Vorschläge gehen an einen Menschen, noch nicht begonnene Ausführungen werden nach ihrer Frist gesperrt.
- DBOS liest auch Zeilen, die als pickle markiert sind. Deshalb darf nur die Rolle `app` in diese Datenbank schreiben.
- Backups müssen App- und DBOS-Datenbank enthalten (M9).
