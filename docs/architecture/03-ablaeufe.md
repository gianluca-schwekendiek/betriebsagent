# Abläufe

Stand: 07.12.2026 · Quellen: `backend/app/workflows/runtime.py`, `cases.py`, `invoices.py`, `execution.py`, `backend/app/approvals/service.py`, `backend/app/agent/client.py`, `backend/app/channels/service.py`, `phone.py`, `backend/app/knowledge/service.py`, `pipelines/README.md`, Entscheidungen 0021, 0022, 0029 bis 0031, 0037, 0038, 0047, 0048.

Alle Abläufe folgen demselben Muster: Eine Eingabe wird ein **Vorgang** (`workflows.cases`). Ein Workflow in DBOS bearbeitet ihn. Lesen und vorschlagen darf der Agent allein; schreiben in ein Fremdsystem geht nur über eine **Freigabe** (`approvals`) und dann genau einmal. Jeder Schritt landet als Ereignis in `audit.case_events`.

Die Workflows haben feste IDs: `propose:<Vorgang>` für Anfragen, `intake:<Vorgang>` für Rechnungen und `execute:<Freigabe>` für die Ausführung. Ein Dispatcher in `api` startet sie; er schaut alle 5 Sekunden und nach jeder Aktion in die Datenbank.

## 1. Chat oder Slack: Anfrage bis Antwort oder Vorschlag

```mermaid
sequenceDiagram
  autonumber
  actor P as Person
  participant CH as api channels
  participant WF as api workflows
  participant AG as api agent
  participant BR as AWS Bedrock
  participant KN as api knowledge
  participant N8 as n8n und Ticketsystem
  participant AP as api approvals
  participant AU as api audit

  P->>CH: Nachricht im Web-Chat oder als Slack-Direktnachricht
  CH->>WF: Vorgang anlegen, Aufgabe triage, Status new
  CH->>WF: Dispatcher wecken
  WF->>WF: Workflow propose in DBOS starten
  WF->>AG: ModelClient.run mit Rechten und Verlauf der Person
  AG->>AU: Kosten des Tages über eine Funktion von api lesen, Tagesgrenze prüfen
  AG->>BR: Modellanfrage mit Tools
  BR-->>AG: Tool-Aufruf search_knowledge
  AG->>KN: Suche mit Rechtefilter in der SQL-Abfrage
  KN-->>AG: Treffer mit Herkunft und Kennzeichen Q1, Q2
  AG->>BR: Treffer als Daten
  BR-->>AG: Tool-Aufruf get_ticket
  AG->>N8: Lese-Pipeline über connectors
  N8-->>AG: Ticket im kanonischen Format
  AG->>BR: Ticket als Daten
  alt Auskunft mit Quellen
    BR-->>AG: Antworttext
    AG-->>WF: Antwort
    WF->>AU: Status completed, Ereignis case.completed
  else Änderung nötig
    BR-->>AG: Schreib-Tool, zum Beispiel create_ticket
    Note over AG: Tool mit requires_approval, der Lauf endet, nichts wird geschrieben
    AG-->>WF: Vorschlag
    WF->>AP: Freigabe anlegen, Status pending
    WF->>AU: Status waiting, Ereignis case.waiting
  else nichts Belastbares oder auf Wunsch
    BR-->>AG: hand_over
    AG-->>WF: Übergabe
    WF->>AU: Status needs_human, Ereignis case.handed_over
  end
  CH->>WF: Folgeschleife prüft jede Sekunde den Stand
  CH-->>P: Antwort, Vorschlag oder Übergabe als Nachricht
```

**Abbildung 1:** Anfrage bis Vorschlag · ein Vorgang je Nachricht, drei mögliche Ausgänge.

