# Stand des Projekts

Stand: 15.12.2026 · Phase 1 · Die Prüfungen mit Befehl und Ergebnis stehen in [NACHWEISE.md](NACHWEISE.md).

## Meilensteine

| Nr. | Meilenstein | Status | Nachweis |
| --- | --- | --- | --- |
| 1 | Fundament | abgeschlossen; PR #1 gemergt | [Nachweis](NACHWEISE.md#nachweis-meilenstein-1) |
| 2 | Mock-Systeme und Pipelines | abgeschlossen; PR #2 gemergt | [Nachweis](NACHWEISE.md#nachweis-meilenstein-2) |
| 3 | Agent-Core und Freigaben | abgenommen, Bedrock-Test mit Haiku 4.5, CI grün; PR #3 gemergt | [Nachweis](NACHWEISE.md#nachweis-meilenstein-3) |
| 4 | Wissen | abgenommen, Bedrock-Test mit Titan und Haiku 4.5 bestanden, CI grün; PR #5 gemergt | [Nachweis](NACHWEISE.md#nachweis-meilenstein-4) |
| 5 | Ticket-Triage | abgenommen, echter Slack-, Jira- und Bedrock-Test bestanden, CI grün; PR #6 gemergt; Entscheiden im Chat, Markdown und Prompt: PR #7 gemergt | [Nachweis](NACHWEISE.md#nachweis-meilenstein-5) |
| 6 | Eingangsrechnungen | abgenommen, E2E grün (lokal ohne gVisor, in der CI mit gVisor), echter Bedrock-Test mit `invoice` bestanden, CI grün; PR #8 gemergt | [Nachweis](NACHWEISE.md#nachweis-meilenstein-6) |
| 7 | Telefon | auf deinen Wunsch vom 03.12.2026 mit nachgebildeten Anrufen abgenommen (E2E über Caddy), Tunnel am 04.12.2026 vom Tailnet getrennt (eigenes Netz), CI grün; PR #9 gemergt; der echte Testanruf folgt mit dem sipgate-Zugang | [Nachweis](NACHWEISE.md#nachweis-meilenstein-7) |
| 8 | Dashboard und Benchmark | abgenommen am 04.12.2026 mit echten Läufen (Haiku 4.5, Nova 2 Lite, Nova Pro), CI grün; PR #10 gemergt | [Nachweis](NACHWEISE.md#nachweis-meilenstein-8) |
| 9 | Betrieb | abgenommen am 06.12.2026 (deine Wahl A1): Wiederherstellung mit dem Test in CI und lokal belegt; die Wiederherstellung aus dem echten Backup folgt, sobald das Backup eingerichtet ist. PR #11 und #12 gemergt, Server eingerichtet | [Nachweis](NACHWEISE.md#nachweis-meilenstein-9) |
| 10 | Eigene Telefonie | geplant (Entscheidung 0065 vom 15.12.2026): Schritt 1 Doku und Regeln; als Nächstes der Prototyp auf dem Server mit Go/No-Go gegen die Qualitätsgrenzen | – |

## Aktueller Stand

