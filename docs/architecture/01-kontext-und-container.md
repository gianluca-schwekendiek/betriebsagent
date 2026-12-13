# Kontext und Container

Stand: 07.12.2026 · Quellen: `docker-compose.yml`, `compose.prod.yml`, `ops/caddy/Caddyfile`, `backend/app/api/app.py`, `docs/PLAN.md`, `docs/OPERATIONS.md`, Entscheidungen 0013 bis 0053.

Der Betriebsagent ist ein KI-Agent für betriebswirtschaftliche Abläufe. In Phase 1 erledigt er zwei Workflows mit Testdaten: Ticket-Triage und Eingangsrechnungen. Lesen und vorschlagen darf er allein, schreiben in fremde Systeme nur nach der Freigabe durch einen Menschen.

## 1. Systemkontext

Wer mit dem System arbeitet und mit welchen Diensten es spricht.

```mermaid
flowchart LR
  subgraph MENSCHEN["Menschen"]
    MA["Mitarbeiter<br/>Rolle employee"]
    BU["Buchhaltung<br/>Rolle accounting"]
    LE["Leitung<br/>Rolle management"]
    AD["Admin<br/>Rolle admin"]
    AN["Anrufer<br/>extern"]
  end
  BA["Betriebsagent<br/>Web-UI, API, Agent, Workflows,<br/>n8n, Mock-Systeme"]
  subgraph DIENSTE["Externe Dienste"]
    SL["Slack<br/>Direktnachrichten"]
    SG["sipgate Flow<br/>Sprache zu Text und zurück"]
    BR["AWS Bedrock<br/>Frankfurt, EU-Profile"]
    VX["Google Vertex AI<br/>Claude, Endpunkt eu"]
    JI["Jira Cloud<br/>Testbereich SCRUM"]
  end
  subgraph BETRIEB["Betrieb"]
    GH["GitHub<br/>privates Repo, Actions, GHCR"]
    HZ["Hetzner CAX21<br/>arm64, Falkenstein"]
    SB["Hetzner Storage Box<br/>Finnland"]
    MON["UptimeRobot,<br/>healthchecks.io"]
  end
  MA -->|"Chat, Testanfragen, Freigaben im Support"| BA
  BU -->|"Rechnungen, Freigaben in Finanzen"| BA
  LE -->|"Freigaben, Dashboard, Wissen, Benchmark"| BA
  AD -->|"Einstellungen, Systeme anschließen"| BA
  MA -->|"Direktnachricht an die App"| SL
  BA -->|"Socket Mode, ausgehend"| SL
  AN -->|"Anruf"| SG
  SG -->|"Webhook mit Text-Ereignissen"| BA
  BA -->|"Modelle und Embeddings"| BR
  BA -->|"Claude-Modelle"| VX
  BA -->|"nur über n8n"| JI
  GH -->|"Images je Commit"| HZ
  HZ -->|"betreibt"| BA
  BA -.->|"Backup, vorgesehen"| SB
  MON -.->|"Prüfung, vorgesehen"| BA
```

**Abbildung 1:** Systemkontext · 5 Personengruppen, 4 externe Dienste, 4 Betriebsdienste.

- Menschen melden sich an der Web-UI mit Passwort und zweitem Faktor an. Was sie sehen und entscheiden, folgt aus Rolle (`employee`, `accounting`, `management`, `admin`) und Bereich (`support`, `finance`).
- Slack nutzt jede Person, die ihr Konto einmal per Code verknüpft hat (Entscheidung 0033); der Pfeil von „Mitarbeiter“ steht stellvertretend. Anrufer haben kein Konto und bekommen nur öffentliches Wissen (Entscheidung 0038).
- Gestrichelt ist, was laut `docs/STATUS.md` (05.12.2026) auf dem Server noch fehlt: Backup, UptimeRobot und healthchecks.io. Das Telefon bleibt dort laut `docs/OPERATIONS.md` aus, bis über sipgate entschieden ist.
- Annahme: Dieser Stand gilt am 07.12.2026 unverändert; geprüft ist nur die Doku im Repo, nicht der Server.

## 2. Container: laufende Dienste

Die Dienste, die dauerhaft laufen, und ihre Verbindungen. Alle Dienste stehen in einer einzigen Compose-Datei; der Server legt `compose.prod.yml` darüber.