- Jede Nachricht startet einen eigenen Vorgang mit einer Kopie der letzten Nachrichten als Verlauf (Entscheidung 0031). In Slack bringt eine Zustellschleife die Antwort in den Thread.
- Der Agent sucht mit den Rechten der Person; Rollen und Bereiche liest der Workflow bei jedem Lauf neu. Jeder Modell- und Tool-Aufruf landet mit Dauer, Tokens und Kosten in `case_events`.
- Tools von `triage`: lesend `search_knowledge`, `get_ticket`, `get_contact`, `search_contacts` und `hand_over`; als Vorschlag `create_ticket`, `comment_ticket`, `set_ticket_status`, `assign_ticket`.
- Ein Schreib-Tool beendet den Lauf, bevor sein Rumpf läuft (Deferred Tools in Pydantic AI). Grenzen je Lauf: 6 Modellanfragen, 10 Tool-Aufrufe, 1 Vorschlag (Entscheidung 0023).

## 2. Freigabe bis Ausführung

```mermaid
sequenceDiagram
  autonumber
  actor E as Entscheider
  participant UI as Web-UI oder Slack-Button
  participant AP as api approvals
  participant WF as api workflows
  participant N8 as n8n
  participant FS as Fremdsystem
  participant CH as api channels
  actor P as Person

  E->>UI: Freigeben, Ändern oder Ablehnen
  UI->>AP: decide mit Fingerabdruck des angezeigten Vorschlags
  AP->>AP: Rechte neu lesen, Frist und Fingerabdruck prüfen
  AP-->>UI: approved, 60 Minuten ausführbar
  WF->>AP: Dispatcher findet die entschiedene Freigabe
  WF->>WF: Workflow execute in DBOS starten
  loop bis die Pipeline bereit ist
    WF->>N8: leere Anfrage an die Schreib-Pipeline
    N8-->>WF: 400 invalid_request heißt bereit
  end
  WF->>AP: execute_once
  AP->>AP: Ausführung reservieren, Ereignis execution.started
  AP->>WF: perform im ActionExecutor
  WF->>N8: Schreib-Pipeline über SystemWriter, genau ein Aufruf
  N8->>FS: schreiben
  FS-->>N8: Ergebnis
  N8-->>WF: kanonisches Ergebnis oder Fehlercode
  WF-->>AP: executed, not_executed oder unknown
  AP->>AP: Ergebnis und Ereignis speichern
  WF->>AP: Dispatcher gleicht Vorgang und Freigabe ab
  Note over WF,AP: Vorgang completed, needs_human oder unclear
  CH-->>P: Ergebnis als Nachricht im selben Kanal
```

**Abbildung 2:** Freigabe bis Ausführung · ohne weiteren Modellaufruf, höchstens ein Schreibaufruf.

- Während eine Freigabe wartet, auch tagelang, läuft kein Workflow. Die Datenbank ist die einzige Warteschlange (Entscheidung 0021).
- Die Zeile in `executions` entsteht vor dem Aufruf. Gibt es sie schon, wird nie erneut gesendet; auch nicht nach einem Absturz.
- Nur wenn sicher nichts geschrieben wurde, heißt das Ergebnis `not_executed`: keine Verbindung zu n8n, 401, 403, 400 mit `invalid_request`, 404 mit `not_found` oder ohne Fehlercode (Entscheidung 0025). Alles andere ist `unknown`, und ein Mensch klärt es im Zielsystem.
- Eine Ablehnung führt ohne Aufruf zu `needs_human`. Bei Rechnungen entsteht daraus ein Folgevorgang (Abschnitt 3).

## 3. Eingangsrechnung bis Buchung

