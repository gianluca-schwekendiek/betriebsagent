# 0062 Google Vertex AI als zweiter Modellanbieter

Datum: 10.12.2026 · Status: angenommen · ändert die Modell-Regel aus CLAUDE.md und dem Plan, ergänzt 0023, 0028, 0045, 0052 und 0054

**Kontext:** Bisher laufen alle Modellaufrufe über AWS Bedrock. Die Claude-5.5-Modelle gibt AWS dem Konto nicht frei: Haiku 5.5 bleibt bei Kontingent 0, die Erhöhung hat AWS am 07.12.2026 abgelehnt, und Sonnet 5.5 und Opus 5.5 lehnt AWS ebenso ab (STATUS). Du willst Google Vertex AI als zweiten Anbieter. Gelesen am 10.12.2026 in der Doku von Google und Anthropic:
- **Endpunkte:**
  - Claude Opus 5.5, Sonnet 5.5 und Haiku 5.5 gibt es bei Vertex nur über `global`, `us` und `eu`.
  - `eu` hält die Daten in EU-Staaten, ohne UK und Schweiz. Partnermodelle speichern ruhende Daten im gewählten Multi-Region-Bereich.
  - Einen Endpunkt nur für Frankfurt gibt es für diese Modelle nicht. Haiku 4.5 gibt es nur in `europe-west1` und `global`.
- **Aufschlag:** Multi-Region-Endpunkte kosten bei Claude 10 % mehr als `global`, wie der EU-Aufschlag bei Bedrock.
- **Protokoll:** Laut Google speichert Vertex Prompts dieser Claude-Modelle nicht 30 Tage zur Missbrauchsprüfung, eine ZDR-Anmeldung ist nicht nötig. Prompt-Caching ist ein Wunsch je Anfrage, das Protokoll von Anfragen und Antworten ist ab Werk aus.
- **Training:** Google trainiert ohne Erlaubnis nicht mit Kundendaten.
- **Anmeldung:**
  - Google rät von Schlüsseln für Dienstkonten ab.
  - Workload Identity Federation mit X.509 ist seit 07.05.2025 GA: Der Server tauscht sein Client-Zertifikat per mTLS gegen ein kurzlebiges Token.
  - EC P-256 ist erlaubt, ein Zertifikat gilt höchstens 390 Tage. Unser Server-Zertifikat aus 0045 erfüllt beides.

**Entscheidung (10.12.2026, Stufe A per Dialog):**
- **Wahl je Modell:** Bedrock und Vertex laufen nebeneinander. Jede Aufgabe, die Chat-Wahl (0054) und der Benchmark nehmen ein erlaubtes Modell eines der beiden Anbieter. Es gibt kein Ausweichen bei Ausfall.
- **Nur Claude:** Vertex-Modelle heißen `vertex:<Ort>:<Modell>`, etwa `vertex:eu:claude-sonnet-5-5`. Bedrock-IDs bleiben, wie sie sind.
- **EU-Regel:**
  - Bei Vertex ist nur der Ort `eu` erlaubt, nur für Modelle `claude-…`.
  - `global`, `us`, jede Einzelregion und jede andere Form lehnt die App beim Start ab, wie `global.` bei Bedrock.
  - Den Endpunkt `aiplatform.eu.rep.googleapis.com` legt der Code fest. Keine Umgebungsvariable des SDK kann ihn ändern.
- **Neutrale Namen:**
  - Modus `AGENT_MODEL_MODE=live` statt `bedrock`.
  - `AGENT_MODEL`, `AGENT_MODEL_<AUFGABE>` und `AGENT_ALLOWED_MODELS` statt der Namen mit `BEDROCK_`.
  - Die alten Namen und der Modus `bedrock` gelten weiter, solange der neue Name leer ist. Der Server startet also ohne Änderung an der `.env`.
- **Anmeldung (0023, 0045):**
  - **Lokal:** eine Datei mit Zugangsdaten im Volume `vertex_secrets` (`VERTEX_AUTH=credentials_file`). Neue Daten wirken ohne Neustart.
    - Entweder dein Google-Konto über ADC, mit dem Werkzeug `vertex-login`.
    - Oder der Schlüssel eines Dienstkontos, mit `vertex-key`.
    - Andere Arten von Zugangsdaten lehnt die App ab, etwa eine Konfiguration, die ein Programm startet.
  - Auf dem Server Workload Identity Federation mit dem vorhandenen Server-Zertifikat: `aws-identity configure-google` schreibt die Konfiguration für google-auth, `VERTEX_AUTH=workload_identity`. Eine Erneuerung mit `renew` gilt für beide Anbieter.
