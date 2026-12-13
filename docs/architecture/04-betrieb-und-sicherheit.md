# Betrieb und Sicherheit

Stand: 07.12.2026 · Quellen: `docker-compose.yml`, `compose.prod.yml`, `ops/caddy/Caddyfile`, `ops/postgres/bootstrap.sql`, `ops/server/`, `ops/backup/`, `ops/secretgen/init_secrets.py`, `.github/workflows/ci.yml`, `docs/OPERATIONS.md`, `docs/STATUS.md`, Entscheidungen 0009, 0024, 0036, 0042 bis 0045, 0049.

Platzhalter wie in `docs/OPERATIONS.md`: `<server>` ist die Adresse des Servers, `<domain>` die Domain der Web-UI. Beide stehen nur in der `.env` des Servers.

## 1. Der Server

Ein Hetzner CAX21 (arm64) in Falkenstein mit Ubuntu LTS, Docker und gVisor. Auf ihm läuft derselbe Compose-Stack wie lokal, mit `compose.prod.yml` darüber (Entscheidung 0042).

```mermaid
flowchart TB
  USER["Browser"]
  SGF["sipgate Flow"]
  OWNER["Projektinhaber<br/>PowerShell"]
  GHCR["GHCR<br/>Images je Commit"]
  LE["Let's Encrypt"]
  BR["AWS Bedrock<br/>eu-central-1"]
  VX["Google Vertex AI<br/>Endpunkt eu"]
  SLACK["Slack"]
  JIRA["Jira Cloud"]
  SBOX[("Storage Box<br/>Finnland")]
  FW["Hetzner Cloud Firewall<br/>eingehend nur TCP 22, 80, 443, UDP 443"]
  subgraph SRV["Server: Ubuntu, Docker, gVisor als runsc"]
    SSH["SSH nur mit Schlüssel<br/>Nutzer deploy"]
    DOCKER["Docker Engine<br/>./deploy, docker compose"]
    TIMER["systemd-Timer<br/>Backup um 03:15"]
    CADDY["caddy<br/>80 und 443 öffentlich,<br/>8443 nur auf 127.0.0.1"]
    API["api<br/>APP_ENV production, Modus bedrock"]
    PG[("postgres")]
    N8N["n8n"]
    MOCKS["mocks"]
    BRIDGE["mail-bridge<br/>IMAP und SMTP, Netz mail"]
    SBX["sandbox<br/>runtime runsc, ohne Netz"]
  end
  USER -->|"HTTPS mit HSTS"| FW
  SGF -->|"HTTPS /api/phone/sipgate"| FW
  OWNER -->|"SSH"| FW
  FW -->|"80, 443"| CADDY
  FW -->|"22"| SSH
  SSH -->|"./deploy Commit"| DOCKER
  SSH -->|"Tunnel auf 127.0.0.1:8443, n8n-Editor"| CADDY
  DOCKER -->|"zieht Images"| GHCR
  CADDY -->|"Zertifikat per ACME"| LE
  CADDY -->|"/api/*"| API
  API --> PG
  API -->|"Webhooks"| N8N
  N8N --> MOCKS
  N8N -->|"HTTPS"| JIRA
  API -->|"Datei über Volume"| SBX
  API -->|"IAM Roles Anywhere"| BR
  API -->|"Workload Identity Federation"| VX
  API -->|"Socket Mode"| SLACK
  TIMER -.->|"restic über SFTP Port 23, vorgesehen"| SBOX
```

**Abbildung 1:** Server · eine Firewall, ein Eingang über Caddy, ausgehende Verbindungen zu Bedrock, Vertex AI, Slack, Jira, GHCR und Let's Encrypt.

- Es filtert die Cloud Firewall von Hetzner, weil von Docker veröffentlichte Ports eine Firewall auf dem Host umgehen. Der n8n-Editor ist von außen nicht erreichbar, nur über einen SSH-Tunnel.
- Nur IPv4, ohne AAAA-Eintrag, damit das Limit je Adresse jeden Client einzeln zählt. Die API vertraut `X-Forwarded-For` nur von Caddys fester interner Adresse.
- Laut `docs/STATUS.md` (05.12.2026) ist das Backup auf die Storage Box noch nicht eingerichtet. Laut `docs/OPERATIONS.md` bleibt das Telefon aus, bis über sipgate entschieden ist.
- Annahme: Beides gilt am 07.12.2026 unverändert; geprüft ist nur die Doku im Repo, nicht der Server. Ob Slack und Jira auf dem Server angebunden sind, steht nicht im Repo.