```mermaid
sequenceDiagram
  autonumber
  actor B as Buchhaltung
  participant API as api Upload und Postfach
  participant WF as api workflows intake
  participant SB as sandbox-Runner
  participant AG as api agent mit Bedrock
  participant N8 as n8n und Mock-Systeme
  participant AP as api approvals

  alt Upload
    B->>API: POST /api/invoices, PDF oder XML bis 5 MB
  else Postfach
    API->>N8: alle 15 s mock-mail lesen
    N8-->>API: neue Nachrichten mit Anhängen
  end
  API->>WF: je Datei ein Vorgang, Aufgabe invoice, Bereich finance
  WF->>WF: Dispatcher startet Workflow intake
  WF->>SB: Schritt read, Auftrag über das Volume sandbox_jobs
  SB-->>WF: Felder aus XRechnung oder ZUGFeRD, sonst Text des PDF
  opt nur bei PDF ohne XML
    WF->>AG: Schritt extract, Aufgabe invoice, festes Schema, keine Tools
    AG-->>WF: Felder, markiert als von der KI gelesen
  end
  WF->>N8: Schritt check, Lieferant, Bestellung, schon gebucht?
  N8-->>WF: Kontakt aus mock-crm, Bestellung aus mock-erp, Belege aus mock-accounting
  WF->>WF: Pflichtangaben, Summen, Steuer und Toleranz im Code prüfen
  alt alles stimmt
    WF->>AP: Schritt propose, Freigabe book_invoice
  else Befund
    WF->>AP: Schritt propose, Freigabe draft_query mit den Befunden
  end
  B->>AP: freigeben, nur das Sachkonto ist änderbar, oder ablehnen
  alt freigegeben
    AP->>WF: Ausführung wie in Abbildung 2
    WF->>N8: mock-accounting bucht und legt den Beleg ab
  else Buchung abgelehnt
    WF->>WF: Dispatcher legt Folgevorgang mit draft_query an
    Note over WF,N8: Nach dessen Freigabe legt mock-mail nur einen Entwurf an, nichts wird versendet
  end
```

**Abbildung 3:** Eingangsrechnung · vier Schritte read, extract, check, propose, jeder speichert sein Ergebnis.

- Dateien unbekannter Herkunft liest nur der getrennte Runner: ohne Netz, ohne Geheimnisse, ein Auftrag je Start, auf Server und in der CI unter gVisor (Entscheidung 0036). Lokal läuft er mit `runc`, nur für Testdaten.
- Das Modell kommt nur bei einem PDF ohne XML zum Einsatz. Prüfungen und Vorschlag macht der Code, weder das Modell noch n8n (Entscheidung 0037).
- Gutschriften, negative Beträge, fremde Währungen und unlesbare Dateien gehen an einen Menschen. Entscheiden dürfen `accounting` und `management` im Bereich `finance`.
- Vor dem Senden prüft der Workflow den SHA-256 der Datei. Weicht er ab, wird nichts gesendet. Vorgänge aus dem Postfach gehören der festen ID „Postfach des Agenten“, keinem Konto.

## 4. Anruf über sipgate Flow

```mermaid
sequenceDiagram
  autonumber
  actor A as Anrufer
  participant SG as sipgate Flow
  participant PH as api channels phone
  participant WF as api workflows und agent
  participant BR as AWS Bedrock
  participant KN as api knowledge
  participant AP as api approvals

  A->>SG: Anruf
  SG->>PH: session_start mit X-API-TOKEN
  PH->>PH: Zeile in phone_calls, Zustand consent, noch kein Inhalt
  PH-->>SG: Ansage mit Begrüßung, KI-Hinweis, Datenschutz-Satz, Einwilligungsfrage
  SG-->>A: spricht die Ansage
  A->>SG: Antwort auf die Einwilligungsfrage
  SG->>PH: user_speak oder dtmf_received
  alt Ja oder Taste 1
    PH->>PH: Zustand talking, Pseudonym als Eigentümer, HMAC der Nummer
  else Nein, oder unklar nach einer Nachfrage
    PH-->>SG: Übergabe mit transfer, ohne Nummer Abschied, der Anruf endet hier
  end
  A->>SG: Frage, nur nach dem Ja
  SG->>PH: user_speak mit Text
  PH->>WF: Satz als Nachricht und Vorgang, Aufgabe phone, Zustand waiting
  WF->>BR: Aufgabe phone mit search_knowledge, hand_over, create_ticket
  BR-->>WF: Tool-Aufruf search_knowledge
  WF->>KN: Suche als externer Leser, nur öffentliche Inhalte
  KN-->>WF: Treffer
  WF->>BR: Treffer als Daten
  alt Auskunft
    BR-->>WF: Antwort
    PH-->>SG: Sprechtext ohne Kennzeichen und Markdown, höchstens 600 Zeichen
  else Anliegen für ein Ticket
    BR-->>WF: create_ticket ohne Kontakt
    WF->>AP: Freigabe im Bereich Support
    PH-->>SG: Ich habe Ihr Anliegen aufgenommen. Ein Mitarbeiter prüft es.
  else Übergabe gewünscht oder nichts gefunden
    BR-->>WF: hand_over
    PH-->>SG: Satz, danach transfer an die hinterlegte Nummer
  end
  A->>SG: legt auf
  SG->>PH: session_end, Zustand ended
```