```mermaid
flowchart TB
  BROWSER["Browser"]
  SIPGATE["sipgate Flow"]
  SLACK["Slack"]
  BEDROCK["AWS Bedrock<br/>eu-central-1"]
  VERTEX["Google Vertex AI<br/>Endpunkt eu"]
  JIRA["Jira Cloud"]
  MAILP["Postfach bei GMX, WEB.DE,<br/>IONOS oder STRATO"]
  subgraph EDGE["Netz phone_edge"]
    TUN["phone-tunnel<br/>Tailscale Funnel<br/>nur lokal, Profil phone-tunnel"]
  end
  subgraph DEFAULT["Netz default, mit Internet"]
    CADDY["caddy<br/>TLS, Reverse Proxy,<br/>liefert die React-Web-UI aus"]
    API["api<br/>FastAPI, Agent, DBOS-Workflows,<br/>Hintergrund-Schleifen"]
    N8N["n8n<br/>Pipelines ohne Modelle"]
    CONNECT["n8n-connect<br/>legt angeschlossene Pipelines<br/>mit der n8n-Kommandozeile an"]
  end
  subgraph BACKEND["Netz backend, intern, ohne Internet"]
    PG[("postgres<br/>PostgreSQL 18 mit pgvector")]
    MOCKS["mocks<br/>CRM, ERP, Buchhaltung,<br/>Tickets, Postfach, Zammad"]
  end
  subgraph MAILNET["Netz mail"]
    BRIDGE["mail-bridge<br/>IMAP und SMTP für n8n,<br/>speichert nichts"]
    GREEN["greenmail<br/>Test-Postfach, nur lokal und in der CI"]
  end
  SBX["sandbox<br/>ohne Netz, gVisor auf Server und CI"]
  JOBS[("Volume sandbox_jobs")]
  BROWSER -->|"HTTPS, lokal 127.0.0.1:8443, Server 443"| CADDY
  SIPGATE -->|"lokal: HTTPS nur /api/phone/"| TUN
  TUN -->|"caddy:8081, nur /api/phone/*"| CADDY
  SIPGATE -.->|"Server: direkt /api/phone/sipgate"| CADDY
  CADDY -->|"/api/* an api:8000"| API
  CADDY -->|"n8n-Editor, nur 127.0.0.1:8443"| N8N
  API -->|"SQL als Rolle app"| PG
  API -->|"Webhooks n8n:5678 mit Token"| N8N
  API -->|"Anschließen, Trennen mit Token"| CONNECT
  CONNECT -->|"n8n-CLI, Datenbank n8n"| PG
  N8N -->|"REST mit Mock-Token"| MOCKS
  N8N -->|"HTTPS, Zugang liegt in n8n"| JIRA
  N8N -->|"HTTP mit Basic Auth je Anfrage"| BRIDGE
  BRIDGE -->|"IMAPS 993, SMTPS 465"| MAILP
  BRIDGE -.->|"nur in Tests"| GREEN
  N8N -->|"eigene Datenbank n8n"| PG
  MOCKS -->|"eigene Datenbank mocks"| PG
  API -->|"Rechnungsdatei hin, Ergebnis zurück"| JOBS
  SBX -->|"liest Auftrag, schreibt Ergebnis"| JOBS
  API -->|"Modelle, Embeddings"| BEDROCK
  API -->|"Claude-Modelle"| VERTEX
  API -->|"Socket Mode, ausgehend"| SLACK
```

**Abbildung 2:** Laufende Dienste · 9 Container (lokal und in der CI dazu `greenmail`), 6 externe Gegenstellen.

- `postgres` und `mocks` hängen nur im internen Netz `backend` und erreichen das Internet nicht. `api`, `n8n` und `n8n-connect` sind zusätzlich in `backend`, um sie zu erreichen (Nachtrag 0007 vom 13.12.2026).
- `caddy` ist auf dem Server nicht in `backend`. Lokal und in der CI hängt es zusätzlich dort, weil `e2e` in seinem Netz läuft und Datenbank und Mocks direkt prüft.

- `caddy` ist der einzige Dienst mit veröffentlichten Ports. Lokal nur `127.0.0.1:8443`; auf dem Server 80 und 443 (TCP und UDP) öffentlich, 8443 weiter nur auf `127.0.0.1` für den n8n-Editor über einen SSH-Tunnel.
- `api` enthält Agent, Workflow-Engine (DBOS) und alle Hintergrund-Schleifen in einem Prozess. Fremdsysteme erreicht es nur über n8n-Webhooks im Compose-Netz; die Webhook-Pfade sperrt Caddy nach außen.
- `n8n-connect` (Entscheidung 0053) hat keinen Port nach außen. Er nimmt nur Aufträge von `api` mit dem Geheimnis `n8n_connect_token` an, legt Zugangsdaten und Workflows mit eigenen IDs (`Conn…`) an und schaltet sie ein oder aus. Die Zugangsdaten eines angeschlossenen Systems gehen dabei einmal durch `api`, gespeichert werden sie nur in n8n.
- `mail-bridge` (Entscheidung 0061) ist nur im Netz `mail` mit n8n und erreicht nur die IMAP- und SMTP-Server der vier Anbieter, in Tests GreenMail. Adresse und Passwort eines Postfachs liegen verschlüsselt in n8n und kommen mit jeder Anfrage; der Dienst speichert nichts und loggt keine Adresse und keinen Inhalt.
- `sandbox` hat kein Netz und keine Geheimnisse. Die einzige Verbindung zu `api` ist das Volume `sandbox_jobs` (Entscheidung 0036).
- `phone-tunnel` teilt nur das Netz `phone_edge` mit Caddy und erreicht dort nur den Listener `caddy:8081` (Entscheidung 0039). Auf dem Server entfällt der Tunnel.

## 3. Start der Umgebung

Ein `docker compose up -d --wait --build` startet alles. Einmal-Dienste bereiten Geheimnisse, Datenbank und n8n vor, bevor die laufenden Dienste starten.

