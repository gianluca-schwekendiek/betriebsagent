# Betriebsagent: Umsetzungsplan Prototyp

Stand: 25.11.2026, für Meilenstein 3 angepasst am 30.11.2026 (Entscheidungen 0021 bis 0027), für Meilenstein 4 am 02.12.2026 (Entscheidungen 0028 und 0029), für Meilenstein 6 am 03.12.2026 (Entscheidungen 0036 und 0037) · Repo-Fassung des freigegebenen Umsetzungsplans (Dokument-Revision 26). Die Diagramme sind für das Repo als Mermaid nachgezeichnet; bei Abweichungen gilt der Text. „Du“ meint den Projektinhaber.

## Ziel, Scope und Entscheidungen

Der Prototyp zeigt an zwei Abläufen, Ticket-Triage und Eingangsrechnungen, dass ein Agent betriebswirtschaftliche Vorgänge mit Freigabe sicher erledigt. Alles Weitere folgt in zwei Ausbauphasen.

| Thema | Entscheidung für Phase 1 | Später |
| --- | --- | --- |
| Zweck | Portfolio, eigene Nutzung, Echtbetrieb beim Kunden | Mandanten-Produkt ist kein Ziel |
| Stack | Python, FastAPI, Pydantic AI, PostgreSQL + pgvector, React |  |
| Architektur | Modularer Monolith, Workflows hinter einem Interface | Temporal als Rückgrat möglich |
| Workflow-Engine | DBOS |  |
| Pipelines | n8n, selbst gehostet |  |
| Modelle | AWS Bedrock mit EU-Inferenzprofil oder, ohne EU-Profil, direkt in Frankfurt (Entscheidung 0052), oder Claude über Google Vertex AI mit dem Endpunkt `eu` (Entscheidung 0062), kein Gateway | Bifrost, weitere Anbieter |
| Kanäle | Web-UI, Slack, Telefon eingehend über sipgate Flow | Teams, ausgehende Anrufe, Voice in Browser, Teams und eigener App |
| Erste Workflows | Ticket-Triage, Eingangsrechnungen | Angebot bis Rechnung, Mahnwesen, Terminvergabe, Stammdatenpflege, Kundenanfragen, Bestellung und Lager, Reporting |
| PM-Tool | Jira | Teamwork, Asana, ClickUp, monday, OpenProject, Trello, Linear |
| Autonomie | Jede Schreibaktion braucht eine Freigabe | Stufen je Prozessklasse |
| Wissen | Beispieldaten, Sync alle paar Minuten, Rechte nach Rolle und Bereich | Echte Quellen |
| Daten | Nur Testdaten und Mock-Systeme | Kunden- und Mitarbeiterdaten, gespeicherte Transkripte |
| Workspace | Isolierte Sandbox und eigene Dienstkonten |  |
| Betrieb | Neuer VPS, 50 bis 200 € pro Monat |  |
| Umsetzung | Claude Code mit Opus 5.5 und ultracode |  |

Nicht in Phase 1: Teams, ausgehende Anrufe, echte Kundensysteme, ein eigener Workflow-Editor und Abläufe, die über Personal oder Bonität entscheiden.

## Architektur

Ein modularer Monolith: Alle Kanäle sprechen mit einem Agent-Core, nur er ruft Modelle, und Fremdsysteme erreicht er ausschließlich über n8n-Pipelines.

```mermaid
flowchart TB
  subgraph K["Kanäle"]
    WEB["Web-UI"]
    SLACK["Slack"]
    TEL["Telefon über sipgate Flow"]
    TEAMS["Teams, ab Phase 2"]
  end
  subgraph C["Agent-Core: einzige Stelle mit Modellaufrufen"]
    WF["Workflows mit DBOS"]
    APP["Freigaben"]
    KNOW["Wissen"]
    BENCH["Benchmark"]
  end
  subgraph D["Daten und Pipelines"]
    PG[("Postgres mit pgvector")]
    N8N["n8n-Pipelines"]
    SBX["Sandbox-Workspace"]
    SVC["Dienstkonten"]
  end
  BED["AWS Bedrock, EU-Inferenzprofil,<br/>oder Google Vertex AI, Endpunkt eu"]
  EXT["Fremdsysteme und Mock-Systeme"]
  K --> C
  C --> D
  C -->|Modellaufrufe| BED
  N8N -->|Lesen, Schreiben, Ereignisse| EXT
```

**Abbildung:** Zielarchitektur Phase 1 · 3 Schichten, 2 Anbindungen nach außen

Kanäle sprechen nur mit dem Agent-Core. Fremdsysteme erreicht er ausschließlich über n8n-Pipelines, Modelle ausschließlich über Bedrock und Vertex AI (Entscheidung 0062).

| Modul | Aufgabe | Schnittstelle |
| --- | --- | --- |
| `api` | Endpunkte für Web-UI, Slack-Ereignisse, sipgate-Webhooks und n8n-Rückrufe | REST und WebSocket |
| `channels` | Ein Adapter je Kanal, der Nachrichten in ein einheitliches Format bringt | `ChannelAdapter` |
| `agent` | Pydantic-AI-Agenten, Tools und Prompts; einzige Stelle mit Modellaufrufen | `ModelClient` |
| `workflows` | Geschäftsprozesse als DBOS-Workflows mit Zustand, Pausen und Wiederanlauf | `WorkflowEngine` |
| `approvals` | Freigabe-Queue, Entscheidungen, Autonomie-Regeln je Prozessklasse | REST, Slack-Buttons |
| `knowledge` | Ingestion, Sync und Suche mit Rechtefilter | `KnowledgeSource` |
| `connectors` | Aufruf der n8n-Pipelines, kanonisches Datenmodell | `SystemReader`, `SystemWriter` |
| `benchmark` | Testfälle, Läufe und Auswertung je Modell | CLI und Dashboard |
| `audit` | Lückenloser Verlauf je Vorgang, Quelle des Live-Verlaufs | Ereignis-Tabelle, WebSocket-Stream ab Meilenstein 8 |
| `auth` | Nutzer, Rollen und Bereiche | Sitzungen, OIDC-fähig |
| `privacy` | Löschfristen, täglicher Löschlauf, Export und Löschung je Person über alle Module | CLI, Löschläufe im Prozess von `api` |
| `sandbox` | Übergibt Dateien unbekannter Herkunft an den getrennten Runner (gVisor, ohne Netz) und prüft dessen Ergebnis | `SandboxRunner` |
| `web` | React-Oberfläche mit Chat, Dashboard, Freigaben und Verlauf |  |