**Abbildung 4:** Anruf · fester Ablauf im Code, das Modell erst nach der Einwilligung.

- `api` sieht nur Text-Ereignisse und antwortet mit Aktionen wie `speak`, `transfer` und `hangup` (Entscheidung 0038). Die Einwilligung erkennt der Code ohne Modell; die Rufnummer speichert er nur als HMAC, erst nach dem Ja.
- Liegt die Antwort nach 3 Sekunden nicht vor, hört der Anrufer eine Wartezeile. Nach 3 Wartezeilen übernimmt ein Mensch; je Anruf gibt es höchstens 10 Fragen (Entwurfswerte).
- Den Ticket-Vorschlag entscheidet später der Support wie in Abbildung 2. Der Anrufer hört das Ergebnis nicht mehr; es steht nur im Transkript.
- Annahme: sipgate verhält sich wie dokumentiert. Bis zum echten Testanruf sind unter anderem der Header `X-API-TOKEN`, die Felder von `transfer` und wiederholte Ereignisse ungeprüft (Entscheidung 0038).

### 4.1 Zustände eines Anrufs

```mermaid
stateDiagram-v2
  [*] --> consent : session_start, Ansage
  consent --> talking : Ja oder Taste 1
  consent --> transfer : Nein, oder unklar nach einer Nachfrage
  talking --> waiting : Satz des Anrufers wird Vorgang
  waiting --> talking : Antwort gesprochen
  waiting --> transfer : Übergabe des Agenten oder zu viele Wartezeilen
  talking --> transfer : Fragenlimit erreicht
  talking --> closing : Stille nach einer Nachfrage
  transfer --> transferring : Satz gesprochen, Aktion transfer
  transferring --> closing : Weiterleitung gescheitert
  transferring --> ended : session_end nach Weiterleitung
  closing --> ended : hangup, dann session_end
  ended --> [*]
  note right of transfer
    Ohne hinterlegte Nummer führt
    jede Übergabe nach closing.
  end note
```

**Abbildung 5:** Zustände in `channels.phone_calls.state` · aus `app/channels/phone.py`.

- Jedes Ereignis sperrt die Zeile seines Anrufs. Der Zustand liegt in der Datenbank, deshalb übersteht ein Anruf einen Neustart von `api`.
- Legt der Anrufer auf, geht jeder Zustand mit `session_end` nach `ended`; der Grund steht in `outcome`.

## 5. Wissensabgleich und Suche

### 5.1 Abgleich der Quellen

