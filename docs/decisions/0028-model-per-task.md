# 0028 Modell je Aufgabe

Datum: 02.12.2026 · Status: angenommen · ergänzt 0023

**Kontext:** Der Benchmark vergleicht Modelle getrennt nach Aufgabe (`docs/PLAN.md`). Bisher galt ein Modell für alle Abläufe. Du willst das Modell jederzeit wechseln können, ohne den Code zu ändern. Im M3-Test fehlte für Haiku 5.5 das Kontingent, deshalb musste kurzfristig Haiku 4.5 einspringen.

**Entscheidung (Variante B1):**
- `ModelClient.run` bekommt die Aufgabe. Bisher gibt es nur `support`, die Testanfragen. Weitere Aufgaben kommen mit ihren Workflows dazu, zum Beispiel Triage in M5.
- Das Modell einer Aufgabe kommt aus `BEDROCK_MODEL_<AUFGABE>`. Ist der Wert leer, gilt `BEDROCK_MODEL`, Standard `eu.anthropic.claude-haiku-5-5`. Gewechselt wird mit einem Neustart von `api`.
- `BEDROCK_ALLOWED_MODELS` listet die erlaubten Modelle. Ist der Wert leer, gilt die getestete Liste im Code: Haiku 5.5 und Haiku 4.5. `api` startet im Modus `bedrock` nicht, wenn das Modell einer Aufgabe nicht in der Liste steht. Unabhängig von der Liste muss jedes Modell ein EU-Inferenzprofil sein.
- Das verwendete Modell steht wie bisher im Vorgang und bei jedem Modellaufruf im Verlauf.
- `bedrock-check` prüft für das Modell jeder Aufgabe die Zielregionen und zeigt den Abo-Status. Es ruft weiterhin kein Modell auf. Das Kontingent kann es mit dem API-Schlüssel nicht lesen.

**Alternativen:** B2, eine JSON-Zuordnung in einer Variablen (Tippfehler fallen spät auf, in PowerShell mühsam); B3, die Zuordnung in der Datenbank mit Wechsel ohne Neustart (braucht Rechte und Audit, passt zum Dashboard in M8).

**Folgen:**
- Jede neue Aufgabe braucht ein Feld in den Einstellungen und einen Eintrag in `model_id_for`.
- Startet ein Vorschlag nach einem Absturz neu, kann er ein inzwischen gewechseltes Modell nutzen. Der Verlauf zeigt das. Freigaben rufen kein Modell auf und sind nicht betroffen.
- Policy, Abo, Kontingent und gegebenenfalls das Formular richtest du für jedes Modell bei AWS ein (`docs/BEDROCK.md`, Abschnitt 6).
- Thinking und Token-Grenzen gelten weiter für alle Modelle gleich.
- B3 kann B1 später ersetzen. Dafür ändert sich nur die Quelle der Zuordnung.

**Nachtrag (10.12.2026, Entscheidung 0062):** Die Einstellungen heißen jetzt `AGENT_MODEL`, `AGENT_MODEL_<AUFGABE>` und `AGENT_ALLOWED_MODELS`. Die alten Namen mit `BEDROCK_` gelten weiter, solange der neue leer ist. Ein Modell kann auch `vertex:eu:<Modell>` sein.
