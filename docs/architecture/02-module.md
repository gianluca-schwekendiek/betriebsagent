# Backend-Module

Stand: 07.12.2026 · Quellen: `backend/app/*/interface.py`, die Importe in `backend/app`, `backend/app/*/models.py`, `[tool.importlinter]` und `[tool.ruff.lint]` in `pyproject.toml`, Migrationen unter `backend/migrations/versions`, Entscheidungen 0010 bis 0012, 0025, 0044, 0046, 0049.

Das Backend ist ein modularer Monolith: ein Python-Paket `app`, ein Prozess, aber harte Grenzen zwischen 14 Fachmodulen. Gemeinsame Infrastruktur ohne Tabellen und ohne Fachlogik liegt in `app/core` (Settings, Datenbank, Logging).

Drei Regeln halten die Grenzen:

- Über Modulgrenzen wird nur `app.<modul>.interface` importiert. import-linter prüft das in jedem `lint`-Lauf.
- Jede Tabelle gehört genau einem Modul und liegt im Postgres-Schema mit dem Namen des Moduls. Kein Modul liest oder schreibt fremde Tabellen.
- Verweise zwischen Modulen sind nur IDs, keine Fremdschlüssel über Schemas hinweg.

## 1. Abhängigkeiten im fachlichen Kern

Die Pfeile zeigen echte Importe von `app.<modul>.interface`, ermittelt aus dem Code. Ein Pfeil heißt „importiert“. Jedes Modul importiert zusätzlich `core`; diese Pfeile fehlen der Übersicht halber.

```mermaid
flowchart TB
  CH["channels<br/>Web-Chat, Slack, Telefon"]
  WF["workflows<br/>Vorgänge, Prozesse, WorkflowEngine"]
  AG["agent<br/>ModelClient, Tools, Prompts"]
  AP["approvals<br/>Freigaben, einmalige Ausführung"]
  KN["knowledge<br/>Quellen, Abgleich, Suche"]
  CO["connectors<br/>n8n-Client, kanonisches Modell,<br/>Vorlagen und Anschlüsse"]
  SB["sandbox<br/>Übergabe an den Runner"]
  AU["audit<br/>Verlauf case_events"]
  AUTH["auth<br/>Nutzer, Rollen, Bereiche, Sitzungen"]
  CH --> WF
  CH --> AG
  CH --> AP
  CH --> AUTH
  WF --> AG
  WF --> AP
  WF --> AU
  WF --> CO
  WF --> SB
  AG --> KN
  AG --> CO
  AP --> AU
  KN --> CO
  KN --> AUTH
```

**Abbildung 1:** Fachlicher Kern · 9 Module, 14 Abhängigkeiten, keine Zyklen.

- `channels` bringt Nachrichten aus Web, Slack und Telefon in eine Form und legt über `workflows` je Nachricht einen Vorgang an.
- `workflows` steuert die Prozesse. Es ruft das Modell nur über `agent`, liest Rechnungsdateien nur über `sandbox` und schreibt nach außen nur in `workflows/execution.py`, aufgerufen über `ApprovalService.execute_once`.
- `agent` ist das einzige Modul mit Modellaufrufen. Es liest Fremdsysteme über `connectors` und sucht über `knowledge`; schreiben kann es nicht.
- `connectors`, `audit`, `auth` und `sandbox` hängen nur an `core`. Sie sind die Blätter des Graphen.

## 2. `api` und die Querschnittsmodule

`api` ist der Einstieg (`app.main` ruft `app.api.interface.create_app`). Es verdrahtet alle Module und importiert jedes außer `connectors`. Die Querschnittsmodule nutzen die Kernmodule nur über deren Interfaces.

```mermaid
flowchart TB
  API["api<br/>HTTP, WebSocket, Verdrahtung"]
  PR["privacy<br/>Löschfristen, Export, Löschung"]
  CF["config<br/>Betriebswerte für Admins"]
  DA["dashboard<br/>Startseite je Person und Rolle"]
  CT["contacts<br/>Stufen je Absender"]
  BM["benchmark<br/>Testsätze, Läufe"]
  AP["approvals"]
  AU["audit"]
  AUTH["auth"]
  CH["channels"]
  KN["knowledge"]
  WF["workflows"]
  AG["agent"]
  API --> PR
  API --> CF
  API --> DA
  API --> CT
  API --> BM
  PR --> AP
  PR --> AU
  PR --> AUTH
  PR --> CH
  PR --> CF
  PR --> DA
  PR --> CT
  PR --> KN
  PR --> WF
  CF --> AG
  CF --> AP
  BM --> AG
  BM --> AP
  BM --> KN
  DA --> AUTH
```

