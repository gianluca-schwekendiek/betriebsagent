# 0017 Aufbau der Pipelines

Datum: 28.11.2026 · Status: angenommen · Meilenstein 2

**Kontext:** Jede Pipeline übersetzt ein Fremdprogramm ins kanonische Modell. Der Connector soll für alle Programme denselben Vertrag nutzen.

**Entscheidung:**
- Je Programm eine Lese- und, wo nötig, eine Schreib-Pipeline; ein Switch verteilt nach `object` und `op`. In M2 schreibt bei den Mocks nur `mock-tickets`.
- Einheitlicher Vertrag (`pipelines/README.md`): Erfolg immer als `{"items": […]}`, Fehler als HTTP-Status mit festem Code, ohne Inhalte des Fremdsystems.
- Zuordnung nur mit Set-Nodes. Beträge und Mengen sind Strings; n8n rechnet nicht mit Beträgen.
- IDs werden vor dem Einsetzen in eine URL gegen ein festes Muster geprüft. HTTP-Nodes folgen keinen Weiterleitungen und wiederholen nichts.
- Das Credential `mock-token` ist in n8n auf den Host `mocks` beschränkt.
- Das Repo ist die Quelle. Der Import vergleicht es mit dem Stand in n8n, importiert nur abweichende Workflows und überschreibt dabei Änderungen aus dem Editor. Grund: Ein Import deaktiviert den Workflow, und ein laufendes n8n übernimmt die erneute Veröffentlichung erst nach bis zu 15 Sekunden.

**Alternativen:** ein Workflow je Operation; Antwort immer 200 mit Fehler im Body; Abbruch des Workflows bei Fehlern (immer 500).

**Folgen:** Die Ticket-Zuordnung steht in der Lese- und in der Schreib-Pipeline; die Testdaten und der e2e-Test sichern beide ab. Ereignis-Pipelines und das Schreiben in die Buchhaltung kommen mit M5 und M6.
