# 0039 Öffentlicher Endpunkt für sipgate: Tailscale Funnel

Datum: 03.12.2026 · Status: angenommen · Meilenstein 7 · gehört zu 0038

**Kontext:** sipgate Flow baut die Verbindung immer selbst auf, beim Webhook wie beim WebSocket. Für den echten Testanruf braucht `api` also einen öffentlichen HTTPS-Endpunkt, und zwar schon lokal, vor dem VPS (M9). Lokal lauscht Caddy nur auf `127.0.0.1`.

**Entscheidung (Variante Tailscale Funnel, von dir am 03.12.2026 gewählt):**
- **Dienst `phone-tunnel`** im Profil `phone-tunnel`. Er läuft nur bei Bedarf und nie in der CI.
  - Image `tailscale/tailscale:v1.106.3` mit festem Digest (BSD-3-Clause), im Userspace-Modus.
  - `network_mode: service:caddy`, denn laut CLI-Doku geht ein Proxy-Ziel nur an `http://127.0.0.1`.
- **Funnel** leitet nur `/api/phone/` an `http://127.0.0.1:8081/api/phone/` weiter, Port 443. TLS endet im Container, das Relay entschlüsselt laut Doku nicht.
- **Eigener Caddy-Listener** `http://:8081` mit `bind 127.0.0.1`:
  - Er gibt nur `/api/phone/*` an `api` weiter, alles andere ergibt 404.
  - Er begrenzt den Body und entfernt alle `Tailscale-*`-Header.
  - Er darf nicht an einen Hostnamen gebunden sein: Tailscale schickt den öffentlichen Namen als `Host`, und ein gebundener Block lieferte im Test eine leere 200.
- **Schlüssel und Zustand:**
  - Der Auth-Key ist einmalig, nicht ephemeral, ohne Tags und kurz gültig. Er wird verdeckt über den Dienst `tailscale-key` eingegeben und liegt im Volume `tailscale_secrets`.
  - Den Zustand hält das Volume `tailscale_state`, mit `TS_AUTH_ONCE=true`.
  - Der Hostname ist neutral, weil er in den Certificate-Transparency-Logs öffentlich wird.
- **Schutz:** Der Endpunkt ist über `X-API-TOKEN` geschützt (0038), nicht über IP-Adressen. Welche Adressen sipgate nutzt, ist nicht dokumentiert.

**Test am 03.12.2026** (nur im Scratchpad, danach Container, Volumes und Gerät gelöscht). Geprüft über die öffentlichen Relays mit `curl --resolve`; dein PC ist im Tailnet und ginge sonst intern:

| Prüfung | Ergebnis |
| --- | --- |
| Funnel unter Docker Desktop, Tunnel im Netz des Caddy-Stubs | läuft |
| `/api/phone/sipgate` | 200, der Pfad kommt unverändert an; `/api/phone` kommt als `/api/phone/` an |
| `/`, `/api/auth/login`, `/api/phone/%2e%2e/auth/login` | 404 von Tailscale |
| Body über 64 KB | 413 von Caddy |
| Header einer Funnel-Anfrage | `Tailscale-Funnel-Request: ?1`, `X-Forwarded-For` mit der öffentlichen IP, keine Identitäts-Header |
| Header einer Anfrage aus dem Tailnet | zusätzlich `Tailscale-User-Login`, `-Name`, `-Profile-Pic` (personenbezogen) |
| Zweimal beide Container neu erzeugt | dieselbe Tailnet-Adresse, keine neue Anmeldung, Funnel wieder an |
| 18 Anfragen über drei IPv4-Relays | 18 ok, im Mittel 0,18 s; davor einmal ein TLS-Abbruch beim Handshake |

**Test mit dem ganzen Stack am 04.12.2026** (Dienst aus dem Repo, neuer einmaliger Key). Von außen wie oben über ein Relay; aus dem Tailnet von deinem PC über die Tailnet-Adresse des Tunnels:

| Prüfung | Ergebnis |
| --- | --- |
| Funnel von außen | wie vorgesehen: nur `/api/phone/*` erreicht `api`, sonst 404 von Tailscale, 70 KB ergeben 413, 2019, 8081 und 8443 am Relay zu |
| Tailnet → 2019 | erreichbar; die Host-Prüfung von Caddy gibt 403, mit `Host: localhost:2019` liefert ein GET die Konfiguration (200) |
| Tailnet → 8443, 80, 8081 | erreichbar: Web-UI 200, Weiterleitung 308, `/api/phone/*` an `api` |
| `tailscale set --shields-up` | abgelehnt: „Cannot enable shields-up when Funnel is enabled.“ |
| Derselbe Knoten mit eigenem Netz-Namespace, Proxy auf `http://api:8000/api/phone/` (nur per `docker run`) | Serve nimmt das Ziel an, obwohl die CLI-Doku nur `127.0.0.1` nennt; aus dem Tailnet sind alle Ports zu außer 443 (nur `/api/phone/*`); Funnel unverändert |

Damit trennt `network_mode: service:caddy` das Tailnet nicht von Caddy: Der Userspace-Modus reicht Verbindungen an die eigene Tailnet-Adresse an die Ports im Namespace weiter, auch an `127.0.0.1`. Die Abhilfe ist offen.

**Alternativen:**
- ngrok, von mir empfohlen: TLS endet bei ngrok, ngrok sähe also die Gespräche.
- VPS vorziehen: Der ganze Stack wäre öffentlich, bevor M9 ihn härtet.
- Nur Simulator: Das hätte das Abnahmekriterium geändert.

**Folgen:**
- Funnel ist laut Tailscale noch Beta. Der Personal-Plan kostet 0 $, gilt laut Tailscale aber nur für nicht kommerzielle Nutzung. Für den Echtbetrieb entscheidest du neu, spätestens in M9.
- Ein Neustart von `caddy` trennt `phone-tunnel`, er muss dann mit neu starten. `docker compose --profile tools down -v` löscht auch den Tailscale-Zustand, danach braucht es einen neuen Key.
- Das Gerät bleibt im Tailnet, bis du es auf der Seite Machines löschst. Einen Key zu widerrufen entfernt kein Gerät.
- Im Log von `phone-tunnel` steht die Login-Adresse des Tailscale-Kontos.