## 2. Vom Commit zum Deploy

```mermaid
sequenceDiagram
  autonumber
  actor O as Projektinhaber
  participant GH as GitHub Actions
  participant REG as GHCR
  participant S as Server, Nutzer deploy
  participant DC as Docker Compose

  O->>GH: Push auf einen Branch
  GH->>GH: Lint, Typprüfung, Tests, E2E, Neustart-, Wissens- und Wiederherstellungs-Test, Sandbox mit gVisor
  O->>GH: Merge nach main, erst nach grünem Push-Lauf
  GH->>GH: Testjob entfällt, wenn derselbe Stand auf dem Branch grün war
  GH->>REG: Images api, mocks, sandbox, caddy, mail-bridge für arm64, Tag ist der Commit
  O->>S: ssh deploy@server ./deploy Commit
  S->>S: nur Commits auf main
  S->>REG: Images ziehen, fehlt eines, ändert sich nichts
  S->>S: Commit auschecken, IMAGE_TAG in .env schreiben
  S->>DC: Stack starten und auf gesunde Dienste warten, Migrationen vor api
  DC-->>O: Status aller Dienste
```

**Abbildung 2:** Deploy · gebaut wird nur in der CI, gestartet wird ein Deploy nur vom Projektinhaber.

- Der Server baut nichts. Er hat einen Git-Checkout mit einem Deploy-Key, der nur lesen darf, und einen Token, der nur Images ziehen darf.
- Die CI baut die Images auf einem ARM-Runner und startet ihre Programme in einem Smoke-Test, bevor sie sie nach `ghcr.io/<owner>/business-agent` schiebt (Entscheidungen 0042, 0050).
- Migrationen laufen nur vorwärts. Zurück auf einen älteren Commit geht nur ohne Migration dazwischen; sonst ist das Backup der Weg zurück.

## 3. Vertrauensgrenzen

Jede Grenze hat ihre eigene Prüfung. Was von außen kommt, ist Daten, nie Anweisung.

```mermaid
flowchart LR
  subgraph Z0["Internet"]
    B["Browser"]
    SG["sipgate Flow"]
  end
  subgraph Z1["Rand"]
    C["caddy<br/>TLS, Größenlimits, Header,<br/>n8n-Webhooks gesperrt"]
  end
  subgraph Z2["Compose-Netz"]
    A["api<br/>Sitzung, zweiter Faktor, CSRF,<br/>Rollen und Bereichsfilter"]
    N["n8n<br/>Zugangsdaten zu Fremdsystemen,<br/>SSRF-Schutz"]
    M["mocks"]
    B["mail-bridge<br/>nur feste Mailserver,<br/>speichert nichts"]
    P[("postgres<br/>eine Rolle je Datenbank")]
  end
  subgraph Z3["ohne Netz"]
    S["sandbox<br/>gVisor, keine Geheimnisse"]
  end
  subgraph Z4["Cloud-Dienste"]
    BR["AWS Bedrock"]
    VX["Google Vertex AI"]
    SL["Slack"]
    J["Jira Cloud"]
  end
  B -->|"Cookie __Host-ba_session, CSRF-Token"| C
  SG -->|"X-API-TOKEN, Body bis 64 KB"| C
  C -->|"/api/*"| A
  A -->|"X-Pipeline-Token"| N
  N -->|"X-Mock-Token"| M
  N -->|"Credential nur für die Jira-Site"| J
  A -->|"Rolle app"| P
  A -->|"Datei und Ergebnis über Volume"| S
  A -->|"kurzlebige Credentials per Zertifikat"| BR
  A -->|"kurzlebiges Token per Zertifikat"| VX
  A -->|"Bot- und App-Token"| SL
```

**Abbildung 3:** Vertrauensgrenzen · fünf Zonen, jede Verbindung mit ihrem Nachweis.