**Abbildung 2:** Querschnitt · `api` oben, `privacy` greift über neun Interfaces auf die anderen Module zu.

- `privacy` löscht und exportiert über die Interfaces der anderen Module, nie über deren Tabellen. Nur `api` darf es importieren.
- `config` prüft geänderte Werte mit den Regeln von `agent` und `approvals`. Kein Fachmodul importiert `config`: `api` reicht die aktuellen Werte als Funktion `CurrentSettings` weiter (Entscheidung 0046).
- `benchmark` läuft als CLI im Container `api` und schreibt weder Vorgänge noch Freigaben (Entscheidung 0041).
- Nicht gezeichnet: `api` importiert zusätzlich `agent`, `approvals`, `audit`, `auth`, `channels`, `knowledge`, `sandbox` und `workflows`.

## 3. Module im Überblick

| Modul | Aufgabe | Importiert (ohne `core`) |
| --- | --- | --- |
| `api` | Endpunkte unter `/api`, WebSocket `/api/live`, Start und Stopp aller Schleifen | alle außer `connectors` |
| `channels` | Unterhaltungen, Nachrichten, Slack (Bolt, Socket Mode), Telefon (sipgate Flow) | `agent`, `approvals`, `auth`, `workflows` |
| `agent` | Pydantic-AI-Agenten, Tools, Prompts, Embedder, Kostengrenze | `connectors`, `knowledge` |
| `workflows` | Vorgänge, Rechnungen, Prozesse `propose`, `intake`, `execute`, Dispatcher, DBOS | `agent`, `approvals`, `audit`, `connectors`, `sandbox` |
| `approvals` | Freigaben, Aktionsregeln, Fingerabdruck, höchstens eine Ausführung | `audit` |
| `knowledge` | Quellen (Dateien, Tickets, Artikel), Abgleich, Suche mit Rechtefilter | `auth`, `connectors` |
| `connectors` | `SystemReader`, `SystemWriter`, n8n-Client, kanonische Objekte, Pipeline-Status, Vorlagen und Anschlüsse über `n8n-connect` (0053; `api` erreicht sie über `workflows`) | – |
| `sandbox` | gibt Rechnungsdateien an den Runner und prüft dessen Ergebnis | – |
| `audit` | nur anfügbarer Verlauf `case_events`, Tageskosten | – |
| `auth` | Nutzer, Rollen, Bereiche, Sitzungen, TOTP, Limits je Adresse | – |
| `privacy` | Löschfristen, täglicher Löschlauf, Export und Löschung je Person | `approvals`, `audit`, `auth`, `channels`, `config`, `contacts`, `dashboard`, `knowledge`, `workflows` |
| `config` | Betriebswerte mit Verlauf, wirksam ohne Neustart | `agent`, `approvals` |
| `dashboard` | Anordnung der Startseite je Person, Standard je Rolle | `auth` |
| `contacts` | Stufen je Adresse oder Domain für Antworten auf Mails (Entscheidung 0063) | – |
| `benchmark` | Testsätze, Läufe, Ergebnisse je Modell | `agent`, `approvals`, `knowledge` |

Außerhalb von `app` liegen drei getrennte Pakete: `mock_systems` (Dienst `mocks`), `sandbox_runner` (Dienst `sandbox`) und `mail_bridge` (Dienst `mail-bridge`, Entscheidung 0061). Sie importieren `app` nicht und umgekehrt.

## 4. Import-Verträge

Die Verträge stehen in `pyproject.toml` und laufen mit `docker compose run --rm dev lint`. Laut `docs/NACHWEISE.md` sind es 14 von 14 eingehaltene Verträge.

