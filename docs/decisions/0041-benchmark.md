# 0041 Benchmark der Modelle

Datum: 04.12.2026 · Status: angenommen · Meilenstein 8 · setzt das Benchmark-Konzept im Plan um · erweitert durch 0048 (präparierte Dokumente im Testsatz `wissen`)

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
  - Ergänzt am 07.12.2026: Gelingt in einem Lauf kein einziger Modellaufruf, etwa weil AWS jeden ablehnt, gilt er als fehlgeschlagen (`no_successful_call`), nicht als abgeschlossen mit 0 %. Die Seite „Benchmark“ vergleicht ihn dann nicht.
  - Ergänzt am 06.12.2026 (per Dialog, V1): `--max-tokens-per-minute N` hält jedes getestete Modell unter seinem Kontingent je Minute. Vor jedem Fall zählt der Lauf die Tokens dieses Modells aus den letzten 60 Sekunden und wartet, bis ein weiterer Fall durchschnittlicher Größe passt. Das Prüfmodell zählt nicht mit, und die Wartezeit gehört nicht zur Latenz. Ein gedrosselter Aufruf wird weiter nicht wiederholt.
  - Korrigiert am 06.12.2026 (per Dialog): Gezählt wird wie bei AWS. Bedrock zieht zu Beginn eines Aufrufs die Eingabe-Tokens plus `max_tokens` vom Kontingent ab und rechnet erst am Ende die echten Tokens an ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/quotas-token-burndown.html)). Der Lauf zählt deshalb je Aufruf die Eingabe-Tokens plus `agent_max_output_tokens` (2.000). Das ist vorsichtig. Zuerst zählte er nur die gemessenen Tokens; Pixtral Large wurde damit trotz Grenze 60.000 in 23 von 53 Fällen gedrosselt. Einen höheren Faktor für Ausgabe-Tokens nennt AWS nur für bestimmte Claude- und GPT-Modelle, nicht für Mistral; der Lauf berücksichtigt ihn nicht.
  - Sucht die App mit Bedrock-Embeddings, braucht auch ein Lauf mit dem Testmodell `--yes`.
  - Ein Lauf schreibt keinen Vorgang, keine Freigabe und nichts nach außen. Seine Kosten zählen nicht zur Tagesgrenze der App (0032).
- **Prüfmodell** (C1): Es bekommt Frage, Musterantwort und Antwort als Daten mit Markierungen und antwortet nach festem Schema. Für Prüfungen ohne Modell gibt es feste Regeln (`scripted`): Zahlen der Musterantwort, oder eine Ablehnung.
- **Seite „Benchmark“**, nur Leitung: Je Testsatz zeigt sie den neuesten vollständigen Lauf jedes Modells, als Diagramm und als Tabelle. Läufe, die an ihrer Kostengrenze endeten, und Läufe mit dem Testmodell vergleicht sie nicht, listet sie aber mit allen anderen Läufen. Jeder Lauf hat eine Seite mit allen Fällen und den Antworten. Für die Diagramme gibt es zwei neue Pakete (D2), Chart.js 4.6.2 und react-chartjs-2 6.0.0, beide MIT, zusammen 3 npm-Pakete. Recharts hätte 38 mitgebracht.
- **Modelle** (E, von dir bestätigt):
  - stark: Claude Sonnet 5.5 (`eu.anthropic.claude-sonnet-5-5`)
  - schnell: Claude Haiku 4.5 (`eu.anthropic.claude-haiku-4-5-20251001-v1:0`)
  - günstig: Amazon Nova 2 Lite (`eu.amazon.nova-2-lite-v1:0`)
  - Prüfmodell: Claude Opus 5.5 (`eu.anthropic.claude-opus-5-5`); am selben Tag ersetzt, siehe unten
  - Alle sind am 04.12.2026 als EU-Profil mit Zielen nur in der EU gelistet.

**Änderung der Modelle am 04.12.2026** (von dir entschieden, P3):
- Sonnet 5.5 und Opus 5.5 lehnt AWS mit `… is not available for this account` ab. Das ist ein Kontingent von 0, wie bei Haiku 5.5; Abo und Rechte stehen.
- Prüfmodell ist deshalb Amazon Nova Pro (`eu.amazon.nova-pro-v1:0`), zugleich viertes Modell im Vergleich. Es bewertet damit auch seine eigenen Antworten; eine Stichprobe von Hand fand dabei keine falsche Bewertung.
- Sonnet 5.5 kommt hinzu, sobald AWS das Kontingent erhöht.

