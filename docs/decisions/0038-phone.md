# 0038 Telefon über sipgate Flow

Datum: 03.12.2026 · Status: angenommen (Stufe A von M7) · Meilenstein 7 · ergänzt 0026, 0030, 0031 und 0039

**Kontext:** M7 bringt den dritten Kanal: eingehende Anrufe über sipgate Flow. Ein Anruf beginnt mit Ansage, Einwilligung und Auskunft aus dem Wissen; auf Wunsch übergibt er an einen Menschen. sipgate wandelt Sprache in Text und zurück, der Core sieht nur Text-Ereignisse. Anrufer gelten als extern und sehen nur öffentliche Inhalte (CLAUDE.md). Am 03.12.2026 hast du die Stufe A freigegeben: Tunnel über Tailscale Funnel (0039), erst bauen und den sipgate-Zugang parallel klären, auch Ticket-Vorschläge, Transkripte für Mitarbeiter und Leitung im Support. Bei allen anderen Punkten galten die empfohlenen Varianten.

**Entscheidung:**
- **Anbindung über HTTP-Webhook** `POST /api/phone/sipgate` (Variante A, nicht WebSocket):
  - Das gemeinsame Geheimnis kommt im Header `X-API-TOKEN`. `api` liest es bei jeder Anfrage aus dem Volume `sipgate_secrets` und vergleicht in konstanter Zeit.
  - Ohne Token ist der Endpunkt aus und antwortet mit 404. Ein falsches Token ergibt 401, ein Body über 64 KB 413, ein Inhalt, der kein Ereignis ist, 400.
  - Sitzung und CSRF gelten hier nicht. Die Antwort ist ein Array von Aktionen, oder 204 ohne Aktion.
  - Das Token erzeugt `docker compose run --rm sipgate-key` und zeigt es einmal an.
- **Fester Ablauf im Code** (`app/channels/phone.py`). Der Zustand liegt in `channels.phone_calls`, deshalb übersteht ein Anruf einen Neustart von `api`. Jedes Ereignis sperrt die Zeile seines Anrufs.
  1. Ansage in der Reihenfolge Begrüßung, KI-Hinweis, Datenschutz-Satz (`PHONE_PRIVACY_REFERENCE`), Einwilligungsfrage. Sie ist nicht unterbrechbar (`barge_in: none`) und kommt mit `configure_transcription`.
  2. Die Einwilligung erkennt der Code ohne Modell: „Ja“ oder Taste 1, „Nein“ oder Taste 2. Ein Ja mit Verneinung („Ja, aber speichern Sie nichts“) zählt nie als Ja, ein Ja mit Vorbehalt wird nachgefragt. Ist die Antwort unklar oder bleibt der Anrufer still, fragt der Code einmal nach. Danach gilt: kein Ja heißt Übergabe.
  3. Jeder Satz danach wird ein Vorgang mit dem Gesprächsverlauf, wie im Chat (0031). Es läuft nur eine Frage zur Zeit; spricht der Anrufer dazwischen, hört er eine Wartezeile.
  4. Liegt die Antwort nach `PHONE_WAIT_SECONDS` (3 s, höchstens 4 s, gezählt ab Eingang des Ereignisses) nicht vor, folgt eine Wartezeile. Nach jeder Wartezeile prüft der Code erneut. Nach `PHONE_HOLD_LINES_MAX` (3) Wartezeilen übernimmt ein Mensch. Je Anruf gibt es höchstens `PHONE_QUESTIONS_MAX` (10) Fragen. Bleibt der Anrufer still, fragt der Code einmal nach und verabschiedet sich dann. Alle Werte sind Entwurfswerte.
  5. Übergabe heißt `transfer` an `PHONE_TRANSFER_NUMBER` mit 30 s Timeout. Ohne Nummer, oder wenn die Weiterleitung scheitert, sagt der Agent, dass niemand erreichbar ist, und legt auf.
