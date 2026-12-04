# 0043 Backup und Wiederherstellung

Datum: 04.12.2026 · Status: angenommen · Meilenstein 9 · ergänzt 0021, 0022, 0024

**Kontext:** Der Plan verlangt einen täglichen verschlüsselten Dump an einen zweiten Ort. Abnahme von M9 ist eine getestete Wiederherstellung aus dem Backup. 0021 ließ offen, was nach dem Einspielen mit Schreibvorgängen geschieht, deren Reservierung fehlt.

**Entscheidung (Variante B1 der Stufe A; Abhängigkeit freigegeben; Aufbewahrung, Mock-Daten und offene Freigaben am 04.12.2026 von dir entschieden):**
- **Werkzeug:**
  - restic 0.20.0 (BSD-2-Clause) aus dem offiziellen Image `restic/restic`, gepinnt mit Digest.
  - Ziel ist die Storage Box BX11 in Finnland über SFTP auf Port 23, mit eigenem SSH-Schlüssel und festem Host-Key.
  - Lokal und in der CI dient ein Volume als Repository.
- **Inhalt:**
  - `backup-dump` erzeugt mit dem pgvector-Image Dumps (`pg_dump -Fc`) der Datenbanken App, DBOS, n8n und Mock-Systeme. Die Mock-Systeme hast du dazugenommen, damit Vorgänge und Tickets zusammenpassen.
  - `backup` sichert die Dumps und die Volumes `secrets`, `owner_secrets`, `bedrock_secrets`, `slack_secrets`, `sipgate_secrets`, `aws_ca`, `aws_secrets`, `n8n_data` und `caddy_data`.
  - Nicht gesichert wird `backup_secrets`: Sein Passwort liegt zusätzlich bei dir.
  - **Reihenfolge der Dumps:** DBOS vor der App. DBOS ist dann höchstens hinter der App, wie nach einem Absturz, und wiederholt Schritte, die sich gefahrlos wiederholen lassen. Andersherum könnte DBOS auf Zeilen warten, die fehlen (Befund aus dem Review). n8n und die Mock-Systeme kommen zuletzt.
  - Nach dem Backup löscht `backup` die Dumps im Klartext vom Server.
- **Aufbewahrung:** 7 tägliche, 4 wöchentliche und 3 monatliche Stände (deine Wahl). Nach jedem Lauf folgen `forget --prune` und `check`.
- **Zeitplan:** ein systemd-Timer, täglich etwa 03:15 Uhr. Ein verpasster Lauf folgt nach dem nächsten Start. Gemeldet werden Start und Exit-Status an healthchecks.io.
- **Schlüssel:** `backup-key`. `init` erzeugt Passwort und SSH-Schlüssel und zeigt das Passwort einmal. `password` nimmt ein bestehendes Passwort verdeckt an, `host` und `install` richten die Storage Box ein.
- **Wiederherstellung** nur in eine frische Umgebung:
  1. `restore-files` legt Volumes und Dumps des Snapshots zurück.
  2. `restore-approvals` lädt die Dumps (`restore-db`, als Superuser, mit Eigentümern und Rechten). Dann migriert es sie auf den Stand des Codes (`restore-migrate`) und regelt die Freigaben, bevor `api` startet:
     - **Offene Freigaben werden abgebrochen** (deine Wahl). Sie können nach dem Backup genehmigt und ausgeführt worden sein; eine zweite Genehmigung würde doppelt schreiben.
     - **Genehmigte Aktionen ohne Ausführung** bekommen eine Ausführung mit unklarem Ergebnis (Code `restored`). Ein Mensch klärt sie wie gewohnt, und zwar sofort, weil nichts mehr läuft. Gesendet wird für sie nie etwas.
  3. Der Stack startet; der Dispatcher schließt beides ab.
  - `restore-files` bricht ab, wenn ein Volume der App nicht leer ist, und `restore-db`, wenn die App-Datenbank schon Tabellen hat. Sonst mischten sich alte und eingespielte Daten, oder `pg_restore` bliebe an einem neueren Schema halb stehen (Befund aus dem Review).
- **Test:** Die CI prüft bei jedem Push den ganzen Weg (`tests/backup_acceptance`):
  1. drei Vorgänge vorbereiten, n8n stoppen
  2. Backup
  3. Volumes der App löschen
  4. wiederherstellen und prüfen: Verlauf, das Ticket genau einmal, abgebrochene Freigabe, Klärung ohne Schreiben, n8n mit seinen Zugangsdaten

**Alternativen:**
- B2: nur die Backups von Hetzner. Derselbe Anbieter, kein konsistenter Stand von Postgres.
- B3: Archivierung des WAL. Genauer, aber deutlich aufwendiger.
- BorgBackup statt restic. Gleichwertig, braucht Borg aber auch auf der Gegenseite.
- Offene Freigaben nach dem Einspielen mit Hinweis offen lassen: Das Risiko, doppelt zu schreiben, bliebe.

**Folgen:**
- App- und DBOS-Datenbank werden nacheinander gesichert, nicht gleichzeitig. Was das offen lässt, regelt die Wiederherstellung wie oben.
- Eine Löschung nach DSGVO wirkt in Backups erst nach Ablauf der Aufbewahrung, also nach etwa 3 Monaten (0024). Das gehört vor Echtdaten in die rechtliche Prüfung.
- Ohne das Passwort ist das Backup verloren. Den Host-Key der Storage Box übernimmt `host` beim ersten Mal, weil Hetzner keine Fingerprints veröffentlicht.
- Abnahme von M9: Wiederherstellung aus dem echten Backup auf der Storage Box (Stopp 10).
