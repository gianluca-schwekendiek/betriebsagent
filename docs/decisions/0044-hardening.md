# 0044 Härtung für den Betrieb

Datum: 04.12.2026 · Status: angenommen · Meilenstein 9 · ergänzt 0009, 0018, 0022

**Kontext:** Mit M9 ist der Prototyp aus dem Internet erreichbar. Offen waren dafür:
- 0009: Ohne ein Limit je Adresse kann jeder Konten absichtlich sperren. Den zweiten Faktor richtete ein, wer das Passwort kannte.
- Die Rolle `app` besaß alle Schemas. Sie hätte also den Trigger von `case_events` abschalten können, und jede Rolle durfte sich mit jeder Datenbank verbinden.
- n8n bewahrte Ausführungen 14 Tage auf und hatte keinen SSRF-Schutz.
- Nur die Sandbox war gehärtet.

**Entscheidung (Stufe A vom 04.12.2026, dazu deine Antworten in Schritt 3):**
- **Container:**
  - `api`, `mocks`, `n8n` und `caddy` laufen nur lesbar, ohne Capabilities und mit `no-new-privileges`.
  - Geschrieben wird nur in Volumes und ein tmpfs unter `/tmp`. n8n bekommt zusätzlich eines unter `~/.cache`, dorthin schreibt es beim Start die Dateien des Editors.
  - Caddy bindet die Ports 80 und 443 ohne Capability: Docker gibt Containern niedrige Ports frei.
  - Der Code in den Images gehört `root`. Die Mocks haben ein eigenes Image, das Image von `api` enthält weder Mocks noch Seed-Daten.
  - `develop.watch` von `api` ist entfernt, weil es Code in den nur lesbaren Container kopieren würde (deine Entscheidung).
- **Anmeldung:**
  - **Limit je Adresse:** 10 falsche Passwörter oder Codes sind frei, danach verdoppelt sich die Wartezeit von 1 s bis 15 min.
  - Solange eine Adresse wartet, antwortet die API mit 429 und `Retry-After` und prüft nichts. Die Versuche zählen dann auch nicht für die Sperre eines Kontos.
  - Die Zähler liegen nur im Speicher, eine IPv6-Adresse zählt je /64. Eine Stunde nach dem letzten Fehler ist eine Adresse vergessen, und eine vollständige Anmeldung setzt sie zurück.
  - Die Adresse kommt aus `X-Forwarded-For`. Darauf vertraut uvicorn auf dem Server nur von Caddys fester Adresse (`compose.prod.yml`).
  - Höchstens 2 Prüfungen laufen gleichzeitig je Adresse. Sonst käme ein Schwall paralleler Anfragen durch die Prüfung, bevor der erste Fehlversuch zählt (Befund aus dem Review).
- **Einrichtungscode für TOTP:**
  - Das Secret des zweiten Faktors zeigt die API nur mit einem einmaligen Code. `create-user`, `reset-second-factor` und `setup-code` geben ihn einmal aus.
  - Gespeichert wird nur sein SHA-256. Er gilt 72 h.
  - Ein falscher Code zählt wie ein falscher TOTP-Code, für das Konto und für die Adresse. Mit der Bestätigung ist er verbraucht.
  - Ein neuer Code verwirft eine begonnene Einrichtung. Die Bestätigung braucht einen noch gültigen Code (Befund aus dem Review).
  - Testnutzer außerhalb der Produktion haben bei jedem Start ihr Passwort als Code.
- **Rollen in der Datenbank:**
  - `app_owner` besitzt die Datenbanken und Schemas der App und führt die Migrationen aus, für Alembic und DBOS. `db-bootstrap` übergibt Objekte aus der Zeit davor mit `REASSIGN OWNED`.
  - `app`, die Rolle der API, darf Daten lesen, anlegen, ändern und löschen. Kein DDL, kein `TRUNCATE`, keine temporären Tabellen. Auf `audit.case_events` darf sie nur `INSERT` und `SELECT`, der Trigger bleibt als zweite Sperre.
  - Tabellen späterer Migrationen bekommen dieselben Rechte über Default Privileges. Eine weitere nur anfügbare Tabelle muss `UPDATE` und `DELETE` in ihrer Migration selbst entziehen.
  - DBOS bekommt nach seiner Migration für `app` genau die Rechte, die DBOS 3.7.0 einer Anwendungsrolle gibt. Die Option `application_role` nutzen wir nicht, weil DBOS dann die URL loggt.
  - Das Passwort von `app_owner` liegt im eigenen Volume `owner_secrets`. Es wird nie in `api` eingebunden, die unter demselben Nutzer läuft wie `migrate`.
  - `CONNECT` gibt es für `PUBLIC` auf keiner Datenbank mehr. Jede Rolle erreicht nur ihre eigenen Datenbanken; `app_owner` zusätzlich `postgres`, weil die Migration von DBOS dort prüft, ob ihre Datenbank existiert.