- **Aufruf:**
  - `AnthropicModel` von Pydantic AI mit dem `AsyncAnthropicVertex` des SDK von Anthropic.
  - Ein Versuch je Aufruf (`max_retries=0`), dieselben Grenzen für Anfragen, Tools und Ausgabe-Tokens.
  - Kein Prompt-Caching, keine Websuche, kein Batch.
- **Kosten:**
  - Der Preis kommt wie bisher aus der Preistabelle von Pydantic AI, für Vertex mit 10 % Aufschlag.
  - Fehlt ein Preis, gelten die Ersatzpreise. Die Tagesgrenze (0032) zählt beide Anbieter zusammen.
- **Embeddings** bleiben bei Bedrock.
- **Neue Pakete** (am 10.12.2026 mit dieser Stufe A freigegeben):
  - `anthropic` 2.17.0 (Apache-2.0) über das Extra `anthropic` von `pydantic-ai-slim`.
  - `google-auth[requests]` 2.63.3 (Apache-2.0).
  - Nur für das Werkzeug `vertex-login`: das Image `gcr.io/google.com/cloudsdktool/google-cloud-cli` 594.0.0-stable, per Digest fixiert (Apache-2.0, nicht im Produktiv-Image).
  - Folgepakete: docstring-parser, jiter, pyasn1, pyasn1-modules, sniffio.
  - Nur `app.agent` darf `anthropic` und `google` importieren (Import-Vertrag).
- **`vertex-check`:** ruft kein Modell auf. Es holt ein Token, nennt Projekt, Ort und die Vertex-Modelle der Aufgaben und meldet einen Schlüssel aus einem anderen Projekt. `bedrock-check` überspringt Vertex-Modelle.

**Alternativen:**
- **Ein Anbieter je Server:** einfacher, aber Modelle beider Anbieter gingen nicht gleichzeitig.
- **Vertex als Ausweichweg:** braucht Regeln gegen doppelte Aufrufe und für die Kostengrenze.
- **Auch Gemini:** braucht `google-genai`. Bei manchen Gemini-Modellen protokolliert Google Prompts bis zu 30 Tage, außer mit einer Ausnahme.
- **Anmeldung:**
  - überall ein Schlüssel: Google rät davon ab
  - überall ein Zertifikat: mehr Einrichtung bei Google, mit einer zweiten CA für lokal
- **Eigener Code für die REST-API von Vertex:** Anmeldung und Format müssten wir selbst pflegen.

**Folgen:**
- **Thinking:** `thinking=False` setzt Pydantic AI je Modell um.
  - Bei Sonnet 5.5 sendet es `between_tools`: kein Denken vor der Antwort, kurze Notizen zwischen Tool-Aufrufen kommen als Denkblöcke.
  - Bei Opus 5.5 lässt sich Denken nicht abschalten. Es denkt dann adaptiv mit dem geringsten Aufwand. Das kostet Tokens, der Benchmark zeigt wie viele.
- **Einrichtung bei Google:** Jedes Modell muss im Model Garden freigeschaltet werden. Das Dienstkonto oder der Pool braucht `roles/aiplatform.user` (`docs/VERTEX.md`).
- **Ungeprüft bis zum ersten echten Aufruf:**
  - ob die Standard-Kontingente für `eu` in deinem Projekt gelten
  - ob Vertex Zugriffe direkt aus dem Pool annimmt oder ein Dienstkonto zum Impersonieren braucht
  - ob der Weg mit X.509 bis zu `eu` trägt; das zeigt erst der Server, wie damals bei 0045
- **Preise:** genai-prices nennt für Haiku 5.5 0,50/2,50 USD je Million Tokens. Ob das der Preis bei Vertex ist, ist ungeprüft.
- **Löschen:** Die alten Namen können entfallen, sobald der Server die neuen nutzt. Das braucht eine eigene Entscheidung.

**Nachtrag (10.12.2026, per Dialog):** Dein Projekt sperrt Schlüssel für Dienstkonten. Lokal meldet sich die App deshalb mit deinem Google-Konto an (ADC, `vertex-login`).
- gcloud läuft dafür nur in einem Container. Die Zugangsdaten gehen direkt ins Volume.
- **Rechte:** Das Token hat die Rechte deines ganzen Kontos (Scope `cloud-platform`), nicht nur Vertex AI User in einem Projekt.
- **Verworfen:** ein Zertifikat auch lokal, und ADC mit einem Dienstkonto zum Impersonieren.
- **Ungeprüft:** ob Vertex mit Nutzer-Zugangsdaten ohne Quota-Projekt in der Datei auskommt.