Vier Regeln halten die Module austauschbar:

- Module rufen einander nur über ihre Interfaces auf und lesen keine fremden Tabellen.
- Modellaufrufe gibt es ausschließlich in `agent`; n8n-Workflows enthalten keine.
- Jede Schreibaktion nach außen läuft über `approvals` und landet in `audit`.
- Sprache zu Text und zurück erledigt `voicegw` (eigener SIP-Trunk mit Asterisk, Entscheidung 0065) oder, umschaltbar, sipgate Flow; der Core sieht nur Text-Ereignisse.

Das Interface `WorkflowEngine` ist der vorbereitete Weg zu Variante B: Temporal kann DBOS später ersetzen, ohne dass sich die Workflows selbst ändern.

## Datenmodell

Ein kanonisches Datenmodell entkoppelt den Agenten von den Fremdprogrammen: Jede Pipeline übersetzt ihr Programm in dieselben sieben Objekte.

| Kanonisches Objekt | Wichtige Felder | Typische Quelle |
| --- | --- | --- |
| Kontakt (Kunde, Lieferant) | Name, Typ, Adresse, USt-ID | CRM, ERP |
| Artikel | Nummer, Bezeichnung, Preis, Bestand | ERP/WaWi, Shop |
| Beleg (Angebot, Auftrag, Rechnung, Eingangsrechnung) | Typ, Nummer, Positionen, Beträge, Status, Datei | ERP, Buchhaltung |
| Ticket | Betreff, Kategorie, Dringlichkeit, Status, Kontakt | Ticketsystem, Jira |
| Aufgabe | Titel, Projekt, Zuständig, Fällig, Status | PM-Tool |
| Termin | Zeitraum, Teilnehmer, Ort, Bezug | Kalender |
| Nachricht | Absender, Empfänger, Betreff, Text, Anhänge, Status (empfangen oder Entwurf) | Postfach |

Jedes Objekt trägt `source_system`, `external_id` und `synced_at`. So lassen sich Änderungen zurückverfolgen und Dubletten erkennen.

Nachtrag vom 08.12.2026 (Entscheidung 0055): Ein Beleg nennt zusätzlich `partner_vat_id`, die USt-IdNr. des Partners, sofern das System sie kennt. Damit verknüpft das Backend einen Lieferanten über Systeme mit eigenen IDs hinweg.

| Tabellen des Agenten | Inhalt |
| --- | --- |
| `users`, `roles`, `areas` | Nutzer, Rollen und Bereiche für die Rechte |
| `conversations`, `messages` | Unterhaltungen je Kanal, auch Telefon-Transkripte |
| `cases` | Ein Vorgang, etwa ein Ticket oder ein Beleg, mit Status; gehört zu `workflows`. Die Workflow-IDs ergeben sich aus den IDs des Vorgangs und der Freigabe |
| `case_events` | Jeder Schritt eines Vorgangs: Tool-Aufruf, Ergebnis, Modell, Dauer, Kosten |
| `approvals`, `executions` | Freigabe-Anfragen mit Vorschlag, Entscheidung, Entscheider und Zeit; dazu je Freigabe höchstens eine Ausführung mit Ergebnis |
| `documents`, `chunks` | Wissensquellen, Abschnitte, Embeddings, Rollen- und Bereichs-Tags |
| `sync_state` | Stand je Quelle: Cursor, letzter Lauf, Fehler |
| `canonical_*` | Die sechs kanonischen Objekte |
| `benchmark_cases`, `benchmark_runs`, `benchmark_results` | Testfälle, Läufe und Messwerte je Modell |
| `retention_rules`, `retention_runs`, `erasure_jobs` | Löschfristen je Datenart, tägliche Löschläufe und Löschaufträge je Person; gehören zu `privacy` |
| `invoices`, `mailbox_state` | Eingangsrechnungen mit Datei, gelesenen Werten und Prüfergebnis; Leseposition des Postfachs; gehören zu `workflows` (Entscheidung 0037) |

DBOS legt seine Workflow-Zustände in einer eigenen Datenbank (`business_agent_dbos`) auf demselben Postgres-Server ab und migriert sie selbst, bevor `api` startet. Alle anderen Migrationen laufen über Alembic. Jede Tabelle gehört genau einem Modul.

## Workflows Phase 1

Beide Workflows folgen demselben Muster: Lesen und vorschlagen darf der Agent allein, schreiben nur nach Freigabe.

### Freigabe-Mechanik

1. Jedes Tool, das nach außen schreibt, ist in Pydantic AI mit `requires_approval=True` registriert.
2. Ruft das Modell ein solches Tool auf, endet der Lauf mit einer Freigabe-Anfrage ([Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)). Er wird nicht fortgesetzt.
3. Der Workflow legt die Anfrage in `approvals` ab und endet. Während der Wartezeit, bei Bedarf über Tage, läuft kein Workflow.
4. Die Entscheidung kommt aus der Web-UI oder ab Meilenstein 5 aus Slack: freigeben, ändern oder ablehnen.
5. Nach dem Ja startet ein neuer Workflow ohne Modellaufruf. Er reserviert die Ausführung, ruft die n8n-Pipeline höchstens einmal auf und protokolliert das Ergebnis. Ist es unklar, klärt ein Mensch es im Zielsystem (Entscheidung 0021).

Die Autonomie-Stufen kommen später über Regeln je Prozessklasse, zum Beispiel: Jira-Kommentar ohne Freigabe, Statuswechsel mit Freigabe.

### Ticket-Triage

```mermaid
flowchart TD
  IN["1 Eingang: Web-Chat, Slack, Telefon,<br/>neues Jira-Ticket"] --> CLS["2 Anliegen einordnen"]
  CLS --> READ["3 Wissen durchsuchen,<br/>Ticket und Kontakt abrufen"]
  READ --> DEC{"Auskunft oder<br/>Änderung in Jira?"}
  DEC -->|Auskunft, Treffer belastbar| ANS["4 Antwort mit Quellen"]
  DEC -->|Auskunft, kein belastbarer Treffer| HAND["7 Übergabe an einen Menschen"]
  DEC -->|Änderung| PROP["5 Vorschlag für die Jira-Aktion"]
  PROP --> APPR{{"Freigabe durch einen Menschen"}}
  APPR -->|freigegeben oder geändert| ACT["6 Aktion über die n8n-Pipeline in Jira,<br/>Ergebnis im Verlauf"]
  APPR -->|abgelehnt| HAND
```

