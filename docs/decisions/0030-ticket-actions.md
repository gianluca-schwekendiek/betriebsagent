# 0030 Ticket-Aktionen und Zielsystem

Datum: 02.12.2026 · Status: angenommen (Stufe A von M5) · Meilenstein 5 · ergänzt 0021, ersetzt in 0026 „Einzige Aktion ist `create_ticket` in `mock-tickets`“

**Kontext:** Die Ticket-Triage soll laut Plan Tickets anlegen, kommentieren, ihren Status ändern und sie zuweisen, in Jira wie im Mock. Bisher gab es nur `create_ticket` in `mock-tickets`; Jira war im Code gesperrt.

**Entscheidung:**
- **Aktionen:** `create_ticket`, `comment_ticket`, `set_ticket_status` und `assign_ticket`, jede in Version 1. Jede Aktion enthält genau eine Änderung, weil `jira/write` je Aufruf nur Status oder Zuweisung ändert. Status sind `open`, `in_progress` und `closed`; `waiting` kann die Jira-Pipeline nicht setzen.
- **Zielsystem:** `TICKET_SYSTEM` legt das eine System fest, in das Aktionen schreiben und aus dem der Agent Tickets liest: `mock-tickets` (Standard, CI) oder `jira`. Die Regel jeder Aktion erlaubt beide; geprüft wird zusätzlich, dass das System dem eingestellten entspricht, beim Vorschlag, bei der Entscheidung und vor der Ausführung.
- **Ticketnummern** je System wie in den Pipelines: im Mock `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`, in Jira nur `SCRUM-<Zahl>`.
- **Zuweisen** nur an Personen aus `TICKET_ASSIGNEES` (`Name=ID`, durch Kommas getrennt). Das Modell nennt nur den Namen; die ID setzt der Workflow aus der Liste. Name und ID stehen in der Aktion und damit im Fingerabdruck. Eine falsche Liste verhindert den Start von `api`.
- **Freigabeseite:** zeigt jede Aktion mit Titel und Werten; geänderte Werte lassen sich je Aktion freigeben. Zuständige bietet sie nur aus der Liste an (`GET /api/ticket-options`).
- Entscheiden dürfen weiter Mitarbeiter und Leitung im Bereich Support (0026).

**Unter Vorbehalt (ohne Rückfrage entschieden, 02.12.2026):**
- Ohne `TICKET_ASSIGNEES` gilt für `mock-tickets` das Mock-Team aus den Seed-Daten (`support-1`, `support-2`), für `jira` niemand.
- Namen: Buchstaben, Ziffern, Leerzeichen, `._-`, höchstens 50 Zeichen; IDs höchstens 100 Zeichen wie `TicketUpdate.assignee`.
- Eine Zuweisung aufheben ist keine Aktion.

**Alternativen:** Status und Zuweisung in einer Aktion (Jira lehnt das ab); Zielsystem je Vorschlag durch das Modell (verboten, 0023); Zuständige aus Jira lesen (neue Pipeline, Personendaten).

**Folgen:**
- Nach einem Wechsel von `TICKET_SYSTEM` oder der Liste werden offene Freigaben für das alte System oder eine geänderte Person vor der Ausführung blockiert (`invalid_action`). Ablehnen geht weiter.
- Mit `TICKET_SYSTEM=jira` liest der Wissens-Sync Tickets weiter aus `mock-tickets`, weil `jira/read` kein Auflisten kennt.
- Kommentare, Statuswechsel und Zuweisungen in Jira sind erst nach dem echten Jira-Test belegt.

**Nachtrag (08.12.2026, Stufe A vom 07.12.2026, PR C `ticket-switch`):** Ticketsysteme lassen sich frei wechseln. Alle angeschlossenen Systeme bleiben angeschlossen.
- Ein Vorschlag geht weiter nur an das eingestellte System.
- Eine Freigabe behält ihr System. Sie lässt sich freigeben, ändern und ausführen, solange dieses System eingerichtet ist:
  - `mock-tickets` immer;
  - Jira über `JIRA_SITE_URL` oder als Anschluss `connected`;
  - Zammad als Anschluss `connected` (0053).
- Ist ihr System nicht mehr eingerichtet, lehnt die Entscheidung mit „Das Ticketsystem dieser Freigabe ist nicht angeschlossen.“ ab, und eine freigegebene Aktion wird blockiert (`invalid_action`). Ablehnen geht immer.
- Die Seite Einstellungen bietet nur eingerichtete Ticketsysteme an; der Server prüft das beim Speichern noch einmal (422).
- Woher das Wissen kommt: `connectors` (`ConnectionService.available_systems`), an `approvals` als Funktion übergeben, wie die aktuellen Einstellungen (0046).
- Die Folge oben („nach einem Wechsel … blockiert“) gilt damit nur noch für Systeme, die nicht mehr eingerichtet sind.
- Grenze bis PR D: Die Zuständigen sind noch eine Liste für alle Systeme. Eine Zuweisung an das vorige System scheitert deshalb nach einem Wechsel, wenn die Liste dort nicht passt.

**Nachtrag (08.12.2026, PR D `assignees-per-system`):** Zuständige gibt es je Ticketsystem.
- **Listen:** `TICKET_ASSIGNEES` (mock-tickets, leer: das Mock-Team), `TICKET_ASSIGNEES_JIRA` (Account-IDs) und `TICKET_ASSIGNEES_ZAMMAD` (Nummern der Konten, ab 2; 1 ist „kein Besitzer“). Jede lässt sich auf der Seite Einstellungen ändern.
- **Prüfung:** Ein Vorschlag nimmt die Liste des eingestellten Systems. Eine Freigabe wird gegen die Liste ihres eigenen Systems geprüft, auch nach einem Wechsel. Die Ändern-Formulare im Web und in Slack bieten die Personen dieses Systems an (`/api/ticket-options` liefert alle Listen).
- **Wissen (PR E `ticket-knowledge`):** Die Lese-Pipelines von Jira und Zammad können jetzt Tickets auflisten (`ticket.list`, je Seite bis 100, mit Kommentaren bzw. Artikeln). Der Wissens-Sync liest die Tickets jedes eingerichteten Systems als eigene Quelle (`tickets`, `tickets-jira`, `tickets-zammad`), egal welches System die Aktionen nutzen. Damit gilt die Folge oben („liest der Wissens-Sync Tickets weiter aus `mock-tickets`“) nicht mehr. Ist ein System nicht mehr eingerichtet, fallen seine Tickets beim nächsten Lauf aus dem Index; ein Fehler der Pipeline löscht nichts.
- **Umzug:** Migration 0026 verschiebt eine gespeicherte Liste zum gespeicherten Ticketsystem, mit Eintrag im Verlauf. Auf dem Server wird so aus `support-1=3,support-2=4` die Liste von Zammad. Ein Ticketsystem, das nur in `.env` steht, sieht die Migration nicht; dann bleibt die Liste, wo sie ist.