- **Kanal `phone`:**
  - Die Gespräche liegen in `conversations` und `messages`. Eigentümer ist ein Pseudonym je Anruf (UUID), kein Konto.
  - Ein eigener `ConversationService` hat die Aufgabe `phone`, die Ansage als Hinweis und Antworten mit „Sie“. Gespeichert werden die Sätze des Anrufers und die gesprochenen Antworten; eine Übergabe steht als Vermerk im Verlauf. Feste Zeilen des Ablaufs (Dank, Wartezeilen, Weiterleitung, Abschied) stehen nicht im Transkript.
  - Gesprochen werden nur die Antworten auf die offene Frage. Was später zu einer früheren Frage entsteht, etwa das Ergebnis einer Freigabe, steht nur im Transkript.
  - Der Chat-Dienst folgt nur noch Web und Slack.
- **Agent-Aufgabe `phone`** (Variante P1) hat genau drei Tools:
  - `search_knowledge`: Die Rechte setzt der Code nach der Aufgabe auf `external=True`.
  - `hand_over`
  - `create_ticket` ohne Kontakt: Der Code setzt `contact_id` auf null und hängt „Eingang: Telefon · Vorgang <ID>“ an die Beschreibung.
  - Tickets und Kontakte werden nie gelesen. Dazu kommen ein eigener Prompt (kurz, ohne Markdown), `BEDROCK_MODEL_PHONE` und ein Testmodell.
- **Sprechtext:** Der Code entfernt Kennzeichen wie `[Q1]` (auch „Quelle: [Q1]“), Markdown, Links und unsichtbare Zeichen. Er kürzt auf 600 Zeichen, möglichst am Satzende, und sagt die Titel der Quellen selbst an.
- **Rufnummer** (Variante N2):
  - Gespeichert wird nur ein HMAC-SHA256 mit dem Schlüssel `phone_number_hmac_key` aus `init-secrets`, und erst nach dem Ja. Der Wert dient Auskunft und Löschung je Nummer. Vorher wird die Nummer vereinheitlicht: `+49 …`, `0049 …`, `+49 (0)…` und `0…` ergeben dieselben Ziffern. Annahme: Nationale Schreibweisen sind deutsche Nummern.
  - Eine Rückrufnummer steht nur im Ticket, wenn der Anrufer sie selbst sagt.
- **Freigabe:** Ein Ticket-Vorschlag vom Telefon geht wie bei der Triage an den Support (0026, 0030). Der Anrufer hört „Ich habe Ihr Anliegen aufgenommen. Ein Mitarbeiter prüft es.“
- **Sichtbarkeit:** Den Inhalt von Telefon-Vorgängen sehen im Bereich Support die Rollen Mitarbeiter und Leitung. Andere sehen Status und Freigabe. Die Oberfläche zeigt „Anrufer (Telefon)“.
- **Datenschutz:**
  - `export-person --phone <Nummer>` und `delete-person --phone <Nummer> --yes` finden die Anrufe über den HMAC. Die Löschung legt je Anruf einen Löschauftrag für das Pseudonym an. Gelöscht werden Vorgänge, Freigaben, Gespräch und Anruf.
  - Die Löschfrist gilt auch für Anrufe, auch für Anrufe ohne Einwilligung. Ein Anruf geht mit seinem HMAC, sobald sein Gespräch gelöscht ist und er vor dem Zeitraum begann. Das Gespräch bekommt bei jedem neuen Stand eines Vorgangs eine Nachricht und bleibt so etwa so lange wie seine Vorgänge.
- **Sprachdienste** (Variante S1), über `.env` umstellbar: Kugelaudio, Stimme 963, Sprache `de`; Spracherkennung `SIPGATE_QWEN` mit `de-DE`. Beide laufen bei sipgate ohne Drittanbieter.

**Abweichungen von der Stufe A (bei der Umsetzung):**
- Die Rufnummer kommt nur mit dem ersten Ereignis. Ihr HMAC liegt bis zum Ja im Speicher von `api`, nicht in der Datenbank. Startet `api` zwischen Ansage und Ja neu, fehlt der HMAC; den Anruf erreicht dann nur die Löschfrist.
- Die E2E-Prüfung „Skonto führt zur Übergabe“ ist ersetzt durch „Antworten am Telefon nennen nur öffentliche Quellen“. Grund: Das Testmodell antwortet auf jeden Treffer, und die Vektorsuche mit dem Test-Embedder findet immer ein öffentliches Dokument. Die Suche mit Rechten der Buchhaltung findet das interne Dokument.
- Bestehender Code wurde für den dritten Kanal erweitert, das Verhalten für Web und Slack bleibt gleich:
  - `ConversationService` hat neue Parameter (`task`, `notice`, `render`, `channels`) und die Methoden `follow_conversation` und `undelivered_replies`.
  - `delete_by_owner` und `delete_inactive` löschen auch Anrufe.
  - `delete-person` wartet jetzt auf mehrere Aufträge.
  - Die Sichtbarkeit in `api` kennt Telefon-Vorgänge.