- **Anmeldung:** Passwort (Argon2id) und TOTP, Sitzung serverseitig, im Cookie nur ein Token, in der Datenbank nur dessen Hash. Sperre nach 5 Fehlversuchen je Konto, dazu ein Limit je Adresse mit wachsender Wartezeit bis 15 Minuten (Entscheidungen 0009, 0044).
- **Rechte:** Rollen und Bereiche werden bei jeder schreibenden Anfrage neu gelesen; der Bereichsfilter ist Teil jeder Abfrage. Die Seite Einstellungen sieht nur die Rolle `admin`.
- **Rand:** Caddy setzt Sicherheits-Header und CSP, begrenzt Uploads (Rechnungen 6 MB, Telefon 64 KB) und filtert Client-Adresse, Header und Query-String aus seinen eigenen Logs.
- **Container:** `api`, `mocks`, `n8n` und `caddy` laufen nur lesbar, ohne Capabilities und mit `no-new-privileges`. n8n erlaubt keinen Code-Node und keine KI-Nodes, löscht Ausführungen nach 7 Tagen und erreicht private Adressen nur bei den Hosts `mocks` und `mail-bridge`. `mail-bridge` läuft ebenso gehärtet und verbindet sich nur mit den festen IMAP- und SMTP-Servern der vier Anbieter (Entscheidung 0061).

## 4. Geheimnisse

Geheimnisse stehen nie im Repo und nie in `.env`. Sie liegen als Dateien in eigenen Docker-Volumes; jeder Dienst bindet nur ein, was er braucht.

| Volume | Inhalt | Liest | Schreibt |
| --- | --- | --- | --- |
| `secrets` | Passwörter der DB-Rollen `postgres`, `app`, `n8n`, `mocks`, TOTP-Schlüssel, Token für Webhooks und Mock-Systeme, HMAC-Schlüssel für Rufnummern | fast alle Dienste außer `mocks`, jeweils nur lesend | `init-secrets` |
| `owner_secrets` | Passwort von `app_owner` | `db-bootstrap`, `migrate`, `migrate-workflows`, `restore-migrate`, `dev`, `e2e`; **nie `api`** | `init-secrets` |
| `mocks_secrets` | Kopien von `mocks_db_password` und `mocks_api_token` (Nachtrag 0007) | `mocks`, `seed-mocks` als Nutzer `mocks` (uid 10002) | `init-secrets`, aus `secrets` |
| `bedrock_secrets` | Bedrock-API-Key, lokal | `api` | `bedrock-key` |
| `aws_ca` | Schlüssel der eigenen CA | nur `aws-identity` | `aws-identity` |
| `aws_secrets` | Zertifikat, Schlüssel und Profil des Servers | `api` | `aws-identity` |
| `vertex_secrets` | lokal die Zugangsdaten deines Google-Kontos (ADC) oder der Schlüssel eines Dienstkontos, auf dem Server die Konfiguration für das Zertifikat (ohne Schlüssel) | `api` | `vertex-login`, `vertex-key`, `aws-identity` |
| `slack_secrets` | Bot- und App-Level-Token | `api` | `slack-key` |
| `sipgate_secrets` | Token des Telefon-Webhooks | `api`, `e2e` | `sipgate-key`, `e2e` |
| `tailscale_secrets` | Auth-Key des Telefon-Tunnels | `phone-tunnel` | `tailscale-key` |
| `backup_secrets` | restic-Passwort, SSH-Schlüssel der Storage Box | `backup`, `restore-files` | `backup-key` |

- `init-secrets` erzeugt fehlende Zufallswerte beim Start, Modus 0400, je Datei der Nutzer, der sie braucht (Entscheidung 0007).
- `bedrock-key`, `slack-key`, `sipgate-key`, `tailscale-key` und `aws-identity` laufen ohne Netz und nehmen Werte verdeckt an oder zeigen sie einmal. Sie sind nur für Menschen gedacht.
- `backup` sichert alle Volumes oben außer `backup_secrets`, `tailscale_secrets` und `mocks_secrets`; das Passwort des Backups liegt zusätzlich beim Projektinhaber, `mocks_secrets` füllt `init-secrets` aus `secrets`.
- Zugangsdaten zu Fremdsystemen (etwa Jira) liegen nur in n8n, im Volume `n8n_data` und in der Datenbank `n8n` (Entscheidung 0018). Den Schlüssel `n8n_encryption_key` für n8n erzeugt `init-secrets`.

### 4.1 Anmeldung bei AWS ohne langfristigen Schlüssel

