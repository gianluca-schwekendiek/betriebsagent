# Betrieb auf dem Server (Meilenstein 9)

Stand: 04.12.2026. „Du“ meint den Projektinhaber. Die Entscheidungen dazu: 0042 Betrieb und Deploy, 0043 Backup, 0044 Härtung, 0045 Anmeldung bei AWS.

- **Server:** Hetzner CAX21 (arm64) in Falkenstein mit Ubuntu 26.04 LTS; `setup.sh` nimmt auch 24.04.
- **Backup:** für den Echtbetrieb vorgesehen, mit einer Storage Box BX11 in Finnland, also an einem zweiten Ort. Während Entwicklung und Test ist keins eingerichtet; die Wiederherstellung prüft der Test in der CI.
- **Platzhalter:** `<server>` ist die IPv4-Adresse des Servers, `<domain>` die Domain der Web-Oberfläche.
- **Wo die Befehle laufen:** Befehle mit `ssh` oder `scp` laufen in PowerShell auf deinem PC. Alle anderen laufen auf dem Server, nach `ssh deploy@<server>`.
- **Nie in den Chat, ins Repo oder in `.env`:**
  - das Passwort des Backups
  - der GitHub-Token zum Ziehen der Images
  - der Ping-Link von healthchecks.io
  - private Schlüssel
- **Ungeprüft bis zur Einrichtung (Stopp 9):** die Beschriftungen in den Oberflächen von Hetzner, AWS, UptimeRobot und healthchecks.io sowie gVisor auf Hetzners ARM-Servern.

| Was | Wo | Geheim? |
| --- | --- | --- |
| Passwort des Backups | Volume `backup_secrets` und bei dir außerhalb des Servers | **ja**, ohne es ist das Backup verloren |
| SSH-Schlüssel für die Storage Box | Volume `backup_secrets` | **ja** |
| CA und Zertifikat für AWS | Volumes `aws_ca` (nur das Werkzeug) und `aws_secrets` (`api`, nur lesend) | **ja** |
| Konfiguration für Google Vertex AI (dasselbe Zertifikat) | Volume `vertex_secrets` (`api`, nur lesend) | nein, nur Pfade und Namen |
| GitHub-Token mit `read:packages` | `~/.docker/config.json` des Nutzers `deploy` | **ja** |
| Deploy-Key für das Repo (nur lesen) | `~/.ssh/id_ed25519` des Nutzers `deploy` | **ja** |
| Ping-Link von healthchecks.io | `/etc/business-agent/healthcheck-url` | ja, wer ihn hat, kann melden |
| Domain, ARNs, Adresse der Storage Box | `.env` auf dem Server | nein |

## 1. Server einrichten (einmalig)

