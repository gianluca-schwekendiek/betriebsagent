# 0049 Löschfristen für Wissensartikel und den Verlauf der Einstellungen

Datum: 06.12.2026 · Status: angenommen · nach Meilenstein 9 · erweitert 0024, 0046 und 0047

**Kontext:**
- Artikel (0047) behalten jeden Stand, archivierte Artikel bleiben für immer. Der Verlauf der Einstellungen (0046) wächst ebenso. Beide enthalten Namen und IDs von Personen, Artikel auch freien Text.
- Für die API sind beide Tabellen nur anfügbar (`REVOKE UPDATE, DELETE` für die Rolle `app`). Löschen darf nur der Eigentümer der Schemas, `app_owner`, dessen Passwort `api` nie sieht (0044).
- Bisher gab es nur eine Frist, für abgeschlossene Vorgänge (`privacy.retention_rules`, Zeile `cases`).

**Entscheidung (Stufe A vom 06.12.2026, alle Punkte per Dialog gewählt):**
- **Wer löscht (D2):** je Modul eine Funktion des Schema-Eigentümers mit `SECURITY DEFINER`: `knowledge.delete_expired_articles(days)` und `config.delete_expired_changes(days)`.
  - `search_path` ist fest auf das eigene Schema und `pg_temp` gesetzt.
  - Ausführen darf nur `app`; `PUBLIC` hat kein Recht. Angelegt und freigegeben wird in derselben Transaktion, wie es die PostgreSQL-Doku verlangt.
  - Die Funktion lehnt Fristen unter einem Tag ab (deine Wahl). Direktes `UPDATE` und `DELETE` bleiben für `app` verboten.
- **Fristen:** zwei neue Zeilen in `privacy.retention_rules`, `articles` und `settings_history`, anfangs aus. Jede Frist gilt für sich.
- **Artikel (A2):** Stände älter als die Frist gehen; der aktuelle Stand jedes Artikels bleibt immer. Ein archivierter Artikel geht mit allen Ständen, sobald das Archivieren länger als die Frist zurückliegt. Die Funktion sperrt die betroffenen Artikel vorher, damit Bearbeiten oder „Zurück zu Version n“ nicht gleichzeitig läuft.
- **Verlauf der Einstellungen (B1):** Einträge älter als die Frist gehen. Die aktuellen Werte in `config.entries` bleiben.
- **Ablauf:** im täglichen Löschlauf der API nach den Vorgängen. `privacy.retention_runs` zählt gelöschte Artikelstände und Einträge.
- **Bedienung:** zwei Felder auf der Seite Einstellungen (Rolle `admin`), dazu `set-retention --type articles|settings_history`. Ohne `--type` gilt der Befehl wie bisher für Vorgänge (deine Zustimmung zur Änderung von `set_retention_days` und `set-retention`). Jede Änderung einer Frist steht im Verlauf der Einstellungen.
- **Kein Pseudonymisieren** bei `delete-person`: Das entscheiden wir zusammen mit den Nutzer-IDs in `case_events` vor dem Echtbetrieb.

**Alternativen (Stufe A):** `DELETE` an `app` geben (D1; „nur anfügbar“ wäre dann nur noch im Code gesichert); ein eigener Job als `app_owner` per Timer (D3); eine gemeinsame Frist; nur archivierte Artikel löschen (A1); den neuesten Eintrag je Schlüssel behalten (B2); keine Frist für den Verlauf (B3); mindestens 30 Tage fest in der Funktion.

**Folgen:**
- „Zurück zu Version n“ geht nur noch innerhalb der Frist; danach fehlen alte Stände im Verlauf.
- Die Frist des Verlaufs löscht auch Einträge über frühere Änderungen der Fristen selbst.
- Eine missbrauchte Rolle `app` könnte mit einer Frist von einem Tag fast den ganzen Verlauf löschen. Das ist der Preis dafür, dass die Löschung in der API läuft, wie im Plan vorgesehen.
- In Backups bleiben gelöschte Zeilen etwa 3 Monate (0043). Eine Wiederherstellung löscht beim nächsten Lauf erneut, weil die Fristen nach Alter gelten.
- Ergänzt am 07.12.2026 (per Dialog, A2): Personen in `TICKET_ASSIGNEES` haben oft kein Konto. `export-person --assignee <Name>` und `delete-person --assignee <Name> --yes` finden sie über den Namen. Seit dem 08.12.2026 durchsuchen beide alle drei Listen (`TICKET_ASSIGNEES`, `…_JIRA`, `…_ZAMMAD`; Nachtrag in 0030). Der Export nennt je Liste die ID und ihren Verlauf (`lists`). Die Löschung entfernt die Person aus jeder Liste, und `config.redact_assignee` (Migration 0026) ersetzt sie im Verlauf aller drei Listen.
  - Der Export liefert nur die ID dieser Person: aus dem aktuellen Wert, dem Startwert und jedem Eintrag im Verlauf. Andere Personen desselben Werts stehen nicht darin.
  - Die Löschung entfernt die Person aus dem aktuellen Wert. Steht sie nur im Startwert, setzt sie einen geänderten Wert. Im Verlauf ersetzt die Funktion `config.redact_assignee` des Schema-Eigentümers (Migration 0023, gleiche Regeln wie oben) ihr Paar Name=ID durch „[gelöscht]“. Der neue Verlaufseintrag nennt sie nicht.
  - Den Startwert in `.env` ändert die App nicht; der Befehl sagt, wenn er die Person noch nennt.
  - Freigaben, die ihr ein Ticket zugewiesen haben, bleiben als Nachweis einer Entscheidung unverändert, wie die IDs in `case_events` (vor Echtdaten rechtlich klären).
