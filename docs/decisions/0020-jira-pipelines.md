# 0020 Jira-Pipelines

Datum: 29.11.2026 · Status: angenommen · Meilenstein 2

**Kontext:** Jira Cloud ist das erste echte Fremdsystem. Der Jira-Node von n8n liefert im Fehlerfall keinen Statuscode, braucht interne IDs, kann keine Zuweisung aufheben und sendet nach einem Statuswechsel eine zweite Schreibanfrage.

**Entscheidung:**
- HTTP-Nodes mit dem Credential-Typ des Jira-Nodes (`jiraSoftwareCloudApi`). Gelesen wird über v2, geschrieben über v3.
- Die Site kommt beim Import aus `JIRA_SITE_URL`. Ohne die Variable importiert der Import keine Jira-Pipelines, zum Beispiel in der CI, und nimmt bereits veröffentlichte offline.
- Das Credential `jira` wird nur angelegt, wenn es fehlt, und ist auf den Host der Site beschränkt. Den Token trägt ein Mensch im Editor ein.
- Nur der Bereich „Softtesting“ (Key `SCRUM`): Geprüft werden der angefragte und der zurückgegebene Key, vor Änderungen an bestehenden Vorgängen mit einer eigenen Abfrage.
- Ein `update` ändert entweder den Status oder die Zuweisung. Schlägt nach einer erfolgreichen Schreibaktion das erneute Lesen aus Jira fehl, antwortet die Pipeline mit 502. Scheitert danach die Feldzuordnung, sind 500 oder eine unvollständige Antwort möglich. In allen diesen Fällen meldet der Connector ein unklares Ergebnis.
- Vorgangstyp, Prioritäten und Zielstatus stehen als IDs in den Workflows, ausgelesen mit `jira/meta`. Gelesene Status werden über ihre Kategorie zugeordnet. `in_progress` setzt „In Bearbeitung“, weil „In Überprüfung“ dieselbe Kategorie hat.
- Ausnahme vom kanonischen Datenmodell, vom Projektinhaber entschieden und nur für `jira/meta`: Die Pipeline liefert Jira-Einstellungen des Bereichs (Typen, Felder, Prioritäten, Status), weil es dafür kein kanonisches Objekt gibt. Sie sendet nur GET-Anfragen, gibt keine Vorgangsinhalte und keine Personendaten zurück und ist nicht an Connector oder Agent angebunden.

**Alternativen:** Jira-Node; Site-URL im Repo.

**Folgen:** Jira wird nur von Hand abgenommen, die CI prüft nur den Aufbau der Workflows und die Hilfsskripte, nicht den Jira-Import. Bereich und Vorgangstyp stehen fest in den Workflows. Für den Betrieb ist ein eigenes Dienstkonto nötig, das nur auf den Bereich zugreifen darf. Laut Atlassian lassen sich Bereichsberechtigungen in Jira Free nicht anpassen. Deshalb darf die Site in Phase 1 nur Testdaten enthalten.