- **Auf dem Server:** `8dab4d2` (PR #71 bis #78) seit dem 13.12.2026, 08:46 Uhr; alle Dienste gesund, `ready` 200. Docker-Updates kommen seit dem 13.12.2026 automatisch mit den übrigen Updates.
- **Seit den Meilensteinen dazugekommen:** Wissensartikel, Admin-Einstellungen, weitere Anbindungen (Zammad, HubSpot, ERPNext, Lexware Office, Gmail, IMAP/SMTP), Modellwahl im Chat, Vertex AI als zweiter Modellanbieter, überarbeitete Oberfläche, Kontakte mit Stufen für Antworten auf Mails, Tagesgrenzen.
- **Images (17.12.2026):** Die Debian-Pakete des Python-Basis-Images bekommen beim Bau ihre Sicherheitsupdates, der AWS-Helfer 1.8.7 wird aus dem Quelltext gebaut (Nachträge 0045 und 0057, [Nachweis](NACHWEISE.md#nachweis-basis-images-und-aws-helfer-nachträge-0045-0057)). Push, PR und Deploy stehen aus.
- **Nächste Schritte:** siehe „Offene Punkte“.

## Offene Punkte

- Systeme frei wechseln (dein Ziel vom 07.12.2026): Angeschlossene Systeme bleiben beim Wechsel des Ticketsystems angeschlossen. Noch nicht frei:
  1. ~~Offene Freigaben für das vorige System werden nach dem Wechsel blockiert~~: erledigt mit PR C, sie behalten ihr System, solange es angeschlossen ist.
  2. ~~`TICKET_ASSIGNEES` ist eine Liste für alle Systeme~~: erledigt mit PR D, eine Liste je System.
  3. ~~Die Seite Einstellungen bietet auch nicht angeschlossene Ticketsysteme an~~: erledigt mit PR C.
  4. ~~Der Wissens-Sync liest Tickets nur aus `mock-tickets`~~: erledigt mit PR E, je eingerichtetes System eine Quelle.
  5. ~~Nur für Ticketsysteme gibt es Vorlagen; CRM, ERP, Buchhaltung und Postfach hängen fest an den Mocks~~: erledigt mit PR #46 (`system-kinds`), #47 (ERPNext), #49 (HubSpot), #50 (Lexware Office) und dem Postfach (Gmail mit PR #57, IMAP und SMTP mit PR #58). Offen sind nur die echten Tests: HubSpot, ERPNext und Lexware Office mit deinen Testkonten, Gmail mit deinem Workspace.

  Für Punkt 5 hast du am 08.12.2026 die Zielsysteme gewählt:
  - CRM: HubSpot
  - ERP: ERPNext
  - Buchhaltung: Lexware Office
  - Postfach: Gmail mit Google Workspace

  Lieferanten werden über die USt-IdNr. verknüpft (Entscheidung 0055).
- M3: Test mit Haiku 5.5, sobald AWS das Kontingent erhöht hat. Die Bedienung am Handy ist mit PR 4 der Frontend-Runde 2 umgesetzt.
- Vertex AI (Entscheidung 0062) ruht seit dem 13.12.2026: Google hat die Erhöhung des Kontingents zweimal abgelehnt (`docs/VERTEX.md`). Die App läuft über Bedrock; ohne erlaubtes Vertex-Modell ruft sie Google nie auf. Falls es weitergeht:
  - Echter Test lokal: Anmeldung geht, aber das Kontingent für Claude am Ort `eu` steht auf 0. Du beantragst eine Erhöhung (`eu_multi_region_online_prediction_requests_per_base_model`, je `anthropic-claude-…`); danach die Testanfragen noch einmal.
  - Danach der Benchmark mit Opus, Sonnet und Haiku 5.5 über Vertex, nach deinem Ja.
  - Auf dem Server der Pool mit dem CA-Zertifikat (`docs/VERTEX.md`, Abschnitt 4).
  - Ungeprüft: ob auch Kontingente für Tokens je Minute auf 0 stehen; ob Vertex den Principal aus dem Pool direkt annimmt.
- Wissensdatenbank: Titan liegt im Benchmark unter dem lokalen Modell (hybrid 16/20 gegen 18/20). Mit M8 entscheiden, ob Cohere Embed Multilingual v3 auf Bedrock oder ein lokales Modell in `api` getestet wird; Letzteres bräuchte fastembed und onnxruntime im Produktiv-Image.
- Wissensdatenbank: Export und Löschung je Person betreffen den Index nicht, weil er die Quellen spiegelt; vor echten Daten klären (Entscheidung 0029).
- Modell je Aufgabe (Entscheidung 0028): umgesetzt, PR #4 gemergt. Am 02.12.2026 mit `BEDROCK_MODEL_TRIAGE` (Haiku 4.5) echt getestet (Nachweis Meilenstein 5).
- Markdown: Der Web-Chat zeigt Antworten seit dem 02.12.2026 formatiert (Entscheidung 0035). Slack und die Vorgangsseite zeigen weiter reinen Text, die Sternchen bleiben dort sichtbar.
- Prompt für `triage`: Ein Kommentartext, der wie eine Notiz über einen Test klingt, führt noch zu einer Rückfrage (Annahme, siehe Nachweis Meilenstein 5).
- E2E- und Neustart-Tests prüfen den Modell-Modus von `api` nicht, bevor sie Anfragen senden. Bis dahin gilt die Warnung in `docs/BEDROCK.md`; sie betrifft seit Entscheidung 0062 auch Modelle über Vertex AI (`docs/VERTEX.md`). Eine Prüfung bräuchte einen neuen, nur lesbaren Statuswert und damit eine eigene Freigabe.
- Tägliche Kostengrenze: in M5 umgesetzt (Entscheidung 0032). Betrag: 2 USD je Tag, am 02.12.2026 von dir festgelegt. Er wird beim Umstellen auf `live` gesetzt (früher `bedrock`, `AGENT_DAILY_COST_LIMIT_USD=2`); ohne ihn startet `api` in diesem Modus nicht. Seit Entscheidung 0062 zählt er Bedrock und Vertex AI zusammen.
- Ticket-Triage: Neue Jira-Tickets als Eingang (n8n-Trigger laut Plan) sind nicht Teil von M5, am 02.12.2026 von dir entschieden. Es fehlen eine Ereignis-Pipeline oder `ticket.list` in `jira/read`; Jira Cloud erreicht das lokale n8n nicht.
- Geklärt am 06.12.2026: Die `400 Bad Request` von n8n kurz vor jedem Schreibaufruf an die Mock-Systeme ist die Bereitschaftsprüfung des Connectors (`N8nWriter.is_ready`, Entscheidungen 0021 und 0025). Sie sendet eine leere Anfrage, die n8n ohne Aufruf des Fremdsystems ablehnt; die Zeile schreibt der Logger `httpx2`. Keine Folgen für Audit, Dashboard oder Kosten. Auf deine Wahl (V0) nur in `pipelines/README.md` beschrieben, kein Code geändert.
- Beobachtung vom 06.12.2026, nicht untersucht: `connectors.pipeline_status` zählte in 24 Stunden 2 Lesefehler bei `mock-mail/read` und einen bei `mock-tickets/read` (`pipeline_error`).
- Wissensseite (Entscheidung 0047): siehe „Nachweis Wissensseite“.
  - Erledigt (Entscheidung 0049): eigene Löschfrist für alte Artikelstände und archivierte Artikel, anfangs aus.
  - Gesenkt (Entscheidung 0048): eingeschleuste Anweisungen. Unsichtbare Zeichen werden abgelehnt oder entfernt, jeder Treffer nennt seine Herkunft, auffällige Abschnitte werden markiert, der Benchmark prüft präparierte Dokumente, und jede Schreibaktion braucht eine Freigabe.
  - Erledigt (Entscheidung 0048): Quellenangaben in Web-Chat, Vorgängen und Slack verlinken auf die Wissensseite; ältere Chat-Nachrichten bleiben ohne Link.
  - Erledigt (Entscheidung 0048): Vorgänge aus dem Testformular zeigten dem ganzen Bereich Antworten, die mit den Rechten der fragenden Person entstanden. Jetzt sieht die Inhalte nur sie.
- Admin-Einstellungen (Entscheidung 0034): umgesetzt als S1 (Entscheidung 0046), siehe „Nachweis S1“.
  - Erledigt am 06.12.2026 (R1, Branch `retention-history`): Auch Änderungen der Löschfrist über die CLI stehen im Verlauf, ohne Person als „Kommandozeile“. PR #15 gemergt als `6550f08`. CI auf `main` (Lauf 47610139510) grün: „Lint, type check, tests, images“ (21:21 Min.), „Server images (arm64)“ (1:05 Min.), „No AI attribution“. Deploy durch dich; auf dem Server geprüft: alle Dienste gesund, keine Fehler im Log von `api`, `/api/health/ready` 200.
  - Erledigt (Entscheidung 0049): eigene Löschfrist für den Verlauf der Einstellungen, anfangs aus. Seit dem 07.12.2026 finden Export und Löschung auch die Zuständigen aus `TICKET_ASSIGNEES` (`--assignee`).
- Sandbox: gVisor als Docker-Runtime gewählt, nach Tests am 03.12.2026 unter Docker Desktop und Linux (Entscheidung 0036). Lokal läuft der Runner ohne gVisor; die Isolation prüfen nur CI und VPS. Auf dem Server ist gVisor seit M9 eingerichtet; der Selbsttest meldete dort `ok: gVisor` (Nachweis Meilenstein 9).
- Sandbox: Bei vielen Rechnungen auf einmal wartet Docker vor jedem Neustart des Runners länger (9 Aufträge: bis 13,4 s). Für Phase 1 hingenommen; bei Bedarf neu entscheiden.
- Code im Image gehört seit M9 `root`, die Container laufen nur lesbar (Entscheidung 0044).
- Eingangsrechnungen (Entscheidung 0037): Vorgänge aus dem Postfach gehören der festen ID „Postfach des Agenten“ statt einem technischen Konto (Abweichung von der Stufe A). Ein echtes Postfach gibt es seit den Entscheidungen 0060 und 0061 über Gmail oder IMAP; Rechnungen kommen aus dem Label bzw. Ordner „Rechnungen“. Der echte Test steht noch aus. Kleinbetragsrechnungen werden wie volle geprüft. Aufbewahrungspflicht für Belege gegen die Löschung je Person vor dem Echtbetrieb klären. Der Rückbau der Migration 0012 löscht alle Rechnungsvorgänge.
- Vor dem Echtbetrieb rechtlich klären: Nutzer-IDs in `case_events`, Löschfristen, ob der Export auch Werte enthalten muss, die jemand in fremden Vorgängen eingetragen hat (Entscheidung 0024), und ob die Anthropic-Bedingungen zur Nutzung passen.
- Geheimnisse: Seit dem 13.12.2026 läuft `mocks` als eigener Nutzer und bindet nur das Volume `mocks_secrets` mit seinen zwei Geheimnissen ein (Nachtrag 0007).
- `.claude/settings.json` erlaubt ohne Rückfrage nur das Anlegen des Branches für M1.

- GitHub Free privat: Branch-Schutz und Pflicht-Checks sind nicht erzwingbar (Entscheidung 0001).
- Prüfung auf bekannte Schwachstellen (Entscheidung 0057): die Pakete in `uv.lock` und `web/package-lock.json` und die eigenen Images bei jedem Push, dazu wöchentlich die Images von postgres, n8n und restic als Bericht.
- Postfach (Entscheidung 0060): Export, Löschung je Absender und die Löschfrist `mails` sind da. Mails in Gmail selbst löscht die App nicht; das bleibt ein Handgriff von dir. Vor dem Echtbetrieb klären: Aufbewahrungspflichten für Geschäftsmails gegen die Löschung je Person.
- Kontakte (Entscheidung 0063): Stufen je Adresse oder Domain für Antworten auf Mails, Reiter „Kontakte“ auf der Seite Mail. Offen: ein auswertbares Prüfergebnis für IMAP (bis dahin höchstens „Nur Öffentliches“); die Regel für Gmail ist an einer echten Mail ungeprüft.
- Tagesgrenzen (Entscheidung 0064): je Person, Mail-Absender und Rufnummer, für Uploads und Artikelfassungen, dazu höchstens 4 gleichzeitige Modellläufe. Die Werte sind Schätzungen für den Prototyp.
- Jira: Seit M5 schreiben Aktionen nach Jira, wenn `TICKET_SYSTEM=jira` gesetzt ist (Entscheidung 0030). Kommentar, Zuweisung und Statuswechsel sind am 02.12.2026 mit dem echten Jira getestet (Nachweis Meilenstein 5). Für Zuweisungen braucht `TICKET_ASSIGNEES` die Account-IDs. Solange `TICKET_SYSTEM=jira` gilt, keine E2E- und Neustart-Tests starten: Sie würden Tickets in Jira anlegen. Typ, Prioritäten und Zielstatus stehen als IDs in den Workflows und müssen nach Änderungen in Jira mit `jira/meta` geprüft werden.
- Slack: Nachrichten, die schon in Slack stehen, löscht die App nicht, auch nicht bei der Löschung einer Person (Entscheidung 0033).
- Entscheidungen unter Vorbehalt vom 02.12.2026 (ohne Rückfrage getroffen, während du weg warst): jeweils im gleichnamigen Abschnitt der Entscheidungen 0030 bis 0033.
- n8n: Ob die weiter aktiven Module, zum Beispiel `chat-hub` und `workflow-builder`, Modelle aufrufen können, ist nicht geklärt. Aus dem Repo entfernte Workflows bleiben in n8n aktiv; nur die Jira-Workflows gehen bei leerer `JIRA_SITE_URL` offline.
- n8n: Die Zugangsdaten `mock-token` gelten nur für die Mock-Systeme (`allowedDomains`).
- Erledigt in M9 (Entscheidungen 0043 bis 0045): getrennte DB-Rollen, Backup von App-, DBOS-, n8n- und Mock-Datenbank, Umgang mit fehlenden Reservierungen nach dem Einspielen, Anmeldung bei AWS mit IAM Roles Anywhere. Offen: Löschung in Backups wirkt erst nach 3 Monaten, vor Echtdaten rechtlich klären.
- Erledigt in M9 (Entscheidung 0044): Löschfrist und SSRF-Schutz in n8n, Image ohne Mocks, `CONNECT` je Datenbank, Größengrenze der Connectors, HSTS, Limit je IP, Einrichtungscode, `FORWARDED_ALLOW_IPS`. Domain, Geheimnisse und gVisor auf dem Server sind seit dem 04.12.2026 eingerichtet (Nachweis Meilenstein 9).
- Web-UI: Passwortänderung durch den Nutzer selbst: umgesetzt mit PR 5 der Frontend-Runde 2 (Nachtrag 0009).
- Telefon (Entscheidungen 0038, 0039):
  - **Eigene Telefonie (Meilenstein 10, Entscheidung 0065):** SIP-Trunk, Asterisk und `voicegw` statt sipgate Flow, sipgate Flow bleibt umschaltbar. Nächster Schritt: Prototyp auf dem Server mit Test-Trunk (sipgate trunking, 30 Tage kostenlos), Transcribe und ElevenLabs; Kosten nur nach deiner Freigabe. Vorher klären: ElevenLabs-Plan (Professional Voice Clone ab Creator) und deine Aufnahmen.
  - **Kosten:** sipgate Flow ab 249,95 € netto im Monat liegt über dem Budget. Der Tailscale-Personal-Plan ist laut Tailscale nur für nicht kommerzielle Nutzung gedacht. Beides entscheidest du vor dem Echtbetrieb.
  - **Echter Testanruf:** nachholen, sobald der sipgate-Zugang steht (Abnahme am 03.12.2026 auf deinen Wunsch geteilt).
  - **Gerät `phone-webhook`:** bleibt im Tailnet für den echten Testanruf, bis du es unter Machines löschst.
  - **Datenschutz:** Der Satz in der Ansage ist ein Platzhalter; die echte Datenschutzseite folgt vor dem Echtbetrieb.
  - **Bekannte Grenzen:**
    - Ein Absturz von `api` in einem kurzen Fenster lässt den Anruf bis zur Übergabe hängen.
    - Bei vielen gleichzeitigen Anrufen reicht der Datenbank-Pool nicht.
    - Wiederholt sipgate ein Ereignis, wird daraus eine neue Frage.
    - Nationale Nummern gelten als deutsche.

- Benchmark (Entscheidung 0041):
  - **Sonnet 5.5 und Opus 5.5:** Kontingent bei AWS beantragen (Service Quotas, Frankfurt); danach Sonnet 5.5 messen. Abo und Rechte stehen. Der zweite Weg über Vertex AI (Entscheidung 0062) wartet auf das Kontingent bei Google, siehe „Nachweis Vertex AI“.
  - Haiku 5.5: Kontingent weiter 0. Am 06.12.2026 lehnte AWS Haiku 5.5, Sonnet 5.5 und Opus 5.5 auf dem Server weiter ab; die Erhöhung für Haiku 5.5 hat AWS am 07.12.2026 abgelehnt.
  - Ein Lauf ohne erfolgreichen Aufruf gilt seit dem 07.12.2026 als fehlgeschlagen. Die drei Läufe vom 06.12.2026 mit Haiku 5.5, Sonnet 5.5 und Opus 5.5 stehen noch als abgeschlossen mit 0 % in `benchmark.runs`; sie zu ändern, bräuchte deine Freigabe.
  - Welches Modell welche Aufgabe übernimmt, hast du am 07.12.2026 nach den Läufen entschieden (siehe „Modelle je Aufgabe auf dem Server“). Nova Pro bräuchte vorher ein Entfernen der `<thinking>`-Blöcke.
  - Embedding-Modell: Cohere Embed v4 und das lokale Modell liegen gleichauf vor Titan; die Entscheidung (0029) steht aus.
  - Telefon nur als Text; Hörtest, Stimmen und Spracherkennung folgen mit dem echten Anruf.
  - Aus dem Review, nicht behoben: Nach dem Ende der Sitzung (4401) baut die Seite erst nach der nächsten Eingabe neu auf; die Aufzeichnung der Pipelines ist je Prozess global.
  - Beobachtung der Subagents beim Schreiben der Testsätze, nicht behoben (außerhalb von M8): In `backend/tests/invoice_samples.py` hat `DUPLICATE` (PO-4006) „Kopierpapier A4“ zu 3,10 €, der Seed-Beleg D-6006 „Kopierpapier A3“ zu 6,50 €.

## Entscheidungen

Siehe `docs/decisions/`.