**Ergebnis der echten Läufe am 04.12.2026** (Kurs 0,9236 EUR je USD, Grenze 1,50 USD je Lauf, Wissenssuche mit Titan):

| Testsatz | Modell | Qualität | Latenz Median / p95 | Kosten je Fall |
| --- | --- | --- | --- | --- |
| Wissen (50) | Haiku 4.5 | 98,0 % | 2.007 / 2.640 ms | 0,0060 EUR |
| Wissen (50) | Nova Pro | 92,0 % | 1.668 / 2.166 ms | 0,0034 EUR |
| Wissen (50) | Nova 2 Lite | 88,0 % | 1.467 / 2.434 ms | 0,0017 EUR |
| Tool-Aufgaben (30) | Haiku 4.5 | 93,3 % | 1.763 / 2.564 ms | 0,0054 EUR |
| Tool-Aufgaben (30) | Nova 2 Lite | 93,3 % | 1.343 / 2.001 ms | 0,0016 EUR |
| Tool-Aufgaben (30) | Nova Pro | 80,0 % | 1.470 / 2.586 ms | 0,0026 EUR |
| Rechnungen (30) | Haiku 4.5 | 99,5 % der Felder | 2.093 / 2.651 ms | 0,0053 EUR |
| Rechnungen (30) | Nova 2 Lite | 99,3 % der Felder | 1.464 / 2.037 ms | 0,0017 EUR |
| Rechnungen (30) | Nova Pro | 95,9 % der Felder | 2.446 / 3.450 ms | 0,0024 EUR |
| Telefon (15, Text) | Haiku 4.5 | 100,0 % | 1.589 / 2.248 ms | 0,0036 EUR |
| Telefon (15, Text) | Nova Pro | 86,7 % | 1.479 / 2.354 ms | 0,0018 EUR |
| Telefon (15, Text) | Nova 2 Lite | 80,0 % | 1.279 / 1.513 ms | 0,0011 EUR |

- **Befund:** Nova Pro schreibt in 15 von 50 Wissensantworten und in 2 von 15 Telefonantworten interne Überlegungen als `<thinking>…</thinking>` in den Text. Im Betrieb würden Nutzer und Anrufer sie sehen oder hören. Haiku 4.5 und Nova 2 Lite tun das nie.
- **Embeddings** (vorhandener Befehl `embeddings`, 20 Fragen): Cohere Embed v4 (`eu.cohere.embed-v4:0`) erreicht hybrid 18/20, gleich dem lokalen Modell und vor Titan (16/20, M4). Die Kosten fehlen, weil die Preistabelle Cohere nicht kennt.
- **Kosten** aller echten Läufe: 1,54 USD für die getesteten Modelle (darin 0,22 USD eines abgebrochenen Laufs, bei dem das Prüfmodell noch keine Rechte hatte) und 0,09 USD für das Prüfmodell, dazu wenige Cent für Embeddings und einzelne Prüfaufrufe.
- Eine Empfehlung, welches Modell welche Aufgabe übernimmt, triffst du. Ein Wechsel braucht laut Plan diesen Lauf und danach einen Eintrag in `BEDROCK_ALLOWED_MODELS`.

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

**Nachtrag (11.12.2026, Frontend-Runde 2, PR 2 `benchmark-charts`, per Dialog):**
- **Namen:** Die Seite Benchmark zeigt Modelle kurz.
  - Aus „eu.“ wird ein kleines EU-Symbol, der Hersteller entfällt, Name und Version bleiben, dazu in Grau der Anbieter (Bedrock oder Vertex).
  - Die volle ID steht im Tooltip.
  - Das EU-Symbol bekommt jedes Modell, das in der EU bleibt, auch gpt-oss direkt in Frankfurt.
- **Ranglisten:** Qualität und Kosten je Vorgang stehen als waagerechte Balken untereinander, jede für sich sortiert: die höchste Qualität und die niedrigsten Kosten oben.
  - Die Tabelle folgt der Reihenfolge der Qualität, mit deutschen Zahlen.
  - Gebaut aus HTML statt mit Chart.js, weil ein Diagramm seine Achsenbeschriftung nur als Text zeichnet und kein Symbol davor setzen kann.
