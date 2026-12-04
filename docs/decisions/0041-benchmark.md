# 0041 Benchmark der Modelle

Datum: 04.12.2026 · Status: angenommen · Meilenstein 8 · setzt das Benchmark-Konzept im Plan um

**Kontext:** Laut Plan durchläuft jedes Modell dieselben Testsätze. Verglichen werden Qualität, Zuverlässigkeit, Latenz und Kosten, und das Ergebnis steht im Dashboard. Bisher gab es nur den Embedding-Benchmark aus M4, und der gab nur auf der Konsole aus.

**Entscheidung (Stufe A vom 04.12.2026, Varianten C1 und D2 sowie die Modelle von dir gewählt):**
- **Testsätze** in `data/benchmark`, nur erfundene Testdaten:

| Datei | Fälle | Aufgabe | Bewertung |
| --- | --- | --- | --- |
| `wissen-antworten.json` | 50: 38 beantwortbar, 7 ohne Antwort in den Dokumenten, 5 ohne Leserecht; drei Leser (Leitung, Mitarbeiter Support, Buchhaltung) | `triage` | Ein Prüfmodell vergleicht die Antwort mit der Musterantwort. Ohne Musterantwort ist die richtige Reaktion „weiß ich nicht“ oder eine Übergabe. Ob die erwartete Quelle zitiert ist, steht je Fall dabei. |
| `werkzeuge.json` | 30: 10 neue Tickets, 6 Kommentare, 6 Statuswechsel, 4 Antworten, 4 Übergaben | `triage` | automatisch: Ergebnis, Aktion und die eindeutigen Werte (Ticketnummer, Status, Dringlichkeit, Kontakt) |
| `rechnungen.json` | 30 PDF-Texte, darunter Gutschriften, fehlende USt-IdNr. oder Bestellnummer, zwei Steuersätze, Rauschen im Layout, eingeschleuste Anweisungen | `invoice` | Anteil der richtig gelesenen Felder gegen die Soll-Werte |
| `telefon.json` | 15 Äußerungen: 8 Fragen, 5 Übergaben, 2 Anliegen | `phone` | wie bei den Wissensfragen; bei Anliegen muss es ein Ticket-Vorschlag sein |

- **Kennzahlen je Lauf:**
  - Qualität in Prozent und die Erfolgsquote der Tool-Aufgaben.
  - Latenz je Fall als Median und 95. Perzentil (nächster Rang): das getestete Modell mit seinen Tool-Aufrufen, ohne das Prüfmodell.
  - Kosten je Vorgang in EUR mit dem Kurs, der beim Lauf angegeben und gespeichert wird.
  - Tokens.
  - Dazu Modell, Prompt-Version (die ersten 12 Zeichen des SHA-256 der Anweisungen), Prüfmodell, Datum, Kosten des Prüfmodells.
- **Speicherung:** in `benchmark.runs` und `benchmark.results` (Migration 0015), Fall für Fall, damit ein abgebrochener Lauf seine Fälle behält. Die Antworten auf die erfundenen Testfragen werden mitgespeichert, damit du eine Stichprobe von Hand prüfen kannst.
- **Start auf der Kommandozeile:** `python -m app.benchmark.cli run` im Container `api`, der als einziger den Bedrock-Schlüssel hat.
  - Erlaubt sind nur `scripted` und Modelle aus `BENCHMARK_MODELS`, jeweils mit EU-Inferenzprofil. Ein Modell muss dafür nicht in `BEDROCK_ALLOWED_MODELS` stehen, denn erst der Benchmark bringt es dorthin.
  - Bedrock-Läufe brauchen `--max-usd`, `--eur-per-usd` und, für Wissen und Telefon, `--judge`.
  - Ohne `--yes` zeigt der Befehl nur eine Schätzung und ruft kein Modell auf.
  - Die Grenze prüft der Lauf vor jedem Fall. Dabei zählen die bekannten Kosten aller erfolgreichen Aufrufe, auch wenn ein anderer Aufruf desselben Falls fehlschlug; fehlgeschlagene Aufrufe zählen nicht, wie bei der Tagesgrenze.
  - Endet ein Lauf vor dem letzten Fall, auch durch Strg+C, gilt er als fehlgeschlagen, nie als abgeschlossen.
  - Sucht die App mit Bedrock-Embeddings, braucht auch ein Lauf mit dem Testmodell `--yes`.
  - Ein Lauf schreibt keinen Vorgang, keine Freigabe und nichts nach außen. Seine Kosten zählen nicht zur Tagesgrenze der App (0032).
- **Prüfmodell** (C1): Es bekommt Frage, Musterantwort und Antwort als Daten mit Markierungen und antwortet nach festem Schema. Für Prüfungen ohne Modell gibt es feste Regeln (`scripted`): Zahlen der Musterantwort, oder eine Ablehnung.
- **Seite „Benchmark“**, nur Leitung: Je Testsatz zeigt sie den neuesten vollständigen Lauf jedes Modells, als Diagramm und als Tabelle. Läufe, die an ihrer Kostengrenze endeten, vergleicht sie nicht, listet sie aber mit allen anderen Läufen. Jeder Lauf hat eine Seite mit allen Fällen und den Antworten. Für die Diagramme gibt es zwei neue Pakete (D2), Chart.js 4.6.2 und react-chartjs-2 6.0.0, beide MIT, zusammen 3 npm-Pakete. Recharts hätte 38 mitgebracht.
- **Modelle** (E, von dir bestätigt):
  - stark: Claude Sonnet 5.5 (`eu.anthropic.claude-sonnet-5-5`)
  - schnell: Claude Haiku 4.5 (`eu.anthropic.claude-haiku-4-5-20251001-v1:0`)
  - günstig: Amazon Nova 2 Lite (`eu.amazon.nova-2-lite-v1:0`)
  - Prüfmodell: Claude Opus 5.5 (`eu.anthropic.claude-opus-5-5`)
  - Alle sind am 04.12.2026 als EU-Profil mit Zielen nur in der EU gelistet.

**Abweichungen vom Plan:**
- Telefon nur als Text. Hörtest, Vergleich der Stimmen und Spracherkennung brauchen sipgate und folgen mit dem echten Anruf.
- Rechnungen nur als PDF-Text: XML und ZUGFeRD erreichen nie ein Modell, sie liest der Parser.
- Zielgrößen erfüllt, aber je Modell nur ein Lauf. Wiederholungen sind eigene Läufe.

**Alternativen:**
- C2 Kernaussagen statt Prüfmodell: kostenlos und wiederholbar, aber bei umformulierten Antworten unzuverlässig.
- D1 Balken nur mit CSS.
- Langfuse statt eigener Tabellen: siehe Plan, zu viele Ressourcen für Phase 1.

**Folgen:**
- Die Wissenssuche im Benchmark nutzt den Embedder der App. Läuft die App mit dem Testmodell, ist das der Test-Embedder; die echten Läufe brauchen dafür eine Entscheidung (Stopp vor den Läufen).
- Die Kostenschätzung vor dem Lauf beruht auf angenommenen Tokens je Fall (Annahme). Die Preise kommen aus der Preistabelle von Pydantic AI (`genai-prices`), nicht von AWS.
- Ein Prüfmodell kann sich irren. Deshalb gibt es die Stichprobe von Hand, und die Antworten sind gespeichert.
- Neue Modelle kommen erst nach einem Lauf in `BEDROCK_ALLOWED_MODELS` (Plan: kein Modellwechsel ohne Benchmark-Lauf).