```mermaid
sequenceDiagram
  autonumber
  participant API as api, boto3
  participant H as aws_signing_helper
  participant V as Volume aws_secrets
  participant RA as IAM Roles Anywhere
  participant BR as Bedrock eu-central-1

  API->>H: credential_process aus dem Profil bedrock
  H->>V: Zertifikat und Schlüssel des Servers lesen
  H->>RA: signierte Anfrage mit dem Zertifikat
  RA->>RA: Trust Anchor ist die eigene CA, Name im Zertifikat passt zur Rolle
  RA-->>H: kurzlebige Credentials
  H-->>API: Credentials, neu erst kurz vor Ablauf
  API->>BR: Modellaufruf mit EU-Profil oder in Frankfurt
```

**Abbildung 4:** IAM Roles Anywhere · auf dem Server `BEDROCK_AUTH=roles_anywhere`, lokal ein Bedrock-API-Key (Entscheidung 0045). Für Vertex AI tauscht google-auth dasselbe Zertifikat per mTLS gegen ein kurzlebiges Token (`VERTEX_AUTH=workload_identity`, Entscheidung 0062); lokal gelten die Zugangsdaten deines Google-Kontos (ADC, `vertex-login`).

- Die CA erzeugt `aws-identity` ohne Netz; ihr Schlüssel bleibt im Volume `aws_ca`, das `api` nie einbindet. Das Zertifikat des Servers gilt ein Jahr und wird mit `aws-identity renew` erneuert.
- Erlaubt sind nur Modelle mit EU-Inferenzprofil (`eu.`) oder Modelle der Anbieter in `IN_REGION_PROVIDERS` direkt in Frankfurt (Entscheidung 0052). `api` startet im Modus `bedrock` nur mit einer Tagesgrenze für die Modellkosten.

## 5. Rollen in der Datenbank

```mermaid
flowchart LR
  SU["postgres<br/>Superuser"]
  OWN["app_owner<br/>besitzt Datenbanken und Schemas"]
  APP["app<br/>Laufzeitrolle von api"]
  N8R["n8n"]
  MOR["mocks"]
  DBA[("business_agent<br/>ein Schema je Modul")]
  DBW[("business_agent_dbos")]
  DBN[("n8n")]
  DBM[("mocks")]
  SU -->|"db-bootstrap, Dumps, restore-db"| DBA
  OWN -->|"Alembic-Migrationen, DDL"| DBA
  OWN -->|"DBOS-Migration"| DBW
  APP -->|"Daten lesen und schreiben, kein DDL"| DBA
  APP -->|"Rechte einer DBOS-Anwendungsrolle"| DBW
  N8R -->|"nur eigene Datenbank"| DBN
  MOR -->|"nur eigene Datenbank"| DBM
```

**Abbildung 5:** Rollen · `api` arbeitet als `app` und kann weder Schemas noch Trigger ändern (Entscheidung 0044).

- `CONNECT` hat `PUBLIC` auf keiner Datenbank. Jede Rolle erreicht nur ihre eigenen Datenbanken; `app_owner` zusätzlich `postgres`, weil die DBOS-Migration dort prüft, ob ihre Datenbank existiert.
- Auf `audit.case_events` darf `app` nur `INSERT` und `SELECT`; ein Trigger lehnt zusätzlich `UPDATE`, `DELETE` und `TRUNCATE` ab. `knowledge.article_versions` und `config.changes` sind für `app` ebenfalls nur anfügbar.
- Alte Stände löscht `app` nur über Funktionen des Schema-Eigentümers mit `SECURITY DEFINER` (`knowledge.delete_expired_articles`, `config.delete_expired_changes`, `config.redact_assignee`; Entscheidung 0049).

## 6. Jede Schreibaktion über `approvals` und `audit`

Das ist die wichtigste Regel des Systems. Sie ist im Code an mehreren Stellen abgesichert, nicht nur im Prompt.

```mermaid
flowchart TB
  M["Modell ruft ein Schreib-Tool"] --> D["Deferred Tool<br/>Lauf endet, nichts geschrieben"]
  D --> RQ["approvals: Freigabe pending"]
  RQ --> H{"Mensch mit passender<br/>Rolle und Bereich"}
  H -->|"abgelehnt oder abgelaufen"| X["nichts wird geschrieben"]
  H -->|"freigegeben"| EX["Workflow execute<br/>ohne Modellaufruf"]
  EX --> ONCE["ApprovalService.execute_once<br/>Reservierung vor dem Aufruf"]
  ONCE --> AE["ActionExecutor<br/>einzige Stelle mit open_writer"]
  AE --> W["n8n-Schreib-Pipeline"]
  W --> F["Fremdsystem"]
  AU[("audit.case_events<br/>nur anfügbar")]
  RQ -.->|"approval.requested"| AU
  H -.->|"approval.decided"| AU
  ONCE -.->|"execution.started und Ergebnis"| AU
```