**Abbildung:** Ticket-Triage · 7 Schritte, 1 Entscheidung, 1 Freigabe

Auskunft gibt der Agent direkt. Jede Änderung in Jira wartet auf die Freigabe, eine Ablehnung führt zur Übergabe an einen Menschen.

- Eingänge: Web-Chat, Slack, Telefon und neue Jira-Tickets über einen n8n-Trigger.
- Lesende Tools: Wissenssuche, Ticket und Kontakt abrufen.
- Schreibende Tools: Ticket anlegen, kommentieren, Status und Zuweisung ändern.
- Reine Auskunft beantwortet der Agent direkt und nennt seine Quellen. Findet er nichts Belastbares, übergibt er an einen Menschen.

### Eingangsrechnungen

```mermaid
flowchart TD
  IN["1 Eingang: Postfach des Agenten<br/>oder Upload"] --> PARSE["2 Format erkennen und Daten lesen:<br/>XML direkt, Modell nur bei PDF ohne Struktur"]
  PARSE --> CHK{"Prüfung: Pflichtangaben, Dublette,<br/>Abgleich mit Bestellung und Lieferant"}
  CHK -->|stimmt| PROP["3 Buchungsvorschlag"]
  CHK -->|stimmt nicht| QRY["6 Rückfrage als Entwurf"]
  PROP --> APPR{{"Freigabe durch einen Menschen"}}
  APPR -->|freigegeben| BOOK["4 Buchung im Mock-System anlegen"]
  BOOK --> FILE["5 Beleg ablegen, Ergebnis im Verlauf"]
  APPR -->|abgelehnt| QRY
```

**Abbildung:** Eingangsrechnungen · 6 Schritte, 1 Prüfung, 1 Freigabe

Stimmt etwas nicht oder wird die Buchung abgelehnt, entsteht eine Rückfrage als Entwurf. Gebucht wird erst nach dem Ja.

