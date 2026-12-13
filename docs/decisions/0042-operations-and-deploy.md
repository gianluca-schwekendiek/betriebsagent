# 0042 Betrieb und Deploy

Datum: 04.12.2026 · Status: angenommen · Meilenstein 9 · ergänzt 0013, 0018, 0039 · CI ohne zweiten Testlauf durch 0050

**Kontext:** Der Plan verlangt für M9 einen EU-VPS mit Docker Compose und einen Deploy mit einem Befehl in `ops/`: Images ziehen, migrieren, neu starten. Dazu kommen Health-Endpunkte, strukturierte Logs und eine Prüfung der Erreichbarkeit von außen. Das Repo ist privat.

**Entscheidung (Stufe A vom 04.12.2026, Varianten D1 und M1, dazu deine Antworten in Schritt 3):**
- **Server:**
  - Hetzner CAX21 (arm64, 4 vCPU, 8 GB) in Falkenstein mit Ubuntu 26.04 LTS, beides gewählt von dir; `setup.sh` nimmt auch 24.04. Der Stack braucht im Leerlauf etwa 1,1 GB RAM, gemessen am 04.12.2026.
  - Firewall ist die Cloud Firewall von Hetzner, offen nur für TCP 22, 80 und 443 und UDP 443. Eine Firewall auf dem Host umgehen veröffentlichte Docker-Ports.
- **Einrichtung:** `ops/server/setup.sh` richtet den Server ein:
  - Docker aus der Paketquelle von Docker
  - gVisor mit SHA-512 aus `SHA512SUMS` des Releases
  - automatische Sicherheitsupdates mit Neustart um 04:30
  - SSH nur mit Schlüssel, `root` nur mit Schlüssel
  - den Nutzer `deploy` mit Deploy-Key; den GitHub-Host-Key aus `api.github.com/meta` trägt das Skript fest ein
- **Konfiguration:**
  - `compose.prod.yml` liegt über `docker-compose.yml`, beide nennt `COMPOSE_FILE` in der `.env` des Servers.
  - Web-UI und API laufen öffentlich unter der Domain mit Zertifikat von Let's Encrypt und HSTS.
  - Der n8n-Editor ist nur über einen SSH-Tunnel erreichbar (deine Entscheidung). So kann niemand vor dir das Owner-Konto anlegen.
  - Die Testnutzer fehlen, und die Mock-Systeme behalten bei Deploys ihre Daten (`--keep-existing`).
  - Der Telefon-Webhook läuft direkt über Caddy.
  - Nur IPv4, ohne AAAA-Eintrag (Befund aus dem Review). Über IPv6 verdeckt Dockers Proxy die Adresse des Clients hinter dem Gateway des Netzes, und das Limit je Adresse zählte alle IPv6-Clients als einen.
  - Caddys feste Adresse liegt außerhalb des Bereichs, aus dem Docker dynamisch vergibt (`ip_range`).
- **Images (D1):**
  - Die CI baut auf `main` nach allen Prüfungen `api`, `mocks`, `sandbox` und `caddy` für arm64 auf dem Runner `ubuntu-26.04-arm`.
  - Ein Smoke-Test startet ihre Programme. Danach schiebt die CI die Images mit dem Commit als Tag nach `ghcr.io/<owner>/business-agent`.
  - Nur dieser Job hat `packages: write`.
  - Lokal heißen die Images weiter `business-agent/<name>:local` (`IMAGE_PREFIX`, `IMAGE_TAG`).
- **Code auf dem Server:** ein Git-Checkout mit einem Deploy-Key, der nur lesen darf (deine Entscheidung). In Stufe A stand fälschlich, nur D2 brauche einen.
- **Deploy:** `ssh deploy@<server> ./deploy <commit>` (`ops/server/deploy.sh`):
  - nur Commits auf `main`
  - zuerst die Images ziehen, dann den Commit auschecken und den Tag in `.env` schreiben, dann `up --wait`
  - Gestartet wird nur von dir.