**Abbildung 6:** Der einzige Schreibweg · vom Modell bis zum Fremdsystem, jeder Schritt im Verlauf.

- Schreib-Tools sind in Pydantic AI mit `requires_approval=True` registriert; ihr Rumpf läuft nie. Welche Aktionen es gibt, in welches System sie schreiben und wer entscheidet, steht in `ACTION_RULES` (`app/approvals/actions.py`).
- `open_writer` ist per Ruff-Regel nur in `app/workflows/execution.py` erlaubt. `connectors` dürfen nur `agent`, `knowledge` und `workflows` importieren (Abschnitt 4 in `02-module.md`).
- Ein Ereignis wird in derselben Transaktion gespeichert wie die Änderung, die es beschreibt. Scheitert das Ereignis, wird auch die Änderung zurückgerollt.
- Keine Schreibaktion im Sinne der Regel sind Antworten an die fragende Person in ihrem eigenen Kanal (Entscheidung 0031).

## 7. Personenbezogene Daten

### 7.1 Wohin Daten fließen

```mermaid
flowchart LR
  W["Web-UI<br/>Chat, Anfragen, Rechnungen, Artikel"]
  SLI["Slack-Direktnachrichten"]
  TEL["Telefon<br/>Sätze erst nach dem Ja"]
  MAIL["Mock-Postfach<br/>Rechnungsanhänge"]
  PG[("App-Datenbank<br/>channels, workflows, approvals,<br/>knowledge, auth, config, dashboard, contacts")]
  EV[("audit.case_events<br/>nur IDs, Codes, Kosten")]
  BR["Bedrock<br/>Verarbeitung im Lauf, EU"]
  VX["Vertex AI<br/>Verarbeitung im Lauf, EU"]
  N8["n8n<br/>Ausführungen 7 Tage"]
  FS["Fremdsysteme<br/>Tickets, Buchungen, Entwürfe"]
  BK[("Backup<br/>etwa 3 Monate, vorgesehen")]
  DEL["privacy<br/>Löschlauf, Export, Löschung je Person"]
  W --> PG
  SLI --> PG
  TEL --> PG
  MAIL --> PG
  PG -->|"Daten des Vorgangs im Prompt"| BR
  PG -->|"Daten des Vorgangs im Prompt"| VX
  PG -->|"nach Freigabe"| N8
  N8 --> FS
  PG -->|"täglicher Dump"| BK
  PG --> EV
  DEL -->|"löscht und exportiert"| PG
  DEL -.->|"wirkt nicht"| FS
```

**Abbildung 7:** Datenfluss · Inhalte liegen in löschbaren Tabellen, der Verlauf enthält nur IDs und Codes.

- Prompts enthalten nur Daten des jeweiligen Vorgangs. Laut AWS gibt Bedrock Prompts und Antworten nicht an die Modellanbieter weiter (Entscheidung 0052). Laut Google speichert Vertex AI Prompts der Claude-Modelle nicht zur Missbrauchsprüfung und trainiert nicht damit (Entscheidung 0062).
- Was einmal in einem Fremdsystem steht (Ticket, Buchung, Slack-Nachricht), löscht die App nicht, auch nicht bei der Löschung einer Person (Entscheidungen 0024, 0033).
- Eine Löschung wirkt in Backups erst, wenn der letzte Stand mit den Daten abgelaufen ist, also nach etwa 3 Monaten (Entscheidung 0043). Logs sind JSON-Zeilen ohne Inhalte und ohne Client-Adresse; Docker hält je Container höchstens 5 × 10 MB.

### 7.2 Wo was liegt und wie es gelöscht wird