| ID | Regel |
| --- | --- |
| `module-interfaces` | Importe über Modulgrenzen nur über `app.<modul>.interface` |
| `core-independent` | `app.core` importiert kein Fachmodul |
| `mocks-independent` | `app`, `mock_systems`, `sandbox_runner` und `mail_bridge` importieren einander nicht |
| `untrusted-files-in-sandbox` | `lxml` nur im Runner, `pypdf` nur im Runner und in `knowledge` (eigene Dateien) |
| `sandbox-importers` | `app.sandbox` nur aus `api` und `workflows` |
| `dbos-engine-only` | `dbos` nur in `app.workflows.dbos_engine` |
| `models-agent-only` | `pydantic_ai`, `boto3`, `botocore`, `fastembed`, `huggingface_hub` nur in `agent` |
| `slack-channels-only` | `slack_bolt`, `slack_sdk` nur in `channels` |
| `connectors-importers` | `app.connectors` nur aus `agent`, `knowledge` und `workflows` |
| `privacy-on-top` | `app.privacy` nur aus `api` |
| `config-importers` | `app.config` nur aus `api` und `privacy` |
| `dashboard-importers` | `app.dashboard` nur aus `api` und `privacy` |
| `contacts-importers` | `app.contacts` nur aus `api` und `privacy`; die Workflows bekommen die Stufe eines Absenders als Funktion |
| `no-module-cycles` | keine Zyklen zwischen den Modulen |

Dazu kommen zwei Sperren in Ruff (`TID251`): `open_writer` ist nur in `backend/app/workflows/execution.py` erlaubt, also nur nach einer Freigabe. `pydantic_ai.durable_exec` ist im App-Code verboten, weil es `dbos` importieren würde. Dynamische Importe erkennt keine der Regeln (Entscheidung 0025).

## 5. Tabellen je Modul

Jedes Modul mit Tabellen hat eine eigene `MetaData` mit seinem Schema (`app/core/db.py`, `module_metadata`). Alle Schemas gehören der Rolle `app_owner`; die API arbeitet als Rolle `app` ohne DDL (Entscheidung 0044).

| Modul | Schema | Tabellen | Besonderheit |
| --- | --- | --- | --- |
| `auth` | `auth` | `users`, `roles`, `areas`, `user_roles`, `user_areas`, `sessions`, `recovery_codes` | Passwort als Argon2id, TOTP-Geheimnis verschlüsselt, Token nur als Hash |
| `audit` | `audit` | `case_events` | nur anfügbar: Trigger und für `app` nur `INSERT`, `SELECT`; keine Inhalte |
| `approvals` | `approvals` | `approvals`, `executions` | höchstens eine Ausführung je Freigabe |
| `workflows` | `workflows` | `cases`, `invoices`, `mail_cases`, `mailbox_state` | Inhalte der Vorgänge und Rechnungsdateien |
| `channels` | `channels` | `conversations`, `messages`, `slack_links`, `slack_link_codes`, `phone_calls` | Rufnummer nur als HMAC |
| `knowledge` | `knowledge` | `documents`, `chunks`, `chunk_embeddings`, `sync_state`, `articles`, `article_versions` | `article_versions` nur anfügbar; Löschfunktion `delete_expired_articles` |
| `connectors` | `connectors` | `pipeline_status`, `connections`, `connection_changes` | nur Zeiten, Codes, Zähler, Adressen; nie Zugangsdaten; `connection_changes` nur anfügbar |
| `privacy` | `privacy` | `retention_rules`, `retention_runs`, `erasure_jobs` | Löschauftrag ohne E-Mail-Adresse |
| `config` | `config` | `entries`, `changes` | `changes` nur anfügbar; Funktionen `delete_expired_changes`, `redact_assignee` |
| `dashboard` | `dashboard` | `user_layouts`, `role_defaults` | |
| `contacts` | `contacts` | `entries`, `changes` | Mail-Adressen; Export und Löschung je Adresse |
| `benchmark` | `benchmark` | `runs`, `results` | |
| `agent`, `api`, `sandbox` | – | keine | |

Außerhalb der App-Datenbank `business_agent`:

- `business_agent_dbos`: Zustände der DBOS-Workflows. DBOS migriert sie selbst; gespeichert werden nur IDs und Codes (Entscheidung 0022).
- `n8n`: Datenbank und Rolle von n8n, mit seinen Credentials und Ausführungen.
- `mocks`: ein Schema je Mock-System (`crm`, `erp`, `accounting`, `tickets`, `mail`).

### 5.1 Vorgang, Freigabe, Verlauf und Gespräch

Die zentralen Tabellen und wie sie zusammenhängen. Durchgezogene Linien sind Fremdschlüssel im selben Schema, gestrichelte Linien nur gespeicherte IDs ohne Fremdschlüssel, meist über Schemagrenzen hinweg.

