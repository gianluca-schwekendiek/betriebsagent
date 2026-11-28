# 0016 Kanonisches Modell und Connector

Datum: 29.11.2026 · Status: angenommen · Meilenstein 2

**Kontext:** Der Core erreicht Fremdsysteme nur über n8n-Pipelines und braucht dafür ein typisiertes Interface.

**Entscheidung:**
- Pydantic-Modelle für alle sechs kanonischen Objekte: unveränderlich, unbekannte und fehlende Felder sind Fehler, Zeitpunkte haben eine Zeitzone. Beträge und Mengen sind `Decimal` und kommen nur als String.
- `SystemConnector` hat typisierte Methoden je Objekt und Operation; `open_connector` öffnet die Verbindung und schließt sie wieder.
- Lesen wird einmal wiederholt, wenn keine Verbindung zustande kam. Schreiben wird nie wiederholt.
- Fehlerklassen: `NotFoundError`, `InvalidRequestError`, `PipelineError`. `WriteOutcomeUnknownError` heißt: Die Schreibaktion kann ausgeführt worden sein, ein Mensch prüft das im Fremdsystem.
- Fehlermeldungen und Logs enthalten keine Inhalte aus Fremdsystemen.
- `httpx2` (BSD-3-Clause) ist Laufzeit-Abhängigkeit.

**Alternativen:** generische Methode `read(system, request)`; `aiohttp`; `urllib` in einem Thread.

**Folgen:** Ein neues Feld braucht eine Änderung an Modell, Vertrag (`pipelines/README.md`) und allen betroffenen Pipelines. Die Testdaten der Pipelines werden gegen die Modelle geprüft.
