# 0054 Modellwahl im Chat und bei Testanfragen

Datum: 07.12.2026 · Status: angenommen (Stufe A vom 07.12.2026, PR A `model-choice`) · ergänzt 0028 und 0034

**Kontext:** Die Chatseiten sollen wie gängige KI-Chats eine Modellwahl in der Eingabebox haben. Bisher legt der Server das Modell je Aufgabe fest (0028), und die erlaubten Modelle sieht nur ein Admin (0034, 0046).

**Entscheidung (deine Wahl im Dialog):**
- **Wer wählt:** Alle, die chatten und Testanfragen stellen dürfen (Mitarbeiter und Leitung im Support, 0026). Wählbar sind die Modelle aus `BEDROCK_ALLOWED_MODELS`, die in der EU bleiben (0052). Damit gilt weiter: Ein Modell kommt nur nach einem Benchmark-Lauf in die Liste (0041, `docs/PLAN.md`).
- **Ohne echte Modelle** (Modus `scripted` oder `disabled`) gibt es keine Auswahl.
- **Geltung:** Die Wahl gilt je Chat. Sie geht mit jeder Nachricht mit und bleibt am Chat, bis man sie ändert. Eine Testanfrage nimmt ihre Wahl in ihren Vorgang mit. Keine Wahl heißt: das Modell der Aufgabe, wie bisher.
- **Prüfung:** Die API prüft die Wahl beim Empfang (sonst 422 „Dieses Modell kann nicht gewählt werden.“). Der Lauf prüft sie noch einmal. Steht das Modell inzwischen nicht mehr in der Liste, etwa nach einem Neustart mit neuer Liste, nimmt der Lauf das Modell der Aufgabe.
- **Sichtbar:**
  - `GET /api/models` nennt die Auswahl und das Standardmodell von `triage` und `support`.
  - Jede Antwort, jeder Vorschlag und jede Übergabe des Modells im Chat nennt das Modell, das sie geschrieben hat.
  - Welches Modell lief, steht wie bisher im Vorgang und bei jedem Modellaufruf im Verlauf.
- **Speicher:**
  - `channels.conversations.model`: die Wahl für die nächste Nachricht;
  - `channels.messages.model`: das Modell einer Antwort;
  - `workflows.cases.requested_model`: die Wahl, auch für einen Lauf nach einem Neustart.
  - DBOS bekommt weiter nur die ID des Vorgangs, die Workflows ändern sich nicht.
- **Kanäle ohne Auswahl:** Slack und Telefon wählen nichts, dort gilt das Modell der Aufgabe.

**Alternativen:**
- Nur Leitung und Admin wählen lassen.
- Eine eigene, von Admins gepflegte Liste „für Nutzer wählbar“.
- Die Wahl je Nachricht statt je Chat.
- Die Wahl je Konto merken (Teil von Export und Löschung).

**Folgen:**
- Die Tagesgrenze gilt gemeinsam für alle Modelle und Personen. Für ein Modell ohne Preis in der Preistabelle schätzt die App mit dem Ersatzpreis (Haiku 4.5, 0032).
- Wird dieselbe Nachricht mit derselben `request_id` und anderem Modell noch einmal gesendet, gilt sie als Wiederholung; die erste Wahl bleibt.
- Die Modellnamen für die Anzeige stehen in `app/agent/providers.py`; ein Modell ohne Namen zeigt seine ID.
- Die Weboberfläche mit der Auswahl in der Eingabebox folgt mit PR B (`chat-pages`).

**Nachtrag (10.12.2026, Entscheidung 0062):** Wählbar sind die Modelle aus `AGENT_ALLOWED_MODELS` (früher `BEDROCK_ALLOWED_MODELS`), auch Claude über Vertex AI, etwa „Claude Sonnet 5.5 (Vertex)“.