```mermaid
sequenceDiagram
  autonumber
  participant RT as api KnowledgeRuntime
  participant SRC as Quelle
  participant KS as api KnowledgeService
  participant DB as Postgres Schema knowledge
  participant EM as Embedder aus agent
  participant BR as Bedrock Titan V2 Frankfurt

  loop je Quelle alle 5 Minuten
    RT->>KS: sync für Dateien, Tickets oder Artikel
    KS->>DB: Advisory-Sperre je Quelle
    KS->>SRC: Änderungen und Löschungen seit Cursor
    SRC-->>KS: geänderte und gelöschte IDs
    loop je geändertes Dokument
      KS->>SRC: Dokument mit Text und Rechten abrufen
      KS->>DB: Dokument und Abschnitte in einer Transaktion ersetzen
    end
    KS->>DB: Gelöschtes und Entzogenes entfernen, Bericht in sync_state
    RT->>KS: embed_missing unter einer gemeinsamen Sperre
    KS->>EM: fehlende Abschnitte in Stapeln zu 16
    EM->>BR: Embeddings anfordern
    BR-->>EM: Vektoren mit 1.024 Dimensionen
    KS->>DB: chunk_embeddings je Modell speichern
  end
```

**Abbildung 6:** Abgleich · drei Quellen hinter derselben Schnittstelle `KnowledgeSource`.

- **Dateien:** Markdown, PDF und DOCX aus `data/knowledge`, nur lesbar eingebunden. Eingelesen wird nur, was in `zugriff.json` mit Rechten steht; sonst bleibt eine Datei gesperrt.
- **Tickets:** die Ticket-Historie über `connectors` und die Lese-Pipeline von `mock-tickets`, auch wenn Aktionen nach Jira schreiben (Entscheidung 0030).
- **Artikel:** in der Web-UI bearbeitet (`knowledge.articles`). Nach dem Speichern ist ein Artikel sofort im Volltext auffindbar; die Vektoren ergänzt der nächste Lauf (Entscheidung 0047).
- `knowledge` ruft kein Modell auf. Den Embedder erzeugt `agent`, `api` reicht ihn weiter. Mit dem Testmodell (`scripted`) rechnet ein Test-Embedder ohne Bedrock.

### 5.2 Suche mit Rechtefilter

```mermaid
flowchart LR
  Q["Frage"] --> R["Rechte des Lesers<br/>Rollen, Bereiche, extern ja oder nein"]
  Q --> V["Embedding der Frage"]
  R --> S1["Vektorsuche<br/>mit Rechtefilter"]
  V --> S1
  R --> S2["Volltextsuche deutsch<br/>mit Rechtefilter"]
  S1 --> F["Reciprocal Rank Fusion"]
  S2 --> F
  F --> S3["Rechtefilter noch einmal,<br/>höchstens 5 Treffer"]
  S3 --> AG["agent<br/>unsichtbare Zeichen entfernen,<br/>Herkunft nennen, Verdacht markieren"]
  AG --> M["Modell zitiert nur Kennzeichen<br/>aus demselben Lauf"]
```

**Abbildung 7:** Suche · der Filter steht dreimal in derselben SQL-Abfrage, nicht in einem Schritt danach.

- Der Filter lautet `d.public OR (NOT :external AND d.roles && :roles AND d.areas && :areas)`. Anrufer sind `external` und sehen nur Öffentliches.
- Es gibt keinen Vektorindex: pgvector sucht exakt, und der Filter verliert keine Treffer. Vektortreffer zählen bis zur Kosinus-Distanz 0,6.
- Inhalte aus Dokumenten und Tickets sind Daten, nie Anweisungen. Treffer mit klaren Anzeichen einer Anweisung bekommen eine Warnung und erscheinen als `instruction_like` im Verlauf (Entscheidung 0048).

## 6. Zustände von Vorgang und Freigabe

### 6.1 Vorgang

