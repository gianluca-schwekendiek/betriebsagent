# 0032 Tägliche Kostengrenze

Datum: 02.12.2026 · Status: angenommen (Stufe A von M5) · Meilenstein 5 · ergänzt 0023

**Kontext:** Der Plan verlangt eine „Tagesgrenze im System“. M3 begrenzt nur einzelne Läufe. Mit Chat und Slack steigt die Zahl der Modellaufrufe. Du hast am 02.12.2026 entschieden, dass die Grenze in M5 kommt.

**Entscheidung:**
- `AGENT_DAILY_COST_LIMIT_USD` begrenzt die geschätzten Modellkosten je Kalendertag (UTC, wie der Löschlauf). Im Modus `bedrock` ist sie Pflicht: `api` startet ohne Betrag über 0 nicht.
- Vor jeder Modellanfrage summiert `agent` die Kosten des Tages über eine Lesefunktion in `audit`, die `api` übergibt. Gezählt werden erfolgreiche Modellaufrufe aller Vorgänge, auch gelöschter.
- Aufrufe ohne Kostenschätzung zählen mit einem Ersatzpreis je Million Tokens (`AGENT_FALLBACK_INPUT_USD_PER_MTOK`, `AGENT_FALLBACK_OUTPUT_USD_PER_MTOK`). Fehlen auch die Tokens, gilt die Grenze als erreicht.
- Ist sie erreicht, geht keine Anfrage an das Modell; ein Mensch übernimmt (`daily_limit_reached`). Im Chat steht das in der Antwort.
- Index auf `case_events.created_at` für die Summe.
- **Betrag:** 2 USD je Tag, von dir am 02.12.2026 festgelegt. Laut Plan ist das Budget 40 bis 100 € im Monat. Der Betrag ist nicht im Code vorbelegt; er wird beim Umstellen auf `bedrock` gesetzt (`AGENT_DAILY_COST_LIMIT_USD=2`).

**Unter Vorbehalt (ohne Rückfrage entschieden, 02.12.2026):**
- Ersatzpreise: 1,10 und 5,50 USD je Million Tokens, die belegten Preise von Haiku 4.5 im EU-Profil (docs/STATUS.md).
- Das Testmodell und der Test-Embedder zählen nicht; sie kosten nichts und melden keine Tokens.
- `bedrock-check` prüft die Grenze nicht, nur der Start von `api`.

**Alternativen:** Prüfung einmal je Lauf (gröber); Grenze in M8 oder M9; eigene Kostentabelle.

**Folgen:**
- Gleichzeitig laufende Anfragen können die Grenze zusammen überschreiten, höchstens um die Anfragen, die schon unterwegs sind.
- Embeddings des Wissens-Syncs und des Benchmarks zählen nicht, weil sie keinen Vorgang haben.
- Die Schätzung ist keine Abrechnung; maßgeblich bleibt die Rechnung von AWS.
