# 0052 Modelle direkt in Frankfurt (OpenAI)

Datum: 06.12.2026 · Status: angenommen · nach Meilenstein 9 · erweitert die Modell-Regel aus dem Plan und 0041

**Kontext:** Du willst geeignete OpenAI-Modelle im Benchmark und, falls sie sich bewähren, im Betrieb. Alles muss DSGVO-konform sein. Auf Bedrock hat OpenAI kein EU-Inferenzprofil. Geprüft am 06.12.2026 vom Server aus, ohne Modellaufruf, und in der AWS-Doku:
- GPT-5.5 und GPT-5.4 gibt es in der EU nur über das globale Profil (`global.`), also mit Zielen auch außerhalb der EU. Sie bleiben deshalb ausgeschlossen.
- gpt-oss-120b und gpt-oss-20b laufen direkt in Frankfurt (`openai.gpt-oss-120b-1:0`, `openai.gpt-oss-20b-1:0`) über Converse; Abo `AVAILABLE`.
- Laut AWS gibt Bedrock Prompts und Antworten nicht an die Modellanbieter weiter ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/data-protection.html)).

**Entscheidung (06.12.2026, per Dialog, Variante V2):**
- Ein Modell darf genutzt werden, wenn es ein EU-Inferenzprofil ist (`eu.`) oder ein Modell eines Anbieters aus `IN_REGION_PROVIDERS` (`app/agent/providers.py`) ohne geografisches Präfix. Das gilt für die App und für den Benchmark. Die Liste enthält nur `openai`.
- Ein Aufruf ohne Präfix läuft in der Region des Aufrufs. Die ist fest Frankfurt (`eu-central-1`, `_ALLOWED_REGIONS`), die Daten bleiben also dort.
- In die App kommt ein Modell weiter erst nach einem Benchmark-Lauf über `BEDROCK_ALLOWED_MODELS`.
- `bedrock-check` meldet für ein solches Modell `destinations: eu-central-1 (in-region)` und den Abo-Status, statt die Ziele eines Profils zu lesen.
- IAM: Ein eigener Block erlaubt die gpt-oss-Modelle nur als Foundation Model in `eu-central-1` (`docs/BEDROCK.md`, Abschnitt 8).

**Alternativen:**
- V1, eine feste Liste von Modell-IDs: Jedes neue Modell ist eine Codeänderung.
- Kein OpenAI: Es blieben nur Modelle mit EU-Profil.

**Folgen:**
- Ein neues OpenAI-Modell in Frankfurt ist ohne Codeänderung erlaubt. Die Prüfung im Review entfällt; ins Spiel kommt es trotzdem nur über `BENCHMARK_MODELS` oder `BEDROCK_ALLOWED_MODELS`.
- Ungeprüft: Werkzeug-Aufrufe über Converse. AWS nennt sie für gpt-oss nur auf `bedrock-mantle`; der Benchmark misst es.
- Ungeprüft: Ob Denktext aus den eigenen Blöcken von gpt-oss in Antworten gelangt. Pydantic AI trennt diese Blöcke ab; der Benchmark zeigt es wie beim `<thinking>` von Nova Pro.
- AWS garantiert gpt-oss nur bis zum 05.08.2026 („EOL no sooner than“). Das Datum ist vorbei, eine Abkündigung ist also jederzeit möglich, mit Vorlauf.

**Nachtrag (10.12.2026, Entscheidung 0062):** Für Vertex AI gilt analog nur der Endpunkt `eu`, der in EU-Staaten bleibt. Einen Endpunkt nur für Frankfurt gibt es für Claude 5.5 dort nicht.
