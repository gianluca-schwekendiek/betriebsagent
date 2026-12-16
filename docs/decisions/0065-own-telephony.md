# 0065 Eigene Telefonie mit SIP-Trunk, Asterisk und Pipecat

Datum: 15.12.2026 · Status: angenommen (Stufe A von M10, Schritt 1) · Meilenstein 10 · ergänzt 0038 und 0039

**Kontext:** Bisher wandelt sipgate Flow Sprache in Text und zurück (0038). Du willst volle Kontrolle über Spracherkennung, Sprachausgabe, Datenflüsse und Kosten und den Agenten mit deiner eigenen Stimme sprechen lassen. sipgate Flow kennt für ElevenLabs kein eigenes Konto und listet nur vorgegebene Stimmen ([TTS Providers](https://flow.sipgate.io/api/tts-providers.md)); eine eigene Stimme ginge nur über eigenes Audio mit der Aktion `audio` ([Audio Action](https://flow.sipgate.io/api/actions/audio.md)). Dazu kommt der Preis von sipgate Flow (ab 249,95 € netto im Monat). Am 15.12.2026 hast du Variante D gewählt (Telefonie ohne sipgate Flow), darin D1, „wenn die Qualität super ist“, Amazon Transcribe für die Spracherkennung, sipgate Flow als umschaltbaren Weg und die Änderung der Regeln in `CLAUDE.md`.

**Entscheidung:**
- **Aufbau (D1):** Rufnummer → SIP-Trunk (für die Tests sipgate trunking) → Telefonanlage Asterisk (Dienst `pbx`, Konfiguration in `ops/asterisk/`) → Voice-Gateway `voicegw` (Pipecat) → Text-Ereignisse an `api`.
  - Asterisk gibt das Audio eines Anrufs über seinen WebSocket-Kanal an `voicegw` (ab Asterisk 22.6.0, 23.0.0, 21.11.0 und 20.16.0, [Doku](https://docs.asterisk.org/Configuration/Channel-Drivers/WebSocket/)).
  - `voicegw` nutzt Pipecat für Sprechpausen, Sprecherwechsel, Dazwischenreden und die Sprachdienste. Den Adapter zu Asterisk schreiben wir selbst; der Pipecat-Adapter dafür ist eine Community-Integration, die Pipecat nicht testet ([Doku](https://docs.pipecat.ai/api-reference/server/services/serializers/asterisk.md)).
- **Vertrag zu `api`:** `voicegw` spricht mit `api` dasselbe Text-Protokoll wie sipgate Flow: Ereignisse `session_start`, `user_speak`, `dtmf_received`, `user_input_timeout`, `assistant_speech_ended`, `session_end`, Aktionen `speak`, `transfer`, `hangup`. Ansage, Einwilligung, HMAC der Rufnummer, Wartezeilen, Übergabe, Löschung und die Agent-Aufgabe `phone` bleiben in `app/channels/phone.py`.
  - `PHONE_PROVIDER` wählt `sipgate-flow` oder `own`. sipgate Flow, der Tunnel (0039) und ihre Doku bleiben gültig.
  - Der Endpunkt für `voicegw` ist nur im internen Netz erreichbar und mit eigenem Token geschützt.
- **Sprachdienste**, nur in `voicegw` (Ausnahme zur Regel „Modellaufrufe nur in `agent`“, wie bei `mail-bridge`). Antworten erzeugt weiter nur das Modul `agent`.
  - Spracherkennung: Amazon Transcribe Streaming in Frankfurt, über die vorhandene AWS-Identität des Servers.
  - Sprachausgabe: ElevenLabs mit deiner Stimme als Professional Voice Clone (ab Plan Creator, 30 bis 180 Minuten Aufnahmen, Prüfung der eigenen Stimme; [Doku](https://elevenlabs.io/docs/eleven-creative/voices/voice-cloning/professional-voice-cloning)). Feste Zeilen (Ansage, Wartezeilen, Abschied) werden einmal erzeugt und zwischengespeichert.
  - Rückfall bei Ausfall oder Zeitüberschreitung von ElevenLabs: Amazon Polly in Frankfurt.
  - Sprechpausen und Sprecherwechsel: Silero VAD und Smart Turn von Pipecat, lokal ohne Netz.
  - AWS und ElevenLabs sind Modellanbieter wie Bedrock, keine Geschäftssysteme; die Regel „Fremdsysteme nur über n8n“ gilt für sie nicht.
- **Übergabe an einen Menschen:** Asterisk wählt die Übergabenummer selbst über den Trunk und verbindet beide Gespräche. Das braucht keine Weiterleitung per SIP REFER beim Anbieter, belegt aber einen zweiten Kanal am Trunk.
- **Kein Audio:** Asterisk zeichnet nicht auf, `voicegw` schreibt kein Audio auf die Festplatte und nicht ins Log. Gespeichert wird wie bisher nur das Transkript nach der Einwilligung.
- **Absicherung:** SIP und RTP nur vom Anbieter (Firewall auf dem VPS), ausgehend nur zur Übergabenummer, eine Grenze für gleichzeitige Anrufe. Zugangsdaten des Trunks und der ElevenLabs-Schlüssel kommen über eigene Dienste in Volumes, wie bei Bedrock und Slack.
- **Qualitätsgrenze (Go/No-Go), am 15.12.2026 festgelegt.** Gemessen mit den 15 Telefon-Skripten des Benchmarks über echte Anrufe:

  | Kriterium | Grenze |
  | --- | --- |
  | Antwortzeit vom Ende des Anrufer-Satzes bis zum ersten hörbaren Wort, Wissensfrage mit Modell | Median ≤ 2,0 s, p95 ≤ 3,0 s |
  | Anteil von `voicegw` daran (Spracherkennung fertig, Sprachausgabe bis zum ersten Audio) | Median ≤ 0,8 s |
  | Wortfehlerrate der Spracherkennung am Telefon (8 kHz) | ≤ 10 % |
  | Einwilligung „Ja“, „Nein“ oder Taste richtig erkannt | 100 %; eine Nachfrage zählt als richtig, ein falsches Ja nie |
  | Sprecherwechsel: der Agent fällt nicht ins Wort | ≥ 90 % der Fragen |
  | Dazwischenreden stoppt die Ausgabe | ≤ 0,3 s |
  | Stimme | Hörtest durch dich: „super“ |
  | Stabilität | 20 Testanrufe ohne Abbruch, Übergabe in allen Fällen |

  Wird eine Grenze verfehlt, legt Claude Code die Messwerte vor, und du entscheidest: nachbessern (etwa ElevenLabs Scribe statt Transcribe), D2 oder bei sipgate Flow bleiben.
- **Reihenfolge in M10:** 1. Doku und Regeln. 2. Prototyp auf dem VPS mit Test-Trunk, Transcribe und ElevenLabs, Messung und Go/No-Go (Kosten nur nach deiner Freigabe, nur Testdaten). 3. Ausbau mit Tests: Vertrag, `PHONE_PROVIDER`, Geheimnisse, Mock-Sprachdienste, SIP-E2E in der CI. 4. Datenschutz-Doku, Härtung der Firewall, Abnahme.

**Alternativen:**
- D2, LiveKit Server mit LiveKit SIP und LiveKit Agents (Apache-2.0): vier Dienste mit Redis; die Weiterleitung per REFER hängt am Anbieter; das volle Modell für Sprecherwechsel läuft nur über LiveKit Inference, lokal nur `v1-mini` ([Doku](https://docs.livekit.io/agents/logic/turns/turn-detector.md)).
- D3, Pipecat direkt per SIP (baresip): REFER braucht laut Doku eine Telefonanlage und keinen Carrier-Trunk, die Übergabe wäre ungelöst ([Doku](https://docs.pipecat.ai/api-reference/server/services/transport/sip.md)).
- B, sipgate Flow mit eigener Stimme über die Aktion `audio`: weniger Kontrolle, die Kosten von sipgate Flow bleiben.
- ElevenLabs Agents per SIP-Trunk mit eigenem LLM: Gesprächsführung und Daten lägen bei ElevenLabs; die EU-Region und feste SIP-Adressen gibt es nur im Enterprise-Plan ([Doku](https://elevenlabs.io/docs/eleven-agents/phone-numbers/sip-trunking)).
- Spracherkennung mit ElevenLabs Scribe (EU nur im Enterprise-Plan) oder lokalem Whisper (Annahme: auf dem Server ohne GPU zu langsam).

**Folgen:**
- Auf dem VPS werden SIP (5060, 5061) und ein RTP-Bereich geöffnet. Der lokale Tunnel (0039) leitet nur HTTPS weiter; echte Anrufe über die eigene Telefonie gehen nur auf dem Server. Lokal und in der CI prüft ein SIP-Testclient im internen Netz.
- Der Server ist ein CAX21 mit arm64 (0042): Asterisk braucht ein eigenes Image für arm64.
- Datenschutz: ElevenLabs speichert ohne Enterprise-Plan in den USA, die Antworttexte des Agenten gehen also dorthin; die EU-Speicherung gibt es nur im Enterprise-Plan ([Doku](https://elevenlabs.io/docs/overview/administration/data-residency)). Der Text vor der Einwilligung („Ja“ oder „Nein“) läuft durch Transcribe, wie bisher durch sipgate. Verträge zur Auftragsverarbeitung mit ElevenLabs und dem Trunk-Anbieter stehen in der Checkliste des Plans.
- Kosten: Trunk, ElevenLabs-Plan und Transcribe je Minute statt des Minutenpakets von sipgate Flow; Werte noch offen.
- Neue Abhängigkeiten (Pipecat, Asterisk) werden mit Zweck, Lizenz und Alternative im Vorschlag des jeweiligen Schritts vorgelegt. Pipecat steht unter BSD-2-Clause; Asterisk unter GPLv2 (Annahme, ungeprüft) und läuft unverändert als eigener Dienst.
- Ungeprüft bis zum Prototyp:
  - ob Transcribe Streaming `de-DE` in Frankfurt anbietet
  - ob sipgate trunking TLS, SRTP und REFER unterstützt und seine IP-Bereiche veröffentlicht
  - der Preis von sipgate trunking (laut sipgate 30 Tage kostenlos mit 5 Testrufnummern und 60 Minuten)
  - ob Silero VAD und Smart Turn auf arm64 schnell genug sind und Deutsch gut erkennen
  - ob ElevenLabs den Zero Retention Mode ohne Enterprise-Plan anbietet
  - ob es ein offizielles Asterisk-Image gibt

**Nachtrag (16. und 17.12.2026, per Dialog, Schritt 2):**
- **Anschluss für den Prototyp:** ohne Telefonnetz, auf deinen Wunsch ohne sipgate und ohne feste Kosten in der Entwicklung. Du rufst mit einer SIP-App vom iPhone direkt den Asterisk auf dem Server an: TLS auf Port 5061, Anmeldung mit langem Zufallspasswort, Audio per SRTP, in der App A-law mit 8 kHz wie im Telefonnetz. Ohne Trunk gibt es keinen Weg ins Telefonnetz. Die Ports sind nur für die Messung offen.
  - Die Übergabe geht im Test an eine interne Nebenstelle von Asterisk, die einen Ton spielt und auflegt.
  - Der Weg durchs Telefonnetz wird später gemessen, sobald eine Rufnummer gewählt ist. Geprüft und vorerst nicht gewählt:
    - dus.net DUStel starter (Rufnummer 14,90 € im ersten Jahr) und dus.net business flex (ab 10,02 € netto im Monat, ausdrücklich für KI-Telefonassistenten beworben, [dus.net](https://www.dus.net/de/ki-telefonassistent))
    - easybell Call start (Privattarif, nicht für gewerbliche Nutzung vorgesehen)
    - fonial Free (seit 01.04.2026 nicht mehr buchbar)
    - sipload free (nicht für Telefonanlagen vorgesehen)
- **Sprachausgabe im Prototyp:** eine dauerhafte Stimme aus der Voice Library von ElevenLabs auf Flash v2.5 (Plan Starter), weil die Standardstimmen am 31.12.2026 enden ([ElevenLabs](https://elevenlabs.io/docs/help-center/product/voices/my-voices/what-are-default-voices)). Deine eigene Stimme (Professional Voice Clone, ab Creator) folgt vor dem Hörtest.
- **Prototyp:** Asterisk 22.12.0 LTS, gesteuert über ARI. Er läuft auf dem Branch `m10-phone-prototype`, auf dem Server gebaut, in einem eigenen Compose-Projekt neben dem Stack, und wird nach der Messung abgebaut. `api` bleibt unverändert: `voicegw` nutzt intern den vorhandenen Endpunkt des Telefons.
