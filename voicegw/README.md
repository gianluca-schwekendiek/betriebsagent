# voicegw: Prototyp der eigenen Telefonie

Meilenstein 10, Schritt 2 (Entscheidung 0065 mit Nachtrag). Der Prototyp misst, ob die eigene Telefonie die Qualitätsgrenzen aus 0065 hält. Er läuft als eigenes Compose-Projekt `voiceproto` neben dem Stack und wird nach der Messung abgebaut.

```mermaid
flowchart LR
  P["iPhone mit SIP-App"] -- "TLS 5061, SRTP" --> X["pbx<br/>Asterisk 22.12.0"]
  X -- "ARI, Audio über WebSocket" --> V["voicegw<br/>Pipecat"]
  V -- "Text-Ereignisse wie sipgate Flow" --> A["api<br/>/api/phone/sipgate"]
  V -- "Sprache zu Text" --> T["Amazon Transcribe<br/>Frankfurt"]
  V -- "Text zu Sprache" --> E["ElevenLabs<br/>Rückfall Amazon Polly"]
```

- **Ohne Telefonnetz:** Das iPhone ruft per SIP-App direkt den Asterisk an. Es gibt keinen Trunk, also keinen Weg ins Telefonnetz.
- **`api` bleibt unverändert:** `voicegw` nutzt intern den vorhandenen Endpunkt des Telefons mit dem Webhook-Token.
- **Kein Audio wird gespeichert.** Das Log von `voicegw` enthält nur Zeiten und Ids, keinen Text und keine Rufnummer.
- **Nebenstellen:** `100` ist der Agent. `700200` ist die Test-Nebenstelle für die Übergabe; sie spielt einen Ton und legt auf. Das Telefon meldet sich als `7001` an.

## Prüfungen lokal

Wo: dein PC, Projektordner. Shell: PowerShell.

```powershell
docker compose run --rm --no-deps --entrypoint sh dev -c "cd voicegw && UV_PROJECT_ENVIRONMENT=/tmp/vgw uv sync --locked -q && /tmp/vgw/bin/pytest -q && /tmp/vgw/bin/mypy"
```

Erwartet: alle Tests `passed`, `Success: no issues found`.

## Einstellungen in `.env` des Prototyps

Die Datei liegt nur auf dem Server neben `compose.voice.yml` und nie im Repository.

| Schlüssel | Bedeutung |
| --- | --- |
| `PBX_PUBLIC_ADDRESS` | öffentliche IP des Servers, für SIP und RTP hinter Docker |
| `PBX_TLS_CERT`, `PBX_TLS_KEY` | Zertifikat und Schlüssel der Domain aus dem Volume von Caddy, unter `/caddy-data/caddy/certificates/…` |
| `ELEVENLABS_VOICE_ID` | Id der Stimme aus der Voice Library |
| `VOICEGW_FORCE_ELEVENLABS_FAILURE` | `1` nur für den Messanruf mit erzwungenem Ausfall |

In `.env` des Stacks muss für die Übergabe `PHONE_TRANSFER_NUMBER=700200` stehen, dazu `PHONE_CALLER_ID_NAME` und `PHONE_CALLER_ID_NUMBER` (6 bis 15 Ziffern).

## Messung

Der Anrufzettel steht in [measurement/call_sheet.json](measurement/call_sheet.json). Ausgewertet wird mit `python -m voicegw.evaluate`; die Eingaben stehen im Kopf von [evaluate.py](voicegw/evaluate.py). Logs und Export bleiben auf dem Server und werden danach gelöscht.
