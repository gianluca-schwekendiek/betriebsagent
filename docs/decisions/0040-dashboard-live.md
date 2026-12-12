# 0040 Dashboard und Live-Daten

Datum: 04.12.2026 · Status: angenommen · Meilenstein 8 · ergänzt 0026 · erweitert durch 0047 (Wissen für alle, der Abgleich bleibt bei der Leitung)

**Kontext:** Der Plan verlangt für Phase 1 die Ansichten Übersicht, Freigabe-Queue, Verlauf je Vorgang, Pipelines, Wissen und Benchmark. Die Live-Daten sollen ab M8 per WebSocket aus `audit` kommen. Bis dahin laden die Seiten alle 5 s neu (0026). Vor M8 gab es Freigaben und Verlauf. Für Pipelines gab es keine Daten; den Bericht jedes Wissens-Abgleichs hat der Code verworfen.

**Entscheidung (Stufe A vom 04.12.2026, Varianten A2 und B1 von dir gewählt):**
- **Übersicht** auf `/`:
  - Vorgänge je Ablauf und Status, die wartenden Freigaben und die Fehler der letzten 24 h, jeweils nur in den eigenen Bereichen.
  - Als Fehler zählen fehlgeschlagene Modell- und Tool-Aufrufe sowie Aktionen mit den Ergebnissen gesperrt, sicher nicht ausgeführt oder unklar.
  - Die wartenden Freigaben zählt eine eigene Abfrage ohne Obergrenze; laufende oder ungeklärte Ausführungen zählen nicht mit.
  - Die Leitung sieht zusätzlich die geschätzten Modellkosten des Tages gegen die Tagesgrenze, gerechnet wie in 0032.
- **Wissen**, nur Leitung: je Quelle der letzte Abgleich, das Ergebnis, die Zahl der Dokumente und was der letzte Lauf aktualisiert, gelöscht oder nicht lesen konnte. Dafür speichert `knowledge.sync_state` den Bericht jedes Laufs mit (Migration 0014).
- **Pipelines**, nur Leitung (B1):
  - Je Pipeline, also je System und Richtung, gibt es eine Statuszeile in `connectors.pipeline_status`. Jeder Aufruf überschreibt sie mit Zeit, Ergebnis-Code und Dauer, ohne Inhalt.
  - Fehler zählen, solange der letzte jünger als ein Tag ist, und zwar ab dem ersten. Nach einem Tag ohne Fehler beginnt die Zählung neu. „Objekt nicht gefunden“ ist eine Antwort der Pipeline, kein Fehler; auch die Übersicht zählt es nicht.
  - Aufgezeichnet wird, solange die `WorkflowRuntime` läuft, im Hintergrund und mit höchstens 2 s Wartezeit: Ein Schreibaufruf wartet nach der Antwort seiner Pipeline auf nichts mehr. Ein Fehler oder eine Verzögerung beim Aufzeichnen ändert nie das Ergebnis des Aufrufs (Befund aus dem Review).
  - `api` liest den Status über `workflows`; die Modulgrenze von `connectors` bleibt.
- **Live-Daten** (A2, WebSocket):
  - Endpunkt `/api/live`.
  - Neues Paket `websockets` 17.4 (BSD-3-Clause, ohne Abhängigkeiten). Uvicorn startet mit `--ws websockets-sansio` und `--ws-max-size 4096`: seine Variante `websockets` nutzt die veraltete Schnittstelle des Pakets.
  - Beim Verbindungsaufbau prüft der Server dieselbe Herkunft und die Sitzung. Er antwortet sonst mit 403, weil es für WebSockets kein CORS gibt.
  - Die Sitzung prüft der Server alle 30 s mit `check_session`, ohne sie zu verlängern. Endet sie, schließt er mit dem Code 4401. Das Abmelden nach Inaktivität aus 0026 bleibt also.
  - Eine Meldung enthält nur `{"type": "changed"}`. Die Seite lädt dann über die normalen Endpunkte nach, die die Rechte prüfen.
  - Der Server sieht je Verbindung jede Sekunde nach neuen Einträgen in `audit.case_events` der eigenen Bereiche. Er nutzt dafür ein Fenster von 120 s statt eines Zeigers: Laufende Nummern werden beim Einfügen vergeben und können später sichtbar werden.
  - Höchstens 100 Verbindungen je Prozess.
  - Mit offener Verbindung lädt die Seite nur noch alle 30 s zur Sicherheit nach, ohne Verbindung alle 5 s wie bisher. Nach 5 min ohne Eingabe schließt die Seite die Verbindung.
- **Verlauf**: Die Vorgangsseite zeigt die Summe der Modellaufrufe: Anzahl, geschätzte Kosten, Tokens, Dauer und Aufrufe ohne Kostenangabe.

**Alternativen:**
- A1 Server-Sent Events: von mir empfohlen, ohne neues Paket, weil FastAPI 0.165 `EventSourceResponse` mitbringt.
- A3 beim Polling bleiben.
- B2 die öffentliche API von n8n: Sie bräuchte einen API-Key in `api`, und die Ausführungen enthalten Daten.
- Die n8n-Datenbank direkt zu lesen verletzt die Trennung.

**Folgen:**
- Jede Live-Verbindung fragt einmal je Sekunde die Datenbank. Jeder Pipeline-Aufruf schreibt eine Zeile. Für Phase 1 hingenommen.
- Pipelines erscheinen erst nach ihrem ersten Aufruf durch die App. Aufrufe aus Kommandozeilen-Befehlen erscheinen nicht.
- Die Zahl der Löschungen gilt nur für den letzten Lauf und wird nicht aufsummiert.
- Ungeprüft: ob alle Ziel-Browser `wss:` unter `connect-src 'self'` erlauben. Der E2E-Test geht über Caddy, aber nicht über einen Browser.

**Nachtrag (12.12.2026, per Dialog, Variante L1):** Die Live-Verbindung meldet auch neue Nachrichten in den eigenen Chats.
- **Grund:** Die Antwort im Chat wird rund 0,5 s nach dem letzten Ereignis ihres Vorgangs gespeichert. Lud die Seite genau dazwischen neu, kam kein zweites Signal, und „Die KI arbeitet …“ blieb bis zum Nachladen nach 30 s stehen.
- **Umsetzung:** Neben `audit.case_events` sieht der Server je Verbindung jede Sekunde nach den Nachrichten der Person (`ConversationService.recent_message_numbers`), mit demselben Fenster von 120 s. Die Meldung bleibt ohne Inhalt.
- **Rechte:** Es zählen nur Chats, die der Person gehören.
- **Alternative L2:** Die Seite lädt nach jedem Signal kurz darauf noch einmal. Das hängt von einer geschätzten Zeit ab.
- **Folge:** eine zweite kleine Abfrage je Sekunde und Verbindung.