- **Überwachung (M1):**
  - UptimeRobot prüft `https://<domain>/api/health/ready` alle 5 Minuten.
  - Der Backup-Lauf meldet Start und Exit-Status an healthchecks.io (0043).
  - Die Logs sind JSON-Zeilen; Docker rotiert sie mit 5 × 10 MB je Container.

**Alternativen:**
- **D2: Bauen auf dem Server.** Keine Registry, aber Build-Werkzeuge auf dem Server, und jeder Deploy belastet ihn.
- **Images für amd64 und arm64:** doppelte Bauzeit für eine Architektur, die nicht läuft.
- **Dateien vom PC kopieren statt Git:** drei Befehle je Deploy.
- **Ein öffentlicher n8n-Editor:** bräuchte das Owner-Konto aus der Umgebung.
- **Prüfung nur durch healthchecks.io:** ohne echten Blick von außen.

**Folgen:**
- **Getestet wird auf x86, betrieben auf arm64.** Ungeprüft, bis der Server steht: gVisor auf Hetzners ARM-VMs. Läuft es nicht, liest die Sandbox keine Dateien.
- **Die Bauzeit auf dem ARM-Runner** zählt gegen die Inklusiv-Minuten von GitHub; den Preis je Minute habe ich nicht geprüft.
- **Rückwege:** Ein Deploy zurück geht nur ohne Migration dazwischen; Migrationen laufen nur vorwärts.
- **Der GitHub-Token** zum Ziehen liegt in `~/.docker/config.json` von `deploy` und muss vor seinem Ablauf erneuert werden.

**Nachtrag (12.12.2026, per Dialog):** Weitere Namen des Servers, etwa `www.<domain>` oder eine frühere Domain, leitet Caddy auf `SITE_ADDRESS` um.
- **Einstellung:** `REDIRECT_ADDRESSES` in der `.env` des Servers, optional, Namen durch Leerzeichen getrennt. Ohne Wert bleibt alles wie vorher.
- **Grund:** Die App nimmt nur eine Herkunftsadresse an (`APP_PUBLIC_ORIGIN`).
- **Form:** 308 mit vollem Pfad, damit auch POST-Anfragen erhalten bleiben. Browser merken sich die Weiterleitung nur eine Stunde; so entsteht keine Schleife, falls die Domain zurückwechselt.
- **Alternativen:** keine Weiterleitung (alte Links und `www` zeigen einen Zertifikatsfehler); Weiterleitung bei Cloudflare (die Aufrufe liefen über einen weiteren Anbieter).

**Nachtrag (13.12.2026, per Dialog): Updates auch für Docker**
- `setup.sh` lässt `unattended-upgrades` auch die Pakete aus der Paketquelle von Docker installieren: `/etc/apt/apt.conf.d/52business-agent-docker` mit `"Docker:${distro_codename}"`.
- Origin `Docker` und die Suite mit dem Codenamen der Ubuntu-Version stehen so in der `Release`-Datei der Paketquelle, gelesen am 13.12.2026 für `noble` und `resolute`. Nach der Ubuntu-Doku zählt eine Paketquelle erst mit ihrem Origin in `Allowed-Origins`.
- **Folgen:**
  - Die Paketquelle hat einen Kanal für alle neuen Versionen; auch Hauptversionen kommen von selbst.
  - Bei jedem Update starten Docker und containerd neu und mit ihnen alle Container, wie bei einem Neustart des Servers.
  - Server, die vorher eingerichtet wurden, brauchen die Einstellung einmal von Hand (`docs/OPERATIONS.md`, Abschnitt 8).
- **Alternativen:**
  - Docker weiter von Hand aktualisieren: Updates warten, bis jemand daran denkt.
  - `live-restore` in Docker, damit Container weiterlaufen: laut Docker-Doku nur für Patch-Releases, nicht für Hauptversionen; nicht umgesetzt.