```mermaid
erDiagram
  workflows_cases ||--o| workflows_invoices : "Datei der Rechnung"
  workflows_cases ||..o| approvals_approvals : "case_id"
  approvals_approvals ||--o| approvals_executions : "einzige Ausführung"
  workflows_cases ||..o{ audit_case_events : "case_id"
  channels_conversations ||--o{ channels_messages : "enthält"
  channels_messages }o..o| workflows_cases : "case_id"
  channels_phone_calls }o--o| channels_conversations : "Transkript"
  workflows_invoices }o..o| workflows_cases : "query_case_id, Folgevorgang"

  workflows_cases {
    uuid id PK
    string task "support, triage, invoice, phone"
    string status "new, waiting, unclear, completed, needs_human, deleting"
    string area "support oder finance"
    uuid requested_by
    text request_text
    text answer_text
    jsonb history
  }
  workflows_invoices {
    uuid case_id PK
    string source "upload oder mail"
    bytes content
    string sha256
    jsonb fields
    string proposal "book oder query"
  }
  approvals_approvals {
    uuid id PK
    uuid case_id
    string action
    string system
    jsonb proposed_args
    string fingerprint
    string status "pending, approved, rejected, expired, cancelled"
    uuid decided_by
  }
  approvals_executions {
    uuid approval_id PK
    timestamptz deadline_at
    string outcome "executed, not_executed, unknown"
    string resolution "executed, not_executed"
  }
  audit_case_events {
    bigint seq PK
    uuid case_id
    string kind
    string actor "user, agent, system"
    string model
    int input_tokens
    decimal cost_usd
  }
  channels_conversations {
    uuid id PK
    string channel "web, slack, phone"
    uuid owner_id
  }
  channels_messages {
    uuid id PK
    uuid conversation_id
    string role "user oder agent"
    text text
    uuid case_id
  }
  channels_phone_calls {
    string session_id PK
    string state
    string caller_hmac
    uuid conversation_id
  }
```

**Abbildung 3:** Kern-Tabellen · 8 Tabellen aus 4 Schemas, gezeigt sind nur die wichtigsten Spalten.

- Ein Vorgang hat höchstens eine Freigabe (`run_no` ist fest 1) und jede Freigabe höchstens eine Ausführung. Das sichert „höchstens einmal schreiben“.
- `case_events` enthält nur IDs, Codes, Modell, Dauer, Tokens und Kosten. Inhalte stehen in den löschbaren Tabellen von `workflows`, `approvals` und `channels`.
- Eine Nachricht der Person trägt die ID ihres Vorgangs. Ein Anruf verweist auf sein Gespräch; sein Eigentümer ist ein Pseudonym je Anruf, kein Konto.
- Wird eine Buchung abgelehnt, entsteht ein Folgevorgang mit der Rückfrage; `query_case_id` merkt ihn sich.

### 5.2 Wissen

```mermaid
erDiagram
  knowledge_documents ||--o{ knowledge_chunks : "Abschnitte"
  knowledge_chunks ||--o{ knowledge_chunk_embeddings : "je Modell"
  knowledge_articles ||--o{ knowledge_article_versions : "jeder Stand"
  knowledge_articles ||..o| knowledge_documents : "Quelle articles"

  knowledge_documents {
    uuid id PK
    string source "files, tickets, articles"
    string external_id
    bool public
    array roles
    array areas
  }
  knowledge_chunks {
    uuid id PK
    uuid document_id FK
    string heading
    text content
    tsvector search "deutsch"
  }
  knowledge_chunk_embeddings {
    uuid chunk_id PK
    string model PK
    vector embedding
  }
  knowledge_articles {
    uuid id PK
    string title
    text text
    bool public
    int version
    bool archived
  }
  knowledge_article_versions {
    uuid article_id PK
    int version PK
    string action
    uuid changed_by
  }
```

**Abbildung 4:** Wissen · Index aus Dokumenten, Abschnitten und Embeddings, daneben die bearbeitbaren Artikel.

- Der Index spiegelt die Quellen. Jedes Dokument trägt `public`, `roles` und `areas`; danach filtert die Suche in der SQL-Abfrage selbst.
- Embeddings liegen je Modell getrennt, ohne Vektorindex. pgvector sucht damit exakt, und der Rechtefilter verliert keine Treffer (Entscheidung 0029).
- Artikel sind die dritte Quelle neben Dateien und Tickets. Ein Artikel erscheint im Index als Dokument der Quelle `articles`; die Verbindung ist eine ID, kein Fremdschlüssel (Entscheidung 0047).
