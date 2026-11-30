# 0025 Connector-Zugriff und Importregeln

Datum: 30.11.2026 · Status: angenommen · Meilenstein 3 · ersetzt 0019 und ändert 0016

**Kontext:** Die befristete Ausnahme aus 0019 endet. Der Agent darf nur lesen, geschrieben wird nur nach einer Freigabe. Der Contract aus 0019 verbot allen anderen Modulen jeden Import von `connectors` und passt deshalb nicht mehr.

**Entscheidung:**
- `SystemConnector` und `open_connector` (0016) werden getrennt: `SystemReader` mit `open_reader` zum Lesen, `SystemWriter` mit `open_writer` zum Schreiben. Das übrige Modell aus 0016 gilt weiter.
- Neue Fehlerklasse `WriteNotExecutedError`. Beim Schreiben beweisen nur diese Fälle, dass nichts geändert wurde: keine Verbindung zu n8n, 401, 403, 400 mit `invalid_request`, 404 mit `not_found` und 404 ohne Fehlercode. Alles andere gilt als unklar.
- Ob eine Schreib-Pipeline bereit ist, prüft der Connector mit einer leeren Anfrage (`{}`). Nur 400 mit `invalid_request` heißt „bereit“. Ein Strukturtest stellt sicher, dass leere Anfragen nie einen HTTP-Node erreichen.
- Die Connector-CLI kann nur noch lesen. Schreibbefehle und `--confirm` entfallen.
- Importregeln (import-linter und Ruff):

| Regel | Erlaubt |
| --- | --- |
| `dbos` | nur `app/workflows/dbos_engine.py` |
| `pydantic_ai`, `boto3`, `botocore` | nur `agent` |
| `app.connectors` direkt importieren | nur `agent` und `workflows` |
| `open_writer` (Ruff TID251) | nur `app/workflows/execution.py` und Tests |
| `pydantic_ai.durable_exec`, `pydantic_ai_harness` (Ruff TID251) | nicht im App-Code |
| `app.privacy` | nur `api` |
| Zyklen zwischen Modulen | keine |

Die beiden ersten Regeln gelten nur für den App-Code. Jede neue Regel wurde einmal absichtlich verletzt und hat die Verletzung gemeldet.

**Alternativen:** nur den Contract aus 0019 kürzen (`forbidden` prüft auch indirekte Importe und würde `api` → `workflows` → `connectors` verbieten); eigenes Prüfskript; jeden `PipelineError` als „nicht geschrieben“ werten (unsicher) oder jeden Fehler als unklar (unnötige Handarbeit).

**Folgen:**
- Keine der Regeln erkennt dynamische Importe.
- Jede neue Schreib-Pipeline muss eine leere Anfrage ablehnen, ohne das Fremdsystem aufzurufen.
- Schreiben nach Jira ist im Code gesperrt: Die einzige erlaubte Schreibaktion ist `create_ticket` in `mock-tickets`. Automatische Tests schreiben nie nach Jira. Kommentare, Zuweisungen und Statuswechsel werden mit der Jira-Anbindung getestet.