```mermaid
stateDiagram-v2
  [*] --> new : Nachricht, Testanfrage, Satz am Telefon, Rechnung
  new --> completed : Antwort mit Quellen
  new --> waiting : Vorschlag gespeichert
  new --> needs_human : Übergabe, Tagesgrenze, ungültiger Vorschlag, Fehler
  waiting --> completed : ausgeführt
  waiting --> unclear : Ergebnis unklar
  waiting --> needs_human : abgelehnt, abgelaufen, zurückgezogen, nicht ausgeführt
  unclear --> completed : Mensch bestätigt ausgeführt
  unclear --> needs_human : Mensch bestätigt nicht ausgeführt
  completed --> deleting : Löschfrist oder Löschung der Person
  needs_human --> deleting : Löschfrist oder Löschung der Person
  deleting --> [*] : Workflow-Daten gelöscht, Zeile entfernt
  note right of deleting
    Die Löschung einer Person erfasst auch
    new und waiting. Eine laufende oder
    unklare Ausführung blockiert sie.
  end note
```

**Abbildung 8:** Status in `workflows.cases.status` · aus `app/workflows/cases.py`.

- `completed` und `needs_human` sind abgeschlossen und bekommen `closed_at`. Nur sie löscht die Löschfrist.
- `deleting` heißt: Die Inhalte sind schon gelöscht, nur die Workflow-Daten in DBOS folgen noch. Nach einem Absturz beendet der Dispatcher die Löschung.
- Jeder Statuswechsel schreibt in derselben Transaktion ein Ereignis (`case.created`, `case.waiting`, `case.completed`, `case.handed_over`, `case.unclear`, `case.deleted`).

### 6.2 Freigabe und Ausführung

```mermaid
stateDiagram-v2
  [*] --> pending : Vorschlag gespeichert
  pending --> rejected : abgelehnt
  pending --> expired : 7 Tage ohne Entscheidung
  pending --> cancelled : zurückgezogen bei Löschung oder Wiederherstellung
  pending --> approved : freigegeben, auch mit geänderten Werten
  rejected --> [*]
  expired --> [*]
  cancelled --> [*]
  state approved {
    state "wartet auf Ausführung" as ready
    state "reserviert" as claimed
    state "gesperrt, nicht ausgeführt" as blocked
    state "ausgeführt" as executed
    state "sicher nicht ausgeführt" as not_executed
    state "unklar" as outcome_unknown
    state "geklärt als ausgeführt" as resolved_yes
    state "geklärt als nicht ausgeführt" as resolved_no
    [*] --> ready
    ready --> claimed : Ausführung angelegt, execution.started
    ready --> blocked : 60 Minuten vorbei, Aktion ungültig oder zurückgezogen
    ready --> outcome_unknown : nach Wiederherstellung, Code restored
    claimed --> executed : Pipeline meldet Erfolg
    claimed --> not_executed : sicher nichts geschrieben
    claimed --> outcome_unknown : Fehler, Zeitlimit, nach 2 Minuten kein Ergebnis
    outcome_unknown --> resolved_yes : Mensch findet die Aktion im Zielsystem
    outcome_unknown --> resolved_no : Mensch findet nichts
  }
```

**Abbildung 9:** `approvals.approvals.status` außen, die Zeile in `approvals.executions` innen · aus `app/approvals/service.py`.

- Die Entscheidung gilt nur für den angezeigten Vorschlag: Ein Fingerabdruck über Aktion, Version, Zielsystem, Bereich und Werte muss passen. Eine veraltete Seite ergibt 409.
- „Gesperrt“ ist eine Ausführung mit `not_executed`, die nie etwas sendet. Gründe sind etwa `execution_expired`, `invalid_action`, `fingerprint_mismatch` oder `withdrawn`.
- Ein spätes Ergebnis nach einer Klärung wird zusätzlich gespeichert (`late_outcome`), ersetzt die Klärung aber nie.
- Fristen: Anfragen gelten 7 Tage, Freigaben sind 60 Minuten ausführbar, der Aufruf hat 40 Sekunden, das Ergebnis 2 Minuten (Standardwerte in `app/core/settings.py`, laut Entscheidung 0021 Entwurfswerte).
