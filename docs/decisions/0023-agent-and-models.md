# 0023 Agent, Modellzugang und Pakete

Datum: 30.11.2026 · Status: angenommen · Meilenstein 3

**Kontext:** Nur `agent` ruft Modelle auf. Entwicklung und CI brauchen ein kostenloses Modell mit festen Antworten. Vor dem Abschluss von M3 ist ein echter Bedrock-Test Pflicht.

**Entscheidung:**
- Pakete: `pydantic-ai-slim[bedrock]` 2.77.0 (MIT), `dbos` 3.7.0 (MIT) und `boto3` 1.44.11 (Apache-2.0). `botocore` 1.44.11 und `logfire-api` 6.0.1 sind festgelegt, weil neuere Versionen beim Sperren erst wenige Stunden alt waren. Nicht installiert sind Logfire, DBOS Enterprise, OTLP-Extras und `pydantic-ai-harness`.
- `ModelClient` hat drei Modi: `disabled` (Standard im Code), `scripted` (feste Testantworten, Standard in lokalem Compose und CI, in Produktion gesperrt) und `bedrock`. Pydantic-AI-Typen verlassen das Modul nicht, und es gibt keinen gespeicherten Nachrichtenverlauf.
- Bedrock nur in `eu-central-1` und nur mit einem `eu.`-Inferenzprofil, vorläufig `eu.anthropic.claude-haiku-5-5`. Thinking ist aus. Das Modell lässt sich je Aufgabe wählen (Entscheidung 0028).
- Werkzeuge: `get_ticket`, `get_contact` und `search_contacts` lesen nur Mock-Systeme. `create_ticket` schlägt nur vor. Zielsysteme, Werkzeuge, Rechte und Entscheider legt der Code fest, nicht das Modell.
- Grenzen je Lauf: 6 Modellanfragen, 10 Tool-Aufrufe, 2.000 Ausgabe-Tokens je Antwort und 1 Vorschlag (Entwurfswerte; außer beim Vorschlag einstellbar).
- Verwendet wird nur eine vollständige Antwort mit höchstens einem gültigen Vorschlag. Wurde sie am Token-Limit abgeschnitten oder enthält sie weitere Aktionen, auch ungültige, übernimmt ein Mensch.
- Jede Modellanfrage wird nur einmal gesendet (`AWS_MAX_ATTEMPTS=1`, im Code gesetzt). Ohne diese Grenze sendete botocore sie im Test nach einer Zeitüberschreitung dreimal, gezählt und protokolliert wurde nur ein Aufruf. Der Provider von Pydantic AI hat dafür keine Einstellung.
- Der API-Schlüssel liegt im eigenen Volume `bedrock_secrets`. Schreiben kann nur der kurzlebige Dienst `bedrock-key` mit verdeckter Eingabe. Von den laufenden Diensten bindet nur `api` das Volume ein, und zwar nur lesend. Der Schlüssel wird für jeden Lauf neu gelesen. `bedrock-check` prüft Region, Zielregionen und Aufbewahrung, ohne ein Modell aufzurufen.
- Je Modellaufruf werden Modell, Dauer, Tokens und eine Kostenschätzung in USD gespeichert. Unbekannte Werte sind `NULL`, nie 0.

**Alternativen:** das vollständige Paket `pydantic-ai`; das erst am 30.11.2026 erschienene `boto3` 1.44.15; Schlüssel in `.env` (laut CLAUDE.md ausgeschlossen) oder im gemeinsamen Secrets-Volume (auch für `mocks` lesbar).

**Folgen:**
- Im echten Test am 02.12.2026 mit Haiku 4.5 geprüft: die IAM-Policy (nach der Korrektur in `docs/BEDROCK.md`), das Auslesen von Profilzielen und Aufbewahrung mit dem API-Schlüssel, Anfragen mit abgeschaltetem Thinking und die Preisschätzung für das EU-Profil von Haiku 4.5.
- Weiter ungeprüft: ob die Rechte am Standardprojekt (`project/*`) nötig sind, ein echter Aufruf von Haiku 5.5 (Kontingent im Konto 0) und dessen Preisschätzung. Laut Angebot kostet Haiku 5.5 im EU-Profil 0,11 und 0,55 USD je Million Tokens.
- Der kurzlebige Schlüssel ist nur für den Test gedacht. Wie sich die App im Dauerbetrieb bei AWS anmeldet, wird später entschieden.

**Nachtrag (10.12.2026, Entscheidung 0062):** Neben Bedrock gibt es Claude über Google Vertex AI, nur mit dem Endpunkt `eu`. Wie bei Bedrock sendet die App jede Anfrage nur einmal (`max_retries=0`). Neu sind die Pakete `anthropic` und `google-auth`.