```mermaid
flowchart LR
  INIT["init-secrets<br/>erzeugt fehlende Geheimnisse"] --> PG["postgres"]
  PG -->|"healthy"| BOOT["db-bootstrap<br/>Rollen, Datenbanken, pgvector"]
  BOOT --> MIG["migrate<br/>Alembic als app_owner"]
  BOOT --> MIGWF["migrate-workflows<br/>DBOS-Schema"]
  BOOT --> SEEDM["seed-mocks<br/>Testdaten der Mock-Systeme"]
  BOOT --> IMP["n8n-import<br/>Credentials und Workflows"]
  MIG --> SEEDU["seed-test-users<br/>nur lokal und in der CI"]
  SEEDU --> API["api"]
  MIG -.->|"Server: ohne Testnutzer"| API
  MIGWF --> API
  SBX["sandbox"] -->|"gestartet"| API
  SEEDM --> MOCKS["mocks"]
  IMP --> N8N["n8n"]
  N8N -->|"healthy"| CONN["n8n-connect"]
  API -->|"healthy"| CADDY["caddy"]
  CADDY -->|"healthy"| TUN["phone-tunnel<br/>nur mit Profil"]
```

**Abbildung 3:** Startreihenfolge laut `depends_on` · 7 Einmal-Dienste vor den laufenden Diensten.

- `api` wartet nicht auf `n8n` und `mocks`. Eine Schreibaktion wartet stattdessen im Workflow, bis die Pipeline bereit ist (Entscheidung 0021).
- Auf dem Server liegt `seed-test-users` im Profil `test-users`, das dort nie startet; `api` hängt dann direkt an `migrate` (`compose.prod.yml`).
- `seed-mocks` setzt lokal die Mock-Daten bei jedem Start zurück. Auf dem Server behält es sie (`--keep-existing`) und befüllt nur ein später hinzugekommenes System wie Zammad.

## 4. Hintergrund-Schleifen in `api`

Alles läuft im einen Prozess von `api`. Die Datenbank ist dabei die einzige Warteschlange: Ein Absturz verzögert Arbeit, verliert sie aber nicht.

| Schleife | Takt | Aufgabe | Quelle im Code |
| --- | --- | --- | --- |
| Dispatcher | 5 s und nach jeder Aktion | startet Workflows für neue Vorgänge und entschiedene Freigaben, schließt Fristen ab | `workflows/runtime.py` |
| Postfach | Compose: 15 s | liest das Mock-Postfach über n8n, je Rechnungsanhang ein Vorgang | `workflows/runtime.py`, `workflows/invoices.py` |
| Wissensabgleich | 5 min je Quelle | Dateien, Tickets, Artikel abgleichen, fehlende Embeddings ergänzen | `knowledge/service.py` |
| Chat-Folgeschleife | 1 s | schreibt je neuem Stand eines Vorgangs genau eine Antwort (Web, Slack, Telefon getrennt) | `channels/service.py` |
| Slack | dauerhaft | Socket-Mode-Verbindung, Zustellung offener Antworten | `channels/slack.py` |
| Datenschutz | 5 s, Löschlauf einmal je Tag (UTC) | Löschaufträge je Person, Löschfristen | `privacy/service.py` |
| Live-Daten | 1 s je Verbindung | meldet der offenen Seite per WebSocket nur „geändert“ | `api/routes/live.py` |

## 5. Werkzeug- und Betriebsdienste

Diese Dienste starten nur auf Befehl. Sie stehen in den Profilen `tools` und `ops`.

| Dienst | Profil | Zweck | Netz |
| --- | --- | --- | --- |
| `bedrock-key`, `slack-key`, `sipgate-key`, `tailscale-key` | `tools` | verdeckte Eingabe oder Erzeugung eines Geheimnisses, nur für Menschen | keins |
| `aws-identity` | `tools` | eigene CA und Zertifikat des Servers für IAM Roles Anywhere | keins |
| `backup-key` | `tools` | Passwort und SSH-Schlüssel des Backups | `default` |
| `dev` | `tools` | Lint, Typprüfung, Tests, Migrationen, Lockfiles | `default`, `backend` |
| `e2e` | `tools` | End-to-End-Tests über Caddy, im Netz-Namespace von `caddy` | wie `caddy` |
| `benchmark` | `tools` | Embedding-Benchmark mit lokalem Modell, ohne Bedrock-Schlüssel | `default`, `backend` |
| `backup-dump`, `backup` | `ops` | Dumps der Datenbanken, dann verschlüsseltes Backup mit restic | `backup-dump` in `backend`, `backup` in `default` |
| `restore-files`, `restore-db`, `restore-migrate`, `restore-approvals` | `ops` | Wiederherstellung in eine frische Umgebung | `restore-files` in `default`, die übrigen in `backend` |

Die Spalte „Netz“ folgt `networks` und `network_mode` in `docker-compose.yml`; ohne Angabe gilt `default`. Die Einmal-Dienste beim Start (`db-bootstrap`, Migrationen, Seeds, `n8n-import`) hängen nur in `backend`.