1. **Hetzner Console, Server:** Den CAX21 mit **Rebuild** neu installieren, mit Ubuntu 26.04 oder 24.04 LTS und deinem Schlüssel `id_ed25519.pub`. Das löscht alles auf dem Server.
2. **Hetzner Console, Firewalls:**
   - Eine Firewall für den Server anlegen. Eingehend erlaubt sind nur TCP 22, TCP 80, TCP 443, UDP 443 und ICMP.
   - Eine Firewall auf dem Server selbst (ufw) hilft nicht: Ports, die Docker veröffentlicht, umgehen sie ([Docker-Doku](https://docs.docker.com/engine/install/ubuntu/)).
3. **DNS:**
   - Für `<domain>` einen A-Eintrag auf die IPv4-Adresse des Servers setzen.
   - **Keinen AAAA-Eintrag:** Der Server nimmt nur IPv4 an. Über IPv6 würde Dockers Proxy die Adresse des Clients verdecken, und das Limit je Adresse zählte alle IPv6-Clients als einen.
   - Einen Eintrag für n8n gibt es nicht.
   - Liegt die Domain bei Cloudflare, bleibt der Proxy aus („DNS only“). Sonst sähe der Server nur Adressen von Cloudflare, und das Limit je Adresse träfe alle gemeinsam.
4. **Einrichtung starten:** In PowerShell kopierst du das Skript auf den Server und startest es dort:

   ```powershell
   scp ops/server/setup.sh root@<server>:
   ssh root@<server> bash setup.sh
   ```

   Das Skript:
   - installiert Docker aus der Paketquelle von Docker
   - installiert gVisor `release-20261123.2`, geprüft mit SHA-512
   - schaltet automatische Updates ein: Sicherheitsupdates von Ubuntu und die Pakete aus der Paketquelle von Docker, mit Neustart um 04:30 bei Bedarf (Abschnitt 8, „Updates von Docker“)
   - erlaubt SSH nur noch mit Schlüssel
   - legt den Nutzer `deploy` an
   - gibt am Ende einen öffentlichen Schlüssel aus
5. **GitHub, Deploy-Key:** Diesen Schlüssel trägst du im Repo unter **Settings → Deploy keys → Add deploy key** ein. „Allow write access“ bleibt aus.
6. **GitHub, Token für die Images:** Unter **Settings → Developer settings → Personal access tokens (classic)** einen Token mit nur `read:packages` anlegen. GHCR nimmt zum Ziehen privater Images nur diesen klassischen Token.
7. **Repo und Anmeldung bei GHCR:** Als `deploy` auf dem Server:

   ```bash
   git clone git@github.com:<github-user>/<repo>.git /opt/business-agent
   cd /opt/business-agent
   docker login ghcr.io -u <github-user>      # Passwort: der Token aus Schritt 6
   ln -s /opt/business-agent/ops/server/deploy.sh ~/deploy
   cp .env.example .env
   ```

8. **`.env` auf dem Server**, mindestens diese Werte:

   ```
   COMPOSE_FILE=docker-compose.yml:compose.prod.yml
   SITE_ADDRESS=<domain>
   IMAGE_PREFIX=ghcr.io/<github-user>/business-agent
   AGENT_DAILY_COST_LIMIT_USD=<Tagesgrenze>
   BACKUP_REPOSITORY=sftp://<storagebox-user>@<storagebox-user>.your-storagebox.de:23/business-agent
   ```

   - `IMAGE_PREFIX` schreibst du klein.
   - Optional leitet `REDIRECT_ADDRESSES=<name1> <name2>` weitere Namen auf `<domain>` um, zum Beispiel `www.<domain>` oder eine frühere Domain (Abschnitt 8, „Adresse wechseln“).
   - Die Modelle stehen in `AGENT_MODEL*` und `AGENT_ALLOWED_MODELS` wie lokal (`docs/BEDROCK.md`, `docs/VERTEX.md`). Die alten Namen `BEDROCK_MODEL*` gelten weiter, solange die neuen leer sind (Entscheidung 0062). Für Modelle über Vertex AI kommt `VERTEX_PROJECT` dazu.
   - `APP_ENV=production`, den Modus `live`, `BEDROCK_AUTH=roles_anywhere`, `VERTEX_AUTH=workload_identity` und gVisor als Pflicht setzt `compose.prod.yml` selbst.
9. **Erster Deploy:** siehe Abschnitt 2. Danach Abschnitt 3 (AWS), Abschnitt 4 (Backup) und Abschnitt 5 (Überwachung).
10. **Sofort nach dem ersten Deploy, n8n:** Den Editor öffnest du über einen SSH-Tunnel (Abschnitt 6) und legst das Owner-Konto an. n8n vergibt es beim ersten Aufruf; von außen ist der Editor nicht erreichbar.
11. **Nutzer anlegen**, auf dem Server:

    ```bash
    docker compose exec api python -m app.auth.cli create-user --email <E-Mail> --name "<Name>" --role management --area support --area finance
    ```

    - Der Befehl fragt verdeckt nach dem Passwort.
    - Er gibt einmal den **Einrichtungscode** für den zweiten Faktor aus, gültig 72 h.
    - Den Code gibst du der Person auf einem anderen Weg als das Passwort.
    - Einen neuen Code erzeugt `… app.auth.cli setup-code --email <E-Mail>`.
    - Testnutzer gibt es auf dem Server nicht.
    - Die Seite **Einstellungen** sieht nur, wer die Rolle `admin` hat (Entscheidung 0046). Vergeben und entziehen geht nur hier: `… app.auth.cli grant-role --email <E-Mail> --role admin`, `… revoke-role --email <E-Mail> --role admin`. Werte, die dort geändert sind, gelten vor denen in `.env`, bis jemand sie zurücksetzt.

## 2. Deploy

Die CI baut die Images für arm64 nur auf `main` und nur, wenn alle Prüfungen grün sind. Als Tag bekommen sie den Commit. Gestartet wird ein Deploy nur von dir, in PowerShell:

```powershell
ssh deploy@<server> ./deploy <commit>
```

Was `deploy` tut:
1. Es nimmt nur Commits auf `main` an.
2. Es zieht zuerst die Images. Fehlt eines, ändert sich nichts.
3. Dann checkt es den Commit aus und schreibt ihn als `IMAGE_TAG` in `.env`.
4. Zuletzt startet es den Stack. Die Migrationen laufen vor `api`.

Ein Neustart von `api` bricht laufende Anfragen ab. DBOS setzt Workflows fort, Live-Seiten verbinden sich neu.

**Zurück auf einen älteren Commit** geht mit demselben Befehl, aber nur ohne Migration dazwischen. Migrationen laufen nur vorwärts; nach einer Migration ist das Backup der Weg zurück.

## 3. Anmeldung bei AWS mit IAM Roles Anywhere (0045)

Alles in der Region `eu-central-1`.

1. **Zertifikate erzeugen,** auf dem Server:

   ```bash
   docker compose run --rm aws-identity init --name business-agent-server
   ```

   Die Ausgabe enthält das Zertifikat der CA (`-----BEGIN CERTIFICATE-----` …). Es ist öffentlich. Der Schlüssel der CA bleibt im Volume `aws_ca`.
2. **IAM Roles Anywhere → Create a trust anchor:**
   - Name nach Wahl
   - **Certificate authority (CA) source:** External certificate bundle
   - das Zertifikat aus Schritt 1 einfügen
   - Die ARN des Trust Anchor notierst du (`arn:aws:rolesanywhere:eu-central-1:…:trust-anchor/…`).
3. **IAM → Roles → Create role → Custom trust policy:**
   - Als Policy die folgende einsetzen, mit der ARN aus Schritt 2.
   - Die Rechte sind dieselben wie bisher für den Bedrock-Key ([`docs/BEDROCK.md`](BEDROCK.md), Abschnitt 8): die Policy `bedrock-haiku-eu-test` anhängen.
   - Ist sie inline am Nutzer angelegt, kopierst du sie als verwaltete Policy. Ungeprüft: wie sie heute angelegt ist.

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": { "Service": "rolesanywhere.amazonaws.com" },
         "Action": ["sts:AssumeRole", "sts:TagSession", "sts:SetSourceIdentity"],
         "Condition": {
           "StringEquals": { "aws:PrincipalTag/x509Subject/CN": "business-agent-server" },
           "ArnEquals": { "aws:SourceArn": ["<ARN des Trust Anchor>"] }
         }
       }
     ]
   }
   ```

4. **IAM Roles Anywhere → Create a profile:** Name nach Wahl, unter **Role** die Rolle aus Schritt 3.
5. **Profil schreiben, `api` neu starten, prüfen:**

   ```bash
   docker compose run --rm aws-identity configure --trust-anchor-arn <ARN> --profile-arn <ARN> --role-arn <ARN>
   docker compose up -d --wait --no-build --force-recreate api
   docker compose exec api python -m app.agent.cli bedrock-check
   ```

6. **Jährlich:** Das Zertifikat des Servers gilt ein Jahr; `aws-identity status` zeigt das Ablaufdatum. Rechtzeitig vorher erneuern:

   ```bash
   docker compose run --rm aws-identity renew
   docker compose up -d --wait --no-build --force-recreate api
   ```

7. **Nach einem Einbruch in den Server:** `init --force` erzeugt eine neue CA. Den Trust Anchor in AWS ersetzt du durch einen neuen mit dem neuen Zertifikat und löschst den alten. Bei Google ersetzt du ebenso das CA-Zertifikat im Pool-Provider.
8. **Google Vertex AI (0062):** Dasselbe Zertifikat meldet den Server bei Google an. Die Schritte stehen in [`VERTEX.md`](VERTEX.md), Abschnitt 4; `aws-identity configure-google` schreibt die Konfiguration.

## 4. Backup (0043)

Dieser Abschnitt gilt erst für den Echtbetrieb; während Entwicklung und Test ist kein Backup eingerichtet.

Gesichert wird täglich um etwa 03:15 Uhr:
- die Dumps der Datenbanken: App, DBOS, n8n und Mock-Systeme
- die Volumes mit Geheimnissen: `secrets`, `owner_secrets`, Bedrock, Slack, sipgate und AWS. Nicht `mocks_secrets`: `init-secrets` füllt es bei jedem Start aus `secrets` (Entscheidung 0007).
- `n8n_data` und `caddy_data`

Die Sicherung ist verschlüsselt mit restic 0.20.0 und geht an die Storage Box. Aufbewahrt werden 7 tägliche, 4 wöchentliche und 3 monatliche Stände.

1. **Hetzner Console, Storage Box:** Unter **Change settings** schaltest du **SSH support** ein. Danach dauert es einige Minuten.
2. **Schlüssel und Passwort**, auf dem Server:

   ```bash
   docker compose --profile tools run --rm backup-key init
   docker compose --profile tools run --rm backup-key host <storagebox-user>.your-storagebox.de
   docker compose --profile tools run --rm backup-key install <storagebox-user>@<storagebox-user>.your-storagebox.de
   ```

   - `init` zeigt das Passwort des Backups **nur einmal**. Bewahre es außerhalb des Servers auf, etwa im Passwort-Manager; ohne es ist das Backup nicht lesbar.
   - `host` vertraut dem Host-Key der Storage Box beim ersten Mal. Hetzner veröffentlicht dazu keine Fingerprints.
   - `install` fragt einmal nach dem Passwort der Storage Box ([Hetzner-Doku](https://docs.hetzner.com/storage/storage-box/backup-space-ssh-keys/)).
3. **Erster Lauf von Hand:** `docker compose --profile ops run --rm backup`. Er legt das Repository an und endet mit `backup done`.
4. **Timer und Meldung**, als `root`, mit dem Ping-Link des Checks aus Abschnitt 5:

   ```bash
   sh /opt/business-agent/ops/server/install-timer.sh https://hc-ping.com/<uuid>
   ```

5. **Automatische Snapshots der Storage Box:** Sie halten frühere Stände der ganzen Box, auch wenn das Repository dort später geändert oder gelöscht wird. In der Hetzner Console unter **Storage Boxes** die Box wählen, dann den Reiter **Snapshots** und **Enable automatic snapshots** ([Hetzner-Doku](https://docs.hetzner.com/storage/storage-box/getting-started/creating-snapshots/)):
   - **Zeitplan:** täglich, mit Abstand nach dem Backup um 03:15 Uhr, etwa um 06:00 Uhr (Annahme: Der Abstand reicht auch für einen langen Lauf).
   - **Anzahl:** 7 (Annahme). Die BX11 hat bis zu 10 Plätze für automatische Snapshots. Sind alle belegt, löscht Hetzner mit jedem neuen den ältesten ([Hetzner-Doku](https://docs.hetzner.com/storage/storage-box/snapshots/)).
   - **Platz:** Snapshots belegen Platz der Box. Was restic nach einem Snapshot ändert oder löscht, bleibt bis zu dessen Ablauf liegen.
   - **Lesen:** Über SFTP auf Port 23 liegen sie nur lesbar unter `/home/.zfs/snapshot`. Einen Snapshot in der Console zurückzusetzen setzt die ganze Box auf seinen Stand und löscht alles Spätere, auch neuere Snapshots.
   - Ungeprüft: die Beschriftungen in der Console, die Zeitzone der Uhrzeit dort und ob der SSH-Schlüssel des Servers Snapshots löschen kann.

**DSGVO:** Eine Löschung (`delete-person`) wirkt in den Backups erst, wenn der letzte Stand mit den Daten abgelaufen ist, also nach etwa 3 Monaten. Die Snapshots der Storage Box verlängern das um ihre Laufzeit, bei 7 täglichen um eine Woche. Das gehört vor Echtdaten in die rechtliche Prüfung.

## 5. Überwachung

- **[UptimeRobot](https://uptimerobot.com/):**
  - Ein Monitor vom Typ HTTP(s) auf `https://<domain>/api/health/ready` mit dem Intervall 5 Minuten.
  - Benachrichtigung per E-Mail.
  - Die Antwort enthält nur den Status.