| Daten | Ort | Löschung |
| --- | --- | --- |
| Konto, Rollen, Sitzungen | `auth.*` | `delete-person`; abgelaufene Sitzungen im täglichen Löschlauf |
| Gespräche und Nachrichten, auch Telefon-Transkripte | `channels.conversations`, `channels.messages` | `delete-person`; Löschfrist für Vorgänge, gezählt ab der letzten Nachricht |
| Anruf mit HMAC der Rufnummer | `channels.phone_calls` | `delete-person --phone`; Löschfrist |
| Anfrage, Antwort, Verlauf, Rechnungsdatei | `workflows.cases`, `workflows.invoices` | `delete-person`; Löschfrist für abgeschlossene Vorgänge |
| Vorschläge und Entscheidungen | `approvals.*` | mit dem Vorgang; eigene Entscheidungen in fremden Vorgängen bleiben und zeigen „gelöschter Nutzer“ |
| Verlauf der Vorgänge | `audit.case_events` | nie; nur IDs und Codes, Nutzer-IDs sind vor Echtdaten rechtlich zu klären |
| Workflow-Zustände | `business_agent_dbos` | mit dem Vorgang; nur IDs und Codes |
| Artikel und ihre Stände | `knowledge.articles`, `knowledge.article_versions` | Frist `articles`; bei `delete-person` bleiben sie und zeigen „gelöschter Nutzer“ |
| Verlauf der Einstellungen | `config.changes` | Frist `settings_history`; Zuständige per `--assignee` geschwärzt |
| Anordnung der Startseite | `dashboard.user_layouts` | `delete-person` |
| Kontakt-Eintrag einer Mail-Adresse und sein Verlauf | `contacts.entries`, `contacts.changes` | `delete-person --email`; Einträge für Domains gehören keiner Person |
| Wissensindex | `knowledge.documents`, `chunks` | spiegelt die Quellen; nicht Teil von Export und Löschung (Entscheidung 0029) |
| n8n-Ausführungen | Datenbank `n8n` | automatisch nach 7 Tagen |

- **Export und Löschung je Person** laufen per Befehl (`python -m app.privacy.cli export-person` und `delete-person`), je E-Mail-Adresse, Rufnummer oder Name einer zuständigen Person. Ausführen kann die Löschung nur `api`, weil sie auch die Workflow-Daten in DBOS löscht.
- Eine laufende oder unklare Ausführung blockiert die Löschung. Bis sie geklärt ist, werden die übrigen offenen Freigaben der Person zurückgezogen.
- **Löschfristen** stehen in `privacy.retention_rules` für drei Datenarten: abgeschlossene Vorgänge, Artikelstände, Verlauf der Einstellungen. Alle drei sind anfangs aus. Der Löschlauf läuft einmal je Tag (UTC) und holt verpasste Läufe nach.

## 8. Backup und Wiederherstellung

```mermaid
flowchart LR
  subgraph BACKUP["Backup, täglich"]
    T["systemd-Timer 03:15"] --> P1["Ping Start an healthchecks.io"]
    P1 --> D["backup-dump<br/>pg_dump DBOS, App, n8n, mocks"]
    D --> R["backup<br/>restic, Dumps und Volumes"]
    R --> SB[("Storage Box<br/>SFTP Port 23, verschlüsselt")]
    R --> C["alte Stände entfernen, prüfen,<br/>Dumps im Klartext löschen"]
    C --> P2["Ping Exit-Status"]
  end
  subgraph RESTORE["Wiederherstellung, nur in eine frische Umgebung"]
    F["restore-files<br/>Volumes und Dumps zurück"] --> DB["restore-db<br/>Dumps laden"]
    DB --> MG["restore-migrate<br/>auf den Stand des Codes"]
    MG --> AP["restore-approvals<br/>offene Freigaben abbrechen,<br/>genehmigte ohne Ausführung unklar"]
    AP --> UP["docker compose up"]
    UP --> HC["Mensch klärt Code restored<br/>im Zielsystem"]
  end
```

**Abbildung 8:** Backup und Wiederherstellung · restic mit 7 täglichen, 4 wöchentlichen und 3 monatlichen Ständen (Entscheidung 0043).

- DBOS wird vor der App gesichert. So liegt DBOS nach dem Einspielen höchstens hinter der App, wie nach einem Absturz, und wiederholt nur Schritte, die sich gefahrlos wiederholen lassen.
- Nach dem Einspielen ist unbekannt, was nach dem Backup geschah. Offene Freigaben werden deshalb abgebrochen, genehmigte ohne Ausführung gehen in die Klärung. Gesendet wird für sie nie etwas.
- `restore-files` und `restore-db` brechen ab, wenn sie Daten vorfinden. Den ganzen Weg prüft die CI bei jedem Push mit einem lokalen Repository.
- Laut `docs/STATUS.md` ist das Backup auf dem Server noch nicht eingerichtet; die Wiederherstellung aus dem echten Backup auf der Storage Box steht aus. Die Meldung an healthchecks.io ist vorgesehen, aber ebenfalls noch nicht eingerichtet.
