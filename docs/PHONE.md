# Telefon über sipgate Flow einrichten (Meilenstein 7)

Stand: 03.12.2026. „Du“ meint den Projektinhaber. Wie ein Anruf abläuft, steht in Entscheidung 0038, der Tunnel in 0039.

- **Nie in den Chat, ins Repo oder in `.env`:** der Tailscale-Auth-Key (`tskey-auth-…`) und das sipgate-Token. Den Key gibst du verdeckt mit `docker compose run --rm tailscale-key` ein. Das Token erzeugt `docker compose run --rm sipgate-key` und zeigt es einmal an, nur in deinem eigenen Fenster.
- **Testanrufe nur mit Testdaten:** `AGENT_MODEL_MODE=scripted` (Standard) und `TICKET_SYSTEM=mock-tickets` (Standard). Sonst entsteht ein Ticket in Jira.
- Ungeprüft: die Beschriftungen in der Oberfläche von sipgate. Die Schritte folgen der Doku unter [flow.sipgate.io](https://flow.sipgate.io/llms.txt).

| Angabe | Wert | Geheim? |
| --- | --- | --- |
| Webhook-URL für sipgate | `https://<Hostname>.<Tailnet>.ts.net/api/phone/sipgate` | nein, aber öffentlich erreichbar |
| Gemeinsames Geheimnis (`X-API-TOKEN`) | von `sipgate-key` | **ja** |
| Tailscale-Auth-Key | einmalig, nicht ephemeral, ohne Tags, 1 Tag gültig | **ja** |

## 1. Tailscale vorbereiten (einmalig, im Test vom 03.12.2026 erledigt)

1. Im Tailscale-Konto sind MagicDNS und HTTPS eingeschaltet, und die Policy erlaubt Funnel (`nodeAttrs` mit `"attr": ["funnel"]`, [Doku](https://tailscale.com/kb/1223/funnel)).
2. Einen Auth-Key erzeugst du auf der Seite [Keys](https://console.tailscale.com/admin/settings/keys) mit **Generate auth key**: Reusable aus, Expiration 1 Tag, Ephemeral aus, keine Tags ([Doku](https://tailscale.com/kb/1085/auth-keys)).

## 2. Tunnel starten

In PowerShell im Projektordner, in deinem eigenen Fenster:

```powershell
docker compose up -d --wait --build
docker compose run --rm tailscale-key
docker compose --profile phone-tunnel up -d phone-tunnel
docker compose --profile phone-tunnel exec phone-tunnel tailscale funnel status
```

Die letzte Zeile zeigt die Adresse, etwa `https://phone-webhook.<Tailnet>.ts.net`. Der Name kommt aus `PHONE_TUNNEL_HOSTNAME` (leer: `phone-webhook`); er wird in den Zertifikatsprotokollen öffentlich. Nach dem ersten Start ist der Key verbraucht; der Tunnel bleibt über das Volume `tailscale_state` angemeldet.

Prüfen von außen: Dein PC ist im Tailnet und erreicht die Adresse sonst intern. Deshalb fragt der Befehl die öffentliche Adresse bei 1.1.1.1 ab und verbindet sich direkt dorthin. Erwartet: `401` (Token fehlt) oder `404` (noch kein Token gesetzt).

```powershell
$h = "phone-webhook.<Tailnet>.ts.net"
$ip = (Resolve-DnsName $h -Server 1.1.1.1 -Type A | Select-Object -First 1).IPAddress
curl.exe -s -o NUL -w "%{http_code}`n" --resolve "${h}:443:$ip" -X POST "https://$h/api/phone/sipgate"
```

Ungeprüft: diese PowerShell-Fassung. Im Test vom 03.12.2026 lief dieselbe Prüfung mit `curl --resolve` in Git Bash.

Der Tunnel hat ein eigenes Netz, das nur Caddy mit ihm teilt. Geräte in deinem Tailnet erreichen über ihn nur dieselben Pfade wie sipgate, keinen weiteren Port von Caddy (geprüft am 04.12.2026, siehe 0039).

## 3. Token erzeugen und bei sipgate eintragen

```powershell
docker compose run --rm sipgate-key
```

Das Token erscheint einmal. Trage es in sipgate Flow als gemeinsames Geheimnis (Shared Secret) des Webhooks ein; laut [Doku](https://flow.sipgate.io/api/authentication.md) sendet sipgate es im Header `X-API-TOKEN`. Es gilt sofort, ohne Neustart. Ein neuer Aufruf ersetzt es, `docker compose run --rm sipgate-key delete` schaltet den Endpunkt ab.

In sipgate Flow:
1. Konto, Flow und Rufnummer (Minutenpaket, ab 249,95 € netto im Monat laut [sipgate.de/flow](https://www.sipgate.de/flow)).
2. Webhook-Modus (HTTP) mit der Webhook-URL aus der Tabelle oben und dem Token als gemeinsamem Geheimnis.
3. Die Rufnummer dem Flow zuordnen.

## 4. Einstellungen in `.env`

| Variable | Bedeutung | Leer |
| --- | --- | --- |
| `PHONE_COMPANY_NAME` | Name in der Begrüßung | `Beispiel GmbH` |
| `PHONE_PRIVACY_REFERENCE` | Satz, wo die Datenschutzhinweise stehen | allgemeiner Platzhalter-Satz |
| `PHONE_TRANSFER_NUMBER` | Nummer für die Übergabe, E.164 ohne `+`: `49`, Vorwahl ohne `0`, Rufnummer | keine Übergabe; Ansage und Auflegen |
| `PHONE_CALLER_ID_NAME`, `PHONE_CALLER_ID_NUMBER` | Anzeige bei der Übergabe; Pflicht mit `PHONE_TRANSFER_NUMBER` | – |
| `PHONE_TTS_PROVIDER`, `PHONE_TTS_VOICE`, `PHONE_TTS_LANGUAGE` | Sprachausgabe | `kugelaudio`, `963`, `de` |
| `PHONE_STT_PROVIDER`, `PHONE_STT_LANGUAGE` | Spracherkennung | `SIPGATE_QWEN`, `de-DE` |
| `BEDROCK_MODEL_PHONE` | Modell der Aufgabe `phone` (nur im Modus `bedrock`) | `BEDROCK_MODEL` |
| `PHONE_TUNNEL_HOSTNAME` | Name des Tunnels im Tailnet | `phone-webhook` |

Weitere deutsche Kugelaudio-Stimmen laut sipgate: 972 Tim Schröder, 973 Anna Martin, 978 Lea Huber, 979 Sara Wagner, 980 Marius Behnke. Nach einer Änderung in `.env`:

```powershell
docker compose up -d --wait --no-deps --force-recreate api
```

## 5. Testanruf

1. Rufe die sipgate-Nummer an. Du hörst Begrüßung, KI-Hinweis, Datenschutz-Satz und die Frage nach der Einwilligung.
2. Sage „Ja“ (oder drücke die 1).
3. Frage „Wie lange dauert die Lieferung?“. Das Testmodell antwortet mit einem festen Satz und nennt die Quelle.
4. Sage „Ich möchte mit einem Mitarbeiter sprechen.“ Mit Übergabenummer wirst du verbunden, sonst verabschiedet sich der Agent.

Belege ohne Inhalt:

```powershell
docker compose logs api | Select-String "phone"
```

## 6. Danach

```powershell
docker compose --profile phone-tunnel stop phone-tunnel
docker compose run --rm sipgate-key delete
```

Das Gerät bleibt im Tailnet, bis du es auf der Seite Machines löschst. Ein Neustart von `caddy` trennt den Tunnel nicht (geprüft am 04.12.2026). Stoppe den Tunnel vor `docker compose down`; ungeprüft ist, was `down` mit dem laufenden Tunnel macht.

Nach `docker compose down` hängt der gestoppte Tunnel noch am gelöschten Netz, und der Start bricht mit `network … not found` ab. Dann startet ihn dieser Befehl neu, Caddy bleibt dabei unberührt und die Anmeldung erhalten (geprüft am 04.12.2026):

```powershell
docker compose --profile phone-tunnel up -d --force-recreate phone-tunnel
```

## Auskunft und Löschung je Rufnummer

Gespeichert ist nur ein HMAC der Nummer, und nur nach dem Ja. Jeder Anruf hat ein eigenes Pseudonym. Die Schreibweise ist egal: `+49 …`, `0049 …` und `0…` finden dieselben Anrufe (nationale Nummern gelten als deutsche).

```powershell
docker compose exec api python -m app.privacy.cli export-person --phone "<Nummer>"
docker compose exec api python -m app.privacy.cli delete-person --phone "<Nummer>" --yes
```

Die Löschfrist (`set-retention`) löscht auch Anrufe: einen Anruf, sobald sein Gespräch gelöscht ist und er vor dem Zeitraum begann.