- **[healthchecks.io](https://healthchecks.io/):**
  - Ein Check „backup“ mit der Periode 1 Tag und einer Gnadenfrist von 2 Stunden (Annahme), Benachrichtigung per E-Mail.
  - Den Ping-Link (`https://hc-ping.com/<uuid>`) bekommt `install-timer.sh`.
  - Der Lauf meldet Start und Exit-Status. Bleibt die Meldung aus oder ist der Status nicht 0, kommt eine Mail.
- **Übertragen** werden nur Zeitpunkte und Status, keine Inhalte. Die Auftragsverarbeiter von healthchecks.io können laut deren Datenschutzseite außerhalb des EWR sitzen.

## 6. n8n-Editor über SSH-Tunnel

Für Systeme mit einer Vorlage (zuerst Jira) ist der Editor nicht mehr nötig: Ein Admin schließt sie auf der Seite **Pipelines** an. Dahinter läuft der Dienst `n8n-connect` (Entscheidung 0053), nur im Compose-Netz und mit dem Geheimnis `n8n_connect_token`; `docker compose ps` zeigt ihn als `healthy`. Sein Log nennt nur IDs, nie Zugangsdaten.

In PowerShell, das Fenster bleibt offen:

```powershell
ssh -L 8443:127.0.0.1:8443 deploy@<server>
```

Dann im Browser `https://n8n.localhost:8443` öffnen. Wie lokal kommt eine Warnung zur internen CA von Caddy. Läuft lokal schon der Stack, ist Port 8443 belegt: Dann `-L 9443:127.0.0.1:8443` und `https://n8n.localhost:9443`.

## 7. Wiederherstellung (0043)

Nur in eine **frische Umgebung**: einen neuen Server nach Abschnitt 1, oder dieselbe Installation ohne die Volumes der App. `restore-files` und `restore-db` brechen ab, wenn sie Daten vorfinden. Auf dem Server, als `deploy`:

1. **Vorbereiten:**
   - Repo und `.env` wie in Abschnitt 1.
   - `docker compose --profile tools run --rm backup-key password` (das Passwort von dir)
   - `backup-key host …` und `backup-key install …` wie in Abschnitt 4
2. **Code und Images:**
   - Den Commit nehmen, der zum Backup passt oder neuer ist: `git checkout --detach <commit>`.
   - `IMAGE_TAG=<commit>` in `.env` schreiben, dann `docker compose pull`.
   - Migrationen laufen beim Einspielen nur vorwärts. Ein Commit, der älter ist als das Backup, geht nicht.
3. **Auf derselben Installation zuerst die Volumes der App entfernen.** Die Volumes des Backups (`backup_secrets`, `backup_local`) bleiben:

   ```bash
   docker compose --profile ops --profile tools down
   for v in secrets owner_secrets mocks_secrets pgdata n8n_data caddy_data caddy_config bedrock_secrets slack_secrets google_secrets sipgate_secrets aws_ca aws_secrets vertex_secrets sandbox_jobs knowledge_test backup_staging; do docker volume rm "business-agent_$v"; done
   ```

4. **Einspielen:**

   ```bash
   docker compose --profile ops run --rm restore-files        # optional: -e RESTORE_SNAPSHOT=<ID>
   docker compose --profile ops run --rm restore-approvals
   docker compose up -d --wait --no-build
   ```

   - `restore-files` legt die Volumes und Dumps des Snapshots zurück; ohne Angabe nimmt es den neuesten.
   - `restore-approvals` lädt zuerst die Dumps (`restore-db`) und migriert sie auf den Stand des Codes (`restore-migrate`).
   - Davor füllt `init-secrets` das Volume `mocks_secrets` mit den Werten aus dem eingespielten `secrets`. Ist `mocks_secrets` stehen geblieben, gleicht es die Werte ebenso an (Entscheidung 0007).
   - Danach behandelt es die Freigaben:
     - Offene Freigaben werden abgebrochen, denn sie können nach dem Backup schon ausgeführt worden sein.
     - Genehmigte ohne Ausführung gehen in die Klärung (Code `restored`).
5. **Danach in der Web-Oberfläche:**
   - Die Freigaben mit dem Code `restored` stehen in der Freigabe-Queue.
   - Auf ihrer Seite unter **Unklares Ergebnis klären** prüft ein Mensch im Zielsystem, ob die Aktion schon geschehen ist, und trägt das Ergebnis ein.
   - Abgebrochene Anfragen stellst du bei Bedarf neu.
6. **Prüfen:**
   - Anmeldung und Vorgänge
   - ein neuer Vorgang mit Ticket: n8n kann seine Zugangsdaten entschlüsseln
   - `docker compose exec -T sandbox python -m sandbox_runner.selfcheck`

Den Ablauf prüft die CI bei jedem Push mit einem lokalen Repository (Schritt „Restore test“ in `.github/workflows/ci.yml`).

## 8. Alltag

- **Logs** sind JSON-Zeilen, ohne Inhalte und ohne Client-Adresse: `docker compose logs api --since 1h`.
- **Stand:** `docker compose ps`; den laufenden Commit zeigt `grep IMAGE_TAG .env`.
- **Erneuern:**
  - das Zertifikat für AWS jährlich (Abschnitt 3)
  - den GitHub-Token vor seinem Ablauf, dann neu mit `docker login ghcr.io`
- **Updates von Docker** (Entscheidung 0042, Nachtrag vom 13.12.2026):
  - `unattended-upgrades` installiert auch die Pakete aus der Paketquelle von Docker: Engine, CLI, containerd, Buildx und Compose. Die Paketquelle hat einen Kanal für alle neuen Versionen. Es kommen also auch neue Hauptversionen von selbst, nicht nur Sicherheitsupdates.
  - **Zeitpunkt:** mit den übrigen Updates, täglich um 06:00 Uhr nach der Uhr des Servers, mit bis zu 60 Minuten Verzögerung (Timer `apt-daily-upgrade` von Ubuntu). Die Zeitzone des Servers zeigt `timedatectl`; steht sie auf UTC, ist das 07:00 bis 08:00 Uhr MEZ.
  - **Folgen für die Container:** Die Pakete starten `docker.service` und `containerd.service` neu. Dabei hält Docker alle Container an ([Docker-Doku](https://docs.docker.com/engine/daemon/live-restore/)). Danach startet es die Dienste mit `restart: unless-stopped` oder `always` wieder, ohne die Reihenfolge aus `depends_on`; Einmal-Dienste wie `init-secrets` laufen dabei nicht ([Docker-Doku](https://docs.docker.com/engine/containers/start-containers-automatically/)). Das gleicht einem Neustart des Servers, wie ihn die Sicherheitsupdates um 04:30 Uhr schon auslösen können: Laufende Anfragen brechen ab, DBOS setzt Workflows fort. Ungeprüft: wie lange das auf dem Server dauert.
  - **Danach prüfen,** nach einer Mail von UptimeRobot oder einer neuen Hauptversion: `docker compose ps` und `docker compose exec -T sandbox python -m sandbox_runner.selfcheck`. gVisor kommt nicht aus dieser Paketquelle und bleibt auf seinem Release. Die Version zeigt `docker version`, den Verlauf `/var/log/unattended-upgrades/unattended-upgrades.log`.
  - **Zurückhalten,** etwa vor einer neuen Hauptversion: `apt-mark hold docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin`; wieder freigeben mit `apt-mark unhold` und denselben Namen.
  - **Einmal von Hand** auf einem Server, der vor dem 13.12.2026 eingerichtet wurde. In PowerShell `ssh root@<server>`, dann auf dem Server:

    ```bash
    echo 'Unattended-Upgrade::Allowed-Origins { "Docker:${distro_codename}"; };' > /etc/apt/apt.conf.d/52business-agent-docker
    unattended-upgrade --dry-run --debug 2>&1 | grep "Allowed origins"
    ```

    Die Zeile der Ausgabe endet mit `o=Docker,a=resolute`, unter Ubuntu 24.04 mit `o=Docker,a=noble`. Der Probelauf installiert nichts. Dieselbe Einstellung schreibt `setup.sh` auf einem neuen Server.
- **Adresse wechseln** (Entscheidung 0042, Nachtrag vom 12.12.2026):
  1. Für die neue Domain und jeden weiteren Namen einen A-Eintrag anlegen, wie in Abschnitt 1. Erst wenn er öffentlich sichtbar ist, geht es weiter: Ohne ihn gibt es kein Zertifikat.
  2. In der `.env` auf dem Server `SITE_ADDRESS` ändern und die alte Domain in `REDIRECT_ADDRESSES` eintragen. Mehrere Namen trennt ein Leerzeichen, kein Komma. `SITE_ADDRESS` selbst darf dort nicht stehen, sonst startet Caddy nicht.
  3. `docker compose up -d --wait --no-build --no-deps api caddy`
  4. Danach melden sich alle neu an. Den Monitor bei UptimeRobot und die Rücksprungadresse bei Google (`docs/GMAIL.md`) stellst du um, falls eingerichtet.
  - Die alte Domain behältst du, solange die Weiterleitung gebraucht wird.
- **Telefon:**
  - Auf dem Server ist der Webhook `https://<domain>/api/phone/sipgate`, der Tunnel aus 0039 entfällt.
  - Es bleibt aus, bis du über sipgate entschieden hast (`docs/PHONE.md`).

## 9. Datenbank mit DBeaver lesen (0066)

Der Dienst `db-access` reicht `postgres` an `127.0.0.1:5432` des Servers weiter. DBeaver erreicht ihn nur über einen SSH-Tunnel und meldet sich mit der Rolle `reader` an, die nur lesen darf und das Schema `auth` nicht sieht.

1. **Passwort der Rolle**, auf dem Server als `deploy` in bash:

   ```bash
   cd /opt/business-agent && docker compose exec -T postgres cat /run/secrets/reader_db_password
   ```

   Es erscheint in deinem Terminal. Trag es nur in DBeaver ein.
2. **DBeaver:** eine neue Verbindung zu PostgreSQL ([DBeaver-Doku](https://dbeaver.com/docs/dbeaver/SSH-Configuration/)).
   - Tab **Main:** Host `localhost`, Port `5432`, Database `business_agent`, Benutzer `reader`, das Passwort aus Schritt 1.
   - Über den Plus-Knopf **SSH** hinzufügen. Im Tab **SSH:** **Host/IP** `<server>`, **Port** `22`, **User name** `deploy`, **Authentication method** `Public Key` mit deinem Schlüssel `id_ed25519`. Dann **Test tunnel configuration**.
   - Für den Zustand der Workflows dieselbe Verbindung mit der Database `business_agent_dbos`.