- Eingänge: Postfach des Agenten und Upload in der Web-UI.
- Testformate: XRechnung (reines XML), ZUGFeRD (PDF mit eingebettetem XML) und einfache PDF. Den Empfang von E-Rechnungen müssen inländische Unternehmen seit dem 1. Januar 2025 beherrschen ([DATEV](https://www.datev.de/web/de/unternehmen/loesungen/themen-im-fokus/aktuelle-themen-fuer-unternehmen/e-rechnung-ab-2027)).
- Strukturierte Daten liest der Workflow direkt aus dem XML. Ein Modell kommt nur bei PDF ohne Struktur zum Einsatz.
- Prüfungen: Pflichtangaben, Dublette, Abgleich mit Bestellung und Lieferant im Mock-ERP.
- Schreibende Tools: Buchung anlegen, Beleg ablegen, Rückfrage als Entwurf erzeugen.
- Umsetzung in M6: Beleg ablegen ist Teil der Buchung, eine abgelehnte Buchung führt zu einem Folgevorgang mit der Rückfrage, das Postfach ist in Phase 1 ein Mock (Entscheidung 0037).

## Wissensdatenbank

Die Wissensdatenbank bleibt aktuell, weil jede Quelle alle fünf Minuten inkrementell abgeglichen wird. Sie bleibt sicher, weil die Rechte vor der Suche greifen.

```mermaid
flowchart LR
  subgraph E["Einlesen im Takt"]
    direction LR
    SRC["Quellen"] --> SYNC["Abgleich: Änderungen und<br/>Löschungen seit Cursor"] --> PREP["Aufbereiten: Text, Abschnitte,<br/>Embedding, Rollen und Bereiche"]
  end
  IDX[("Index: Volltext und Vektor<br/>in Postgres")]
  subgraph A["Antworten"]
    direction LR
    Q["Frage"] --> ACL["Rechtefilter"] --> SEARCH["Suche"] --> ANS["Antwort mit Quellen"]
  end
  PREP --> IDX
  IDX --> SEARCH
```

**Abbildung:** Wissensdatenbank · Einlesen und Antworten, 8 Schritte

Links läuft das Einlesen im Takt, rechts die Antwort auf eine Frage. Beide treffen sich am Index, und die Suche sieht nur Abschnitte, die der Fragende lesen darf.

- **Quelle in Phase 1:** Beispieldaten des Beispielunternehmens als Dateien (Markdown, PDF, DOCX) und die Ticket-Historie aus dem Mock-System.
- **Sync:** Standard fünf Minuten, je Quelle einstellbar. Jede Quelle implementiert `KnowledgeSource` mit drei Methoden: Änderungen seit Cursor, Dokument abrufen, Löschungen seit Cursor.
- **Aufbereitung:** Text extrahieren, in Abschnitte teilen, je Abschnitt Volltext-Index und Embedding schreiben. Jeder Abschnitt trägt Quelle, Stand, erlaubte Rollen und Bereiche.
- **Löschungen:** Was in der Quelle gelöscht oder entzogen wird, verschwindet beim nächsten Lauf aus dem Index.
- **Suche:** Volltext und Vektor kombiniert. Der Rechtefilter ist Teil der Datenbankabfrage, nicht ein Schritt danach.
- **Antwort:** Immer mit Quellenangabe. Ohne belastbaren Treffer sagt der Agent, dass er es nicht weiß.
- **Rechte:** Rollen wie Mitarbeiter, Buchhaltung und Leitung, dazu Bereiche wie Support und Finanzen. Anrufer am Telefon gelten als extern und sehen nur öffentliche Inhalte.

Embedding-Modell ist Titan Text Embeddings V2 in Frankfurt; der Benchmark vergleicht es mit einem lokal laufenden Modell (Entscheidung 0029). Nach dem Benchmark in M8 ist die Wahl offen: Titan war schwächer als das lokale Modell und Cohere Embed v4 (0041). Spätere Quellen wie SharePoint, Wiki, Tickets und E-Mails hängen an derselben Schnittstelle; wo eine Quelle Webhooks bietet, kommt die Änderung sofort.

## Kanäle

Phase 1 startet mit drei Kanälen: Web-UI, Slack und eingehendes Telefon. Alle liefern dasselbe Nachrichtenformat an den Core.

| Kanal | Technik | Was er kann | Phase |
| --- | --- | --- | --- |
| Web-UI | React, WebSocket | Chat, Upload, Freigaben, Dashboard | 1 |
| Slack | Slack-App mit Bolt für Python | Fragen im Thread, Freigabe-Buttons, Benachrichtigungen | 1 |
| Telefon eingehend | sipgate Flow per Webhook | Auskunft aus dem Wissen, Übergabe an einen Menschen | 1 |
| Telefon eingehend, eigene Telefonie | SIP-Trunk, Asterisk und Voice-Gateway mit Pipecat (Entscheidung 0065) | wie oben, dazu eigene Stimme; sipgate Flow bleibt umschaltbar | 1 (M10) |
| Telefon ausgehend | sipgate Flow per API-Aufruf | Rückrufe und Erinnerungen | 2 |
| Teams | Teams SDK oder Microsoft 365 Agents SDK für Python | Wie Slack | 2 |
| Voice im Browser | WebRTC, zum Beispiel LiveKit selbst gehostet | Sprechen mit dem Agenten in der Web-UI | 2 |
| Voice in Teams und eigener App | Offen |  | 3 |

Jeder Adapter übersetzt in zwei Formate: eingehend Kanal, Unterhaltung, Absender mit Rolle, Text und Anhänge; ausgehend Text, Quellen und Aktionen wie Freigabe-Buttons.

### Telefon über sipgate Flow

- sipgate Flow verbindet einen Anruf mit dem eigenen Backend: Ereignisse kommen per HTTP-Webhook oder WebSocket, die Antwort sind Aktionen wie Sprechen, Weiterleiten und Auflegen ([Doku](https://flow.sipgate.io/llms.txt)).
- Der Webhook ist über ein gemeinsames Geheimnis im Header `X-API-TOKEN` abgesichert.
- Die Übergabe an einen Menschen nutzt die Aktion `transfer` auf eine hinterlegte Nummer.
- Jeder Anruf beginnt mit der Ansage, dass ein KI-Assistent spricht, und der Frage nach der Einwilligung zur Verarbeitung und zum Speichern des Transkripts. Ohne Zustimmung folgt die Übergabe.
- Dauert eine Suche länger, sagt der Agent eine kurze Wartezeile, statt zu schweigen.
- Ausgehende Anrufe startet ein API-Aufruf. Den Zugang dafür schaltet sipgate nur auf Anfrage frei ([Doku](https://flow.sipgate.io/llms-full.txt)).

Stand 03.12.2026 (Entscheidungen 0038 und 0039):

- Preis: nur Minutenpakete, ab 249,95 € netto im Monat ([sipgate.de/flow](https://www.sipgate.de/flow)).
- Sprachdienste: Kugelaudio (Sprachausgabe) sowie SIPGATE_QWEN und SIPGATE_PARAKEET (Spracherkennung) laufen bei sipgate ohne Drittanbieter; Azure, Deepgram und ElevenLabs sind wählbar.
- sipgate baut die Verbindung immer selbst auf. Bis zum VPS (M9) erreicht sipgate den lokalen Stack über Tailscale Funnel, nur unter `/api/phone/`.

### Eigene Telefonie (Meilenstein 10)

Entscheidung 0065 vom 15.12.2026:

- Rufnummer über einen SIP-Trunk (für die Tests sipgate trunking), Telefonanlage Asterisk, Voice-Gateway `voicegw` mit Pipecat. `voicegw` spricht mit `api` dasselbe Text-Protokoll wie sipgate Flow; `PHONE_PROVIDER` wählt `sipgate-flow` oder `own`.
- Spracherkennung mit Amazon Transcribe in Frankfurt, Sprachausgabe mit ElevenLabs in deiner Stimme, Amazon Polly als Rückfall. Sprechpausen und Sprecherwechsel erkennt `voicegw` lokal.
- Die Übergabe an einen Menschen verbindet Asterisk selbst über den Trunk.
- Asterisk und `voicegw` speichern kein Audio.
- Erst ein Prototyp auf dem Server misst die Qualität gegen die Grenzen aus 0065 (Go/No-Go), danach folgt der Ausbau.

### Teams ab Phase 2

Teams braucht einen Microsoft-365-Tenant mit Adminrechten. Die kostenlose Entwickler-Sandbox gibt es nur noch für qualifizierte Mitglieder des Developer Program ([Microsoft](https://learn.microsoft.com/da-dk/office/developer-program/microsoft-365-developer-program)); sonst bleibt ein kleiner bezahlter Tenant.

## Pipelines zu Fremdprogrammen

Jedes Fremdprogramm hängt über n8n-Pipelines am Agenten, die es in das kanonische Datenmodell übersetzen. Ein neues Programm kostet damit eine Pipeline und keinen Umbau am Agenten.

### Aufbau

- Je Programm liegt ein Ordner im Repo: Workflow-Export als JSON, Feld-Zuordnung zum kanonischen Modell, Testdaten und ein kurzer Steckbrief.
- Je Programm gibt es drei Pipelines: lesen, schreiben und Ereignis (Trigger oder Abfrage alle paar Minuten).
- Der Agent ruft Pipelines per Webhook auf und bekommt Antworten im kanonischen Format.
- Zugangsdaten bleiben in n8n. Modellaufrufe und Geschäftsregeln gehören nicht in eine Pipeline.

### Mock-Systeme und Testdaten

- Je Kategorie gibt es ein kleines Mock-System im Repo: ERP, Buchhaltung, CRM und Ticketsystem als einfache REST-API auf derselben Postgres.
- Ein Seed-Skript erzeugt die Daten des Beispielunternehmens reproduzierbar: Kunden, Lieferanten, Artikel, Bestellungen, Belege und Tickets.
- Die Mock-Systeme hängen über dieselben Pipelines am Agenten wie später die echten Programme. Tests und Benchmark laufen dagegen.

### Programmkatalog

| Kategorie | Eingebauter n8n-Node | Ohne eingebauten Node | Phase |
| --- | --- | --- | --- |
| PM-Tools | Jira, Asana, ClickUp, monday.com, Trello, Linear | Teamwork, OpenProject | Jira in 1, übrige ab 2 |
| CRM | HubSpot, Pipedrive, Salesforce, Zoho CRM |  | 2 |
| Ticketsystem | Zendesk, Freshdesk, Zammad |  | 2 |
| ERP und WaWi | Odoo, ERPNext | weclapp | 2 bis 3 |
| Buchhaltung | Xero, QuickBooks Online, Invoice Ninja | sevDesk, Lexware Office, DATEV | 2 bis 3 |
| Shop | Shopify, WooCommerce, Magento 2 | Shopware | 2 bis 3 |
| E-Mail und Kalender | Microsoft Outlook, Gmail, Google Calendar |  | 2 |
| Dateien und DMS | OneDrive, SharePoint, Google Drive, Nextcloud | Paperless-ngx | 2 |
| Chat und Wissen | Slack, Microsoft Teams, Notion, Confluence |  | 1 bis 2 |
| Zahlung | Stripe, PayPal |  | 3 |

Die mittlere Spalte folgt der [n8n-Doku](https://docs.n8n.io/sitemap.md). Programme ohne eingebauten Node laufen über den HTTP-Request-Node gegen ihre API. Für sevDesk und Lexware Office gibt es [Community-Nodes](https://community.n8n.io/t/announcing-n8n-nodes-buchpilot-community-nodes-for-sevdesk-lexoffice-german-accounting/287519), für DATEV einen [Partner-Node](https://n8n.io/integrations/klardaten-datevconnect-accounting/); beide sind vor dem Einsatz auf Wartung und Sicherheit zu prüfen.

Welche Programme zuerst echt angebunden werden, entscheidest du vor Phase 2. In den Katalog kommt jedes Programm mit dokumentierter API.

## Visualisierung

Die Web-Oberfläche macht jeden Vorgang sichtbar: was der Agent gerade tut, was auf Freigabe wartet und was es gekostet hat.

| Ansicht | Zeigt | Phase |
| --- | --- | --- |
| Übersicht | Offene Vorgänge je Workflow und Status, wartende Freigaben, Fehler | 1 |
| Freigabe-Queue | Vorschlag mit Begründung und betroffenen Daten; freigeben, ändern oder ablehnen | 1 |
| Live-Verlauf je Vorgang | Zeitleiste aller Schritte: Eingang, Tool-Aufrufe, Modell, Dauer, Kosten, Entscheidung | 1 |
| Pipelines | Stand je n8n-Pipeline: letzter Lauf, Fehler, Sync-Stand | 1 |
| Wissen | Quellen, letzter Sync, Zahl der Dokumente, Löschungen | 1 |
| Benchmark | Qualität, Latenz und Kosten je Modell und Testsatz | 1 |
| Workflow-Graph | Jeder Agent-Workflow als Graph mit markiertem aktuellen Schritt, nur lesend | 2 |
| Workflow-Editor | Agent-Abläufe grafisch bauen und ändern | 3 |

Die Live-Daten kommen seit Meilenstein 8 per WebSocket aus dem Modul `audit` (Entscheidung 0040): Sobald ein Schritt eines Vorgangs geschrieben ist, lädt die offene Seite nach. Ohne Verbindung laden die Seiten ihre Daten alle 5 Sekunden neu; ohne Eingabe pausiert das (Entscheidung 0026).

Der visuelle Editor kommt in drei Stufen. In Phase 1 werden Pipelines im Editor von n8n gebaut. Phase 2 bringt die Graph-Ansicht der Agent-Workflows. Ein eigener Editor ist ein großes Zusatzprojekt und braucht vor Phase 3 eine eigene Entscheidung.

Annahme: Freigabe-Queue und Übersicht müssen auch am Handy gut bedienbar sein.

## Benchmark-Konzept

Jedes Modell durchläuft dieselben Testsätze. Verglichen werden Qualität, Zuverlässigkeit, Latenz und Kosten, getrennt nach Aufgabe.

| Testsatz | Zielgröße | Misst | Bewertung |
| --- | --- | --- | --- |
| Wissensfragen | 50 Fragen mit Musterantwort und erwarteter Quelle | Antwortqualität, Quellen-Treffer, ehrliches Nein, Deutsch | Quelle automatisch; Antwort durch ein Prüfmodell gegen die Musterantwort; Stichprobe von Hand |
| Tool-Aufgaben | 30 Aufgaben in den Mock-Systemen | Richtige Tools und Parameter, kein unerlaubter Schreibzugriff | Automatisch gegen den erwarteten Endzustand |
| Rechnungen | 30 Belege als XML, ZUGFeRD und PDF | Feldgenauigkeit, erkannte Fehlerfälle | Automatisch gegen Soll-Daten |
| Telefon | 15 Gesprächsskripte | Zeit bis zur Antwort, Verständlichkeit, korrekte Übergabe | Messung und Anhören |

Jeder Lauf speichert Modell, Prompt-Version, Datum und fünf Kennzahlen: Qualität in Prozent, Erfolgsquote der Tool-Aufgaben, Latenz als Median und 95. Perzentil, Kosten je Vorgang in Euro und Tokens.

- **Ablauf:** Ein Befehl startet einen Testsatz gegen mehrere Modelle, die Ergebnisse landen in `benchmark_results` und im Dashboard.
- **Modelle:** Drei Kandidaten aus den EU-Inferenzprofilen von Bedrock: ein starkes, ein schnelles und ein günstiges. Am 04.12.2026 von dir gewählt: Claude Sonnet 5.5, Claude Haiku 4.5 und Amazon Nova 2 Lite.
  - Das geplante Prüfmodell Claude Opus 5.5 und Sonnet 5.5 bekamen von AWS das Kontingent 0.
  - Prüfmodell ist deshalb Amazon Nova Pro, zugleich vierter Kandidat (deine Entscheidung P3, Entscheidung 0041).
- **Stimme:** sipgate Flow lässt Anbieter und Stimme der Sprachausgabe je Flow wählen, die Beispiele nennen Azure und ElevenLabs ([Doku](https://flow.sipgate.io/llms-full.txt)). Der Benchmark vergleicht zwei deutsche Stimmen im Hörtest.
- **Spracherkennung:** Wird an den 15 Skripten gemessen. Ob sie sich bei sipgate Flow tauschen lässt, ist offen.
- **Regel:** Kein Modellwechsel im Betrieb ohne Benchmark-Lauf.

Die Messwerte liegen in eigenen Postgres-Tabellen. Langfuse bleibt eine spätere Option; selbst gehostet verlangt es mit ClickHouse, Redis und Objektspeicher mehr Ressourcen, als das Budget in Phase 1 hergibt ([Mindestanforderungen](https://langfuse.com/self-hosting/configuration/scaling)).

## Workspace und Identität

Der Agent arbeitet in einer eigenen, abgeschotteten Umgebung und tritt nach außen unter eigenen Dienstkonten auf, nie unter dem Konto eines Menschen.

### Sandbox

- Die Sandbox läuft in einem getrennten Runner. `api` hat keinen Zugriff auf Docker, und Bubblewrap wird nicht als Sandbox verwendet. Nach Tests ist das Produkt gVisor als Docker-Runtime; der Runner hat kein Netz und keine Secrets und startet für jeden Auftrag neu. Lokal unter Docker Desktop läuft er ohne gVisor, nur mit Testdaten (Entscheidungen 0027 und 0036).
- Jeder Vorgang bekommt eine eigene, isolierte Umgebung mit eigenem Arbeitsverzeichnis, festen Limits für CPU und Speicher und ohne Zugang zum Internet.
- Einsatz: Belege zerlegen, Tabellen auswerten, Berichte erzeugen.
- Nach Abschluss wandern die Ergebnisse in den Vorgang, die Umgebung wird gelöscht.
- Ein Browser in der Sandbox ist für Phase 1 nicht nötig, weil alle Systeme per API angebunden sind.

### Dienstkonten

| Konto | Zweck | Phase |
| --- | --- | --- |
| Slack-App | Fragen, Freigaben, Benachrichtigungen | 1 |
| Postfach | Eingang für Belege, Versand von Entwürfen nach Freigabe | 1 |
| Rufnummer bei sipgate | Telefon-Kanal | 1 |
| Jira-Dienstkonto | Tickets lesen und schreiben | 1 |
| Microsoft-365-Konto | Teams, Kalender und Postfach im Tenant | 2 |

- Jedes Dienstkonto hat nur die Rechte, die seine Aufgabe braucht.
- Zugangsdaten liegen in den Credentials von n8n oder als Secrets auf dem Server, nie im Repo.
- Menschen melden sich mit eigenem Konto an der Web-UI an. Im Verlauf steht bei jeder Aktion, wer sie freigegeben hat.

## Sicherheit und DSGVO-Maßnahmen

Phase 1 verarbeitet nur Testdaten. Die Schutzmaßnahmen werden trotzdem von Anfang an eingebaut, damit der Schritt zum Echtbetrieb eine Prüfung ist und kein Umbau. Diese Liste ersetzt keine rechtliche Prüfung.

| Thema | Maßnahme im System |
| --- | --- |
| Zugriff | Anmeldung mit Passwort und zweitem Faktor, Rollen und Bereiche, OIDC für Kunden-Logins |
| Datensparsamkeit | Nur benötigte Felder im kanonischen Modell; Prompts enthalten nur Daten des jeweiligen Vorgangs |
| Protokoll | Jeder Schritt in `case_events`: wer, was, wann, mit welchem Modell; nur anfügbar |
| Freigabe | Schreibaktionen nur nach Entscheidung eines angemeldeten Menschen |
| Löschkonzept | Fristen je Datenart in `retention_rules`, täglicher Löschlauf (Modul `privacy`). Für Vorgänge gibt es noch keine Frist |
| Auskunft und Löschung | Export und Löschung je Person per Befehl (Modul `privacy`); Grenzen und offene Rechtsfragen stehen in Entscheidung 0024 |
| Telefon | KI-Hinweis und Einwilligung zu Beginn; gespeichert wird das Transkript, kein Audio |
| Modelle | Verarbeitung über das EU-Inferenzprofil von Bedrock ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/geographic-cross-region-inference.html)) oder direkt in Frankfurt (Entscheidung 0052), bei Vertex AI über den Endpunkt `eu` ([Google](https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/data-residency), Entscheidung 0062) |
| Prompt-Injection | Inhalte aus Dokumenten, Mails und Tickets gelten als Daten, nie als Anweisung |
| Geheimnisse | Secrets außerhalb des Repos, getrennte Dienstkonten mit minimalen Rechten |
| Abhängigkeiten | Versionen mit Hashes fixiert, automatische Prüfung auf bekannte Lücken |
| Backups | Tägliche verschlüsselte Sicherung der Postgres an einen zweiten Ort, Wiederherstellung getestet |

### Rechtliche Fixpunkte

- Wer mit dem Agenten spricht oder schreibt, erfährt spätestens bei der ersten Interaktion, dass es eine KI ist. Die Pflicht aus Art. 50 der KI-Verordnung gilt seit dem 2. August 2026 ([Jones Walker](https://www.joneswalker.com/en/insights/blogs/ai-law-blog/yes-august-2-still-matters-the-eu-approved-a-high-risk-ai-delay-but-most-trans.html)).
- Ein Telefonat ohne Einwilligung aufzuzeichnen kann nach § 201 StGB strafbar sein. Die Ansage folgt deshalb der Reihenfolge Begrüßung, KI-Hinweis, Verweis auf die Datenschutzseite, Einwilligungsfrage ([IT-Recht Kanzlei](https://www.it-recht-kanzlei.de/ki-telefonsupport-datenschutz.html)).
- Abläufe, die über Personal oder Bonität entscheiden, bleiben draußen. Sie zählen zum Hochrisiko-Bereich der KI-Verordnung, dessen Pflichten auf den 2. Dezember 2027 verschoben wurden.

### Vor dem ersten Echtbetrieb

- [ ] Vertrag zur Auftragsverarbeitung mit jedem Dienstleister: AWS, sipgate, Slack, Atlassian, Hosting
- [ ] Dienste klären, die sipgate Flow für Spracherkennung und Sprachausgabe einsetzt
- [ ] Eigene Telefonie (Entscheidung 0065): Vertrag zur Auftragsverarbeitung mit ElevenLabs und dem Trunk-Anbieter; Speicherort bei ElevenLabs (USA ohne Enterprise-Plan) mit dem Kunden abstimmen
- [ ] Verarbeitungsverzeichnis und Löschfristen mit dem Kunden festlegen
- [ ] Datenschutz-Folgenabschätzung prüfen, vor allem für Telefon und Mitarbeiterdaten
- [ ] Datenschutzhinweise für Anrufer und Nutzer bereitstellen
- [ ] Betriebsrat des Kunden einbinden, wenn Mitarbeiterdaten verarbeitet werden
- [ ] Einsatz eines US-Anbieters mit EU-Region mit dem Kunden abstimmen
- [ ] n8n-Lizenz für den konkreten Kundeneinsatz prüfen ([Lizenz](https://docs.n8n.io/n8n-community-license/sustainable-use-license))
- [ ] Prüfung durch Datenschutzbeauftragten oder Anwalt

## Betrieb

Der Prototyp läuft auf einem einzelnen VPS in der EU mit Docker Compose. Mit dem Telefonpreis von sipgate (ab 249,95 € netto im Monat, Stand 03.12.2026) hält das Budget von 200 € nicht; wie es weitergeht, ist offen.

| Posten | Annahme | Kosten pro Monat |
| --- | --- | --- |
| Server | 8 vCPU, 16 GB RAM, 160 GB NVMe; Referenz Hetzner CX43 | 19,62 € inkl. MwSt. und IPv4 ([Hetzner](https://www.hetzner.com/de/cloud/cost-optimized/)) |
| Modelle | Testbetrieb und Benchmark über Bedrock | 40 bis 100 €, Schätzung |
| Telefon | sipgate-Konto, Rufnummer, Flow | ab 249,95 € netto (Minutenpaket, [sipgate.de/flow](https://www.sipgate.de/flow)); über dem Budget, Entscheidung offen |
| Eigene Telefonie (M10, Entscheidung 0065) | SIP-Trunk, ElevenLabs ab Plan Creator, Transcribe und Polly je Minute | offen, der Prototyp ermittelt die Werte |
| Slack und Jira | Kleinste Pläne für Tests | Bei der Einrichtung prüfen |
| n8n, DBOS, Postgres | Selbst gehostet | Keine Lizenzkosten |

Ohne Telefon liegt die Summe bei geschätzt 60 bis 120 €. Am 25. November 2026 waren bei Hetzner alle Cost-Optimized-Tarife als nicht verfügbar markiert. Ausweichwege sind warten, eine teurere Hetzner-Linie oder ein anderer EU-Anbieter; die Wahl fällt bei der Bestellung.

### Dienste in Docker Compose

| Dienst | Aufgabe |
| --- | --- |
| `caddy` | TLS und Reverse Proxy; liefert die Web-UI aus |
| `api` | FastAPI, Agenten und DBOS-Workflows in einem Prozess |
| `postgres` | Daten, Volltext, pgvector und Workflow-Zustände |
| `n8n` | Pipelines zu Fremdprogrammen und Mock-Systemen |
| `mocks` | Mock-ERP, -Buchhaltung, -CRM, -Ticketsystem und -Postfach |
| `sandbox` | Liest Rechnungsdateien: ohne Netz und Secrets, unter gVisor auf dem Server und in der CI, ein Auftrag je Start (Entscheidung 0036) |
| `pbx` | Ab Meilenstein 10: Asterisk, nimmt Anrufe vom SIP-Trunk an und verbindet die Übergabe (Entscheidung 0065) |
| `voicegw` | Ab Meilenstein 10: Voice-Gateway, Audio zu Text und zurück, Text-Ereignisse an `api` (Entscheidung 0065) |

- **Umgebungen:** lokal mit denselben Compose-Dateien, produktiv auf dem VPS.
- **Erreichbarkeit:** Slack und sipgate brauchen öffentliche HTTPS-Endpunkte; alles andere bleibt hinter der Anmeldung. Die eigene Telefonie (Meilenstein 10) öffnet auf dem Server SIP und einen RTP-Bereich, nur für den Trunk-Anbieter.
- **CI:** Bei jedem Push laufen Lint, Typprüfung, Tests und der Build der Images.
- **Deploy:** Images ziehen, Migrationen ausführen, Dienste neu starten; ein Befehl, dokumentiert in `ops/`.
- **Backups:** Täglicher verschlüsselter Dump an einen zweiten Ort, monatlicher Test der Wiederherstellung.
- **Überwachung:** Health-Endpunkte, strukturierte Logs und ein externer Erreichbarkeits-Check.

## Repo-Struktur

Ein Monorepo mit klaren Modulgrenzen: Backend, Web, Pipelines, Mock-Systeme und Testdaten liegen zusammen und werden gemeinsam versioniert.

```text
business-agent/
  CLAUDE.md              Regeln für Claude Code
  README.md
  docker-compose.yml
  pyproject.toml         uv, ruff, pytest
  backend/
    app/
      api/               FastAPI-Router
      channels/          web, slack, phone
      agent/             Agenten, Tools, Prompts, ModelClient
      workflows/         ticket_triage, invoice_intake, engine
      approvals/
      knowledge/         sources, ingest, search
      connectors/        canonical, n8n_client
      benchmark/
      audit/
      auth/
      privacy/           Fristen, Export und Löschung
    migrations/          Alembic
    tests/
  web/                   React, TypeScript, Vite
  pipelines/             n8n-Exporte je Programm
    jira/
    mock-erp/
  mocks/                 Mock-ERP, -Buchhaltung, -CRM, -Tickets, -Postfach
  sandbox/               Runner für Dateien unbekannter Herkunft
  data/
    seed/                Beispielunternehmen
    knowledge/           Beispieldokumente
    benchmark/           Testsätze
  docs/                  Plan, Entscheidungen, Betrieb
  ops/                   Caddy, Backups, Deploy
```

- **Modulgrenzen:** Jedes Backend-Modul hat ein `interface.py` und eine Implementierung. Importe über Modulgrenzen gehen nur über das Interface; ein Lint-Schritt prüft das.
- **Werkzeuge:** uv mit Lockfile, ruff für Lint und Format, strikte Typprüfung, pytest. Die genauen Versionen legt der Claude-Code-Prompt nach aktueller Doku fest.
- **Tests:** Unit-Tests je Modul, Integrationstests gegen Postgres und die Mock-Systeme, je ein End-to-End-Test für beide Workflows. Der Benchmark läuft getrennt.
- **Entscheidungen:** Jede Architekturentscheidung als kurze Notiz in `docs/`.
- **Commits:** Kleine, thematisch reine Commits ohne KI-Attribution; ein Pull Request je Meilenstein.
- **Sprache:** Annahme: Code und Bezeichner englisch, Doku deutsch.

## Phasen und Meilensteine

Drei Phasen mit zwei Abnahmen: Phase 1 beweist die beiden Workflows mit Testdaten, erst danach wird verbreitert. Termine fehlen bewusst, weil kein Zieldatum gesetzt ist.

```mermaid
flowchart LR
  P1["Phase 1<br/>Ticket-Triage und Eingangsrechnungen mit Testdaten<br/>Web-UI, Slack, Telefon eingehend, Jira"]
  G1{{"Abnahme 1"}}
  P2["Phase 2<br/>Teams, ausgehende Anrufe, Voice im Browser<br/>weitere Programme, Workflow-Graph"]
  G2{{"Abnahme 2"}}
  P3["Phase 3<br/>Voice in Teams und eigener App<br/>eigener Workflow-Editor nach eigener Entscheidung"]
  P1 --> G1 --> P2 --> G2 --> P3
```

**Abbildung:** Roadmap · 3 Phasen, 2 Abnahmen

Phase 2 beginnt erst nach Abnahme 1. Der erste Echtbetrieb ist an Verträge und Löschkonzept gebunden.

### Meilensteine in Phase 1

1. **Fundament:** Repo, Compose, Postgres mit Migrationen, Anmeldung mit Rollen, leere Web-UI, CI. Abnahme: Ein Befehl startet alles, die Anmeldung funktioniert.
2. **Mock-Systeme und Pipelines:** Vier Mock-Systeme mit Seed-Daten, n8n mit Lese- und Schreib-Pipelines, Jira angebunden. Abnahme: Der Connector liefert einen Kontakt und legt ein Ticket an.
3. **Agent-Core und Freigaben:** Agent mit Tools, Workflow-Gerüst in DBOS, Freigabe-Queue, Verlauf, Löschlauf sowie Export und Löschung je Person. Zusätzlich verlangt: ein echter Bedrock-Test. Abnahme: Eine Schreibaktion wartet auf Freigabe und läuft nach dem Ja durch, auch über einen Neustart hinweg.
4. **Wissen:** Ingestion der Beispieldaten, Sync, Suche mit Rechtefilter, Antworten mit Quellen. Abnahme: Geänderte und gelöschte Dokumente stimmen nach einem Sync-Lauf; eine Rolle ohne Recht findet nichts.
5. **Ticket-Triage:** Workflow über Web-Chat und Slack bis zur Aktion in Jira. Abnahme: End-to-End-Test grün.
6. **Eingangsrechnungen:** Workflow vom Postfach oder Upload bis zur Buchung im Mock. Abnahme: End-to-End-Test mit XML, ZUGFeRD und PDF grün.
7. **Telefon:** sipgate Flow eingehend mit Ansage, Einwilligung, Auskunft und Übergabe. Abnahme: Ein Testanruf beantwortet eine Wissensfrage und übergibt auf Wunsch. Am 03.12.2026 auf deinen Wunsch geteilt, weil der sipgate-Zugang noch nicht steht: M7 wird mit nachgebildeten sipgate-Ereignissen über Caddy abgenommen (E2E); der echte Testanruf folgt, sobald der Zugang steht.
8. **Dashboard und Benchmark:** Alle Ansichten der Phase 1, Live-Daten per WebSocket, Benchmark-Läufe für drei Modelle. Abnahme: Der Modellvergleich steht im Dashboard.
9. **Betrieb:** Deploy auf dem VPS, Backups, Überwachung, Doku. Abnahme: Die Wiederherstellung aus dem Backup ist getestet.
10. **Eigene Telefonie:** SIP-Trunk, Asterisk und Voice-Gateway statt sipgate Flow, sipgate Flow bleibt umschaltbar (Entscheidung 0065, am 15.12.2026 ergänzt). Abnahme: Ein Messprotokoll über echte Anrufe hält die Qualitätsgrenzen aus 0065 ein; ein echter Anruf durchläuft Ansage, Einwilligung, Wissensfrage und Übergabe; ein End-to-End-Test mit SIP-Testclient läuft in der CI.

Jeder Meilenstein endet mit einem Pull Request und deiner Freigabe.

## Risiken und offene Punkte

Die zwei größten Unbekannten sind der Preis von sipgate Flow und die Verfügbarkeit des günstigen Servers; beide klären sich vor dem ersten Euro.

| Punkt | Auswirkung | Nächster Schritt |
| --- | --- | --- |
| Eingesetzte Sprachdienste und Vertrag von sipgate Flow | Datenschutz-Bewertung des Telefon-Kanals | Der Preis ist geklärt (ab 249,95 € netto im Monat, Abschnitt Telefon). Dienste und Auftragsverarbeitung klären, vor dem ersten echten Anruf |
| Server-Verfügbarkeit | Start verzögert oder teurer | Geklärt am 04.12.2026: CX43 nicht bestellbar, gewählt ist ein Hetzner CAX21 (arm64, Entscheidung 0042) |
| Kosten der Modelle | Budget | Benchmark misst Kosten je Vorgang; Tagesgrenze im System |
| Betrieb der Sandbox | Zugriff auf Docker gibt Rechte auf Root-Ebene, Bubblewrap ist keine Sandbox für nicht vertrauenswürdigen Code (Entscheidung 0027) | gVisor gewählt (Entscheidung 0036); lokal ohne gVisor, Einrichtung des VPS-Hosts in Meilenstein 9 |
| DBOS statt Temporal | Weniger Werkzeuge und Erfahrungswerte (Einschätzung) | Das Interface `WorkflowEngine` hält den Wechsel offen |
| n8n-Lizenz | Kundeneinsatz kann eingeschränkt sein | Je Einsatz prüfen |
| Community-Nodes für sevDesk und Lexware Office | Wartung und Sicherheit unklar | Vor Phase 2 prüfen, sonst HTTP-Request-Node |
| Embedding-Modell | Suchqualität auf Deutsch | Titan V2 im Einsatz (0029). Im Benchmark schwächer als das lokale Modell und Cohere Embed v4 (0041); die Wahl ist offen |
| Voice in Teams | Vermutlich der schwerste Kanal (ungeprüft) | Machbarkeit vor Phase 3 prüfen |
| Qualität der eigenen Telefonie | Antwortzeit und Erkennung auf 8 kHz können die Grenzen aus 0065 verfehlen | Prototyp mit Go/No-Go vor dem Ausbau (M10) |
| SIP offen im Internet | Scanner und Gebührenbetrug | Firewall nur für den Trunk-Anbieter, ausgehend nur zur Übergabenummer, Grenze für gleichzeitige Anrufe (0065) |
| Verbrauch mit ultracode | Mehr Tokens beim Bauen | Prompt in Meilensteine mit Freigabe-Stopps schneiden |

### Offene Entscheidungen bei dir

- [ ] Zieldatum für Phase 1
- [x] Domain für die Web-UI (am 04.12.2026 festgelegt, steht nur in der `.env` des Servers); das Postfach des Agenten ist noch offen
- [x] Hosting: Hetzner CAX21 in Falkenstein (04.12.2026, Entscheidung 0042)
- [x] Programme aus dem Katalog: am 08.12.2026 gewählt und vorgezogen, nur mit Testkonten (Entscheidung 0055). CRM HubSpot, ERP ERPNext, Buchhaltung Lexware Office, Postfach Gmail mit Google Workspace

## Nächster Schritt

Die Umsetzung startet nach `docs/START.md`. Die Arbeitsregeln für Claude Code stehen in `CLAUDE.md`. Meilenstein 1 beginnt mit Stufe A, dem Vorschlag.