- **n8n:**
  - Ausführungen werden nach 7 Tagen gelöscht (Annahme).
  - Der SSRF-Schutz ist an: Die Pipelines erreichen keine privaten oder lokalen Adressen. Erlaubt ist nur der Host `mocks`, Jira liegt unter einer öffentlichen Adresse.
- **Connectors:** Eine Antwort der Pipeline wird nur bis 70 MB gelesen, gemessen nach dem Entpacken. Das reicht für eine Nachricht mit zehn Anhängen zu 5 MB in Base64. Eine größere Antwort ist ein Fehler, bei Schreibaufrufen ein unklares Ergebnis.
- **Logs und Header:**
  - Logs werden als JSON-Zeilen aus der Standardbibliothek geschrieben. Die Zeilen von uvicorn enthalten keine Client-Adresse und keinen Query-String.
  - Caddy filtert aus seinen eigenen Zeilen, etwa Fehlern des Proxys, Client-Adresse, Port, Header und Query-String (Befund aus dem Review).
  - Die Sicherheits-Header gelten auch für `/api`. HSTS gibt es nur mit der echten Domain, ohne `includeSubDomains` und `preload`.

**Alternativen:**
- **Limit:** Ein Limit je Adresse in Caddy bräuchte ein fremdes Plugin. Gespeichert in der Datenbank, stünden Adressen in Backups.
- **Rollen:**
  - DBOS mit `application_role`: loggt die URL.
  - Ein gemeinsames Secrets-Volume, getrennt nur über Dateirechte: `api` und `migrate` laufen unter derselben UID.
- **n8n:** erfolgreiche Ausführungen gar nicht speichern. Das spart Daten, erschwert aber die Fehlersuche im Editor.

**Folgen:**
- **Bekannte Restrisiken:**
  - Wer ein eigenes Konto hat, setzt seine Adresse mit jeder vollständigen Anmeldung zurück.
  - Viele Menschen hinter einer Adresse teilen sich die 10 freien Fehlversuche je Stunde.
  - Ein Neustart von `api` vergisst alle Zähler.
- **Tests:**
  - Leeren der Tabellen, Schemaänderungen in DBOS-Tests und die Suche über alle Tabellen im E2E laufen als `app_owner`. Die Tests selbst laufen als `app`, wie die API.
  - `dev` und `e2e` binden dafür `owner_secrets` ein.
- **Bestehende lokale Umgebungen** stellt das nächste `docker compose up` ohne Datenverlust um: Rolle anlegen, Objekte übergeben, Migration 0017.

**Nachtrag (13.12.2026, per Dialog): Grenzen für Anfragen, Speicher und Anmeldung**
- **Größe:** Caddy nimmt für `/api/*` höchstens 1 MB je Anfrage an und antwortet sonst mit 413. Rechnungen (6 MB) und Telefon (64 KB) behalten ihre eigenen Grenzen.
- **Speicher und Prozesse:** Jeder dauerhaft laufende Dienst hat `mem_limit` und `pids_limit`. Zusammen bleiben sie unter den 8 GB des Servers.
- **Anmeldung:** 5 falsche Passwörter sperren ein Konto für 15 min nur für die Adresse, von der sie kamen. Das ganze Konto sperrt erst nach 50 (`login_account_max_failures`) oder nach 5 falschen zweiten Faktoren. Die Sperre je Konto und Adresse liegt nur im Speicher, das Konto als Hash.
- **Live-Verbindungen:** höchstens 5 je Person; weitere Seiten laden wie ohne Verbindung alle 5 s nach.
- **Alternative:** die Sperre je Konto und Adresse in der Datenbank. Dann stünden Adressen in Backups.
- **Prüfung des Passworts:** Sie läuft außerhalb der Datenbank-Transaktion. Was sich währenddessen ändert (Sperre, neues Passwort, Deaktivierung), zählt beim Abschluss.