- Caddy entfernt die `Tailscale-*`-Header (aus dem Test zu 0039).
- `api` nimmt nur `X-API-TOKEN` an. Kommt stattdessen `X-API-Key`, steht im Log ein Hinweis ohne den Wert (Widerspruch in der sipgate-Doku).

**Review (03.12.2026, lesender Subagent):** Behoben, jeweils mit Test und Gegenprobe:
- „Ja, aber speichern Sie nichts“ galt als Einwilligung.
- Die Antwort auf eine frühere Frage, etwa ein Ergebnis nach der Freigabe, wurde bei der nächsten Frage gesprochen; eine Ablehnung hätte den Anrufer weitergeleitet.
- `0151 …` fand einen Anrufer nicht, der als `49151 …` gespeichert war.
- Die Löschfrist löschte den HMAC vor Vorgang und Gespräch.
- Die Wartezeit zählte erst nach dem Speichern der Frage, und `PHONE_WAIT_SECONDS` erlaubte 4,5 s.
- Der Rückbau der Migration ließ die Freigaben von Telefon-Vorgängen stehen.

Offen aus dem Review:
- Am 04.12.2026 mit laufendem Tunnel geprüft, es traf zu: Geräte im Tailnet erreichten über `phone-tunnel` (Userspace-Modus im Netz von Caddy) alle Ports von Caddy, auch die auf `127.0.0.1`, also Admin-API 2019, Web-UI 8443 und den Listener 8081. Am selben Tag behoben: Der Tunnel hat ein eigenes Netz, im Nachtest sind diese Ports aus dem Tailnet zu (0039).
- Stürzt `api` genau zwischen dem Speichern von „wartet“ und dem Speichern der Frage ab, hört der Anrufer nur noch Wartezeilen bis zur Übergabe; schweigt er, passiert nichts, bis er auflegt.
- Jede Zustellung hält kurz zwei Datenbankverbindungen; bei vielen gleichzeitigen Anrufen reicht der Pool nicht. Für Phase 1 hingenommen.
- Wiederholt sipgate ein Ereignis, wird ein wiederholter Satz zur neuen Frage (Ungeprüft, ob sipgate wiederholt).

**Alternativen:**
- B WebSocket: Die Absicherung beim Handshake ist nicht dokumentiert, es braucht ein neues Paket, und ein Neustart von `api` beendet den Anruf.
- P2, alle vier Ticket-Aktionen: Eine genannte Ticketnummer ist ungeprüft, das öffnet Social Engineering.
- N1, die Nummer im Klartext.
- S2 Azure: ein Drittanbieter.

**Folgen:**
- Kosten: sipgate Flow gibt es nur als Minutenpaket, ab 249,95 € netto im Monat ([sipgate.de/flow](https://www.sipgate.de/flow)). Das liegt über dem Budget; du entscheidest vor dem Echtbetrieb.
- Ungeprüft bis zum echten Testanruf:
  - der Header-Name `X-API-TOKEN`
  - ob `configure_transcription` in der Antwort auf `session_start` greift
  - ob SIPGATE_QWEN Deutsch gut erkennt
  - ob `hangup` erst nach der Ansage kommt (der Code wartet dafür auf `assistant_speech_ended`)
  - die Felder von `transfer`
  - das Format unterdrückter Nummern
  - ob sipgate Ereignisse wiederholt
- Der Datenschutz-Satz der Ansage ist ein Platzhalter. Die echte Datenschutzseite folgt vor dem Echtbetrieb (Checkliste im Plan).
- Echte Testanrufe nur mit `TICKET_SYSTEM=mock-tickets`; sonst entsteht ein Ticket in Jira.
- Der Rückbau der Migration 0013 löscht alle Anrufe, Telefon-Gespräche und Telefon-Vorgänge.
