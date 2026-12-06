# 0024 Verlauf, Löschfristen, Auskunft und Löschung

Datum: 30.11.2026 · Status: angenommen · Meilenstein 3 · weitere Löschfristen durch 0049

**Kontext:** Der Verlauf darf nur ergänzt werden, personenbezogene Daten müssen aber löschbar sein. Export und Löschung betreffen Daten aus mehreren Modulen.

**Entscheidung:**
- `case_events` enthält nur IDs, Codes, Modell, Dauer, Tokens und Kosten. Inhalte liegen in löschbaren Tabellen. Trigger verhindern UPDATE, DELETE und TRUNCATE.
- Jedes Ereignis wird zusammen mit der Änderung gespeichert, die es beschreibt. Statusereignisse haben feste IDs und entstehen nur einmal. Modell- und Tool-Aufrufe werden jedes Mal einzeln protokolliert, auch nach einem Wiederanlauf.
- Das neue Modul `privacy` (Tabellen `retention_rules`, `retention_runs`, `erasure_jobs`) nutzt die Interfaces der anderen Module. Nur `api` importiert es.
- **Löschlauf:** einmal je Tag (UTC), verpasste oder abgebrochene Läufe werden nachgeholt. Er löscht abgelaufene Sitzungen. Abgeschlossene Vorgänge löscht er erst, wenn per Befehl eine Frist gesetzt ist. Für Vorgänge gibt es vorerst keine. Ändert sich die Frist während eines Laufs, beginnt er mit der neuen von vorn. Eine schon begonnene Löschung kann noch nach der alten Frist zu Ende laufen.
- **Export je Person:** Konto, eigene Vorgänge mit vollständigem Verlauf, eigene Entscheidungen und Klärungen in fremden Vorgängen. IDs anderer Personen sind nicht enthalten. Seit Entscheidung 0051 gehört die eigene Anordnung der Startseite dazu (`start_page`); die Löschung entfernt sie.
- **Löschung je Person:** Der Befehl legt einen Auftrag ohne E-Mail-Adresse an, ausführen kann ihn nur `api`. Laufende oder unklare Ausführungen blockieren die Löschung. Bis sie geklärt sind, werden die übrigen offenen Anfragen der Person zurückgezogen und noch nicht begonnene Ausführungen gesperrt. Gelöscht werden Vorgänge, Freigaben und DBOS-Daten. Nach dem Konto werden Vorgänge gelöscht, die inzwischen noch entstanden sind. Erst dann gilt der Auftrag als erledigt.
- Während eine Anfrage einen Vorgang speichert, wird kein Konto gelöscht. Ist das Konto schon gelöscht, wird kein Vorgang gespeichert. Dafür genügt eine Sperre im Prozess, weil nur ein `api`-Prozess läuft.
- In fremden Vorgängen steht nach der Löschung „gelöschter Nutzer“. Deaktivierte Konten gelten nicht als gelöscht. Dafür hat `auth` die neue, nur lesende Methode `get_display_name`.

**Alternativen:** Schutz des Verlaufs nur im Code oder mit getrennten DB-Rollen (wird in M9 geprüft); DBOS-Zeitplan für den Löschlauf; Löschbefehle je Modul.

**Folgen:**
- Die Trigger schützen vor Versehen, nicht vor einer kompromittierten Rolle `app`, der die Datenbank gehört.
- n8n-Daten, Backups, Logs und bereits angelegte Tickets in Zielsystemen sind nicht Teil der Löschung. n8n und Backups folgen in M9. Freitext über andere Personen lässt sich nicht zuverlässig finden.
- Nach einem Absturz können die Zähler eines Löschlaufs zu niedrig sein. Vorgänge, deren Löschung der Dispatcher beendet, zählen sie nicht mit.
- Die Anfrage-ID eines gelöschten Vorgangs kann derselbe Nutzer nicht erneut verwenden.
- Rechtlich offen vor dem Echtbetrieb: Nutzer-IDs in `case_events`, die Löschfristen und ob der Export auch Werte enthalten muss, die jemand in fremden Vorgängen eingetragen hat. Geänderte Texte können Inhalte anderer Personen enthalten. Bisher fehlen geänderte Vorschläge und eingetragene Ticketnummern aus fremden Vorgängen.
