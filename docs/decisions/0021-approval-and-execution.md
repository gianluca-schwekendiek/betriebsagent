# 0021 Freigabe-Ablauf und höchstens einmaliges Schreiben

Datum: 30.11.2026 · Status: angenommen · Meilenstein 3

**Kontext:** Eine Freigabe kann Tage dauern. Ein DBOS-Schritt läuft mindestens einmal und kann nach einem Absturz erneut laufen. Eine Schreibaktion darf trotzdem höchstens einmal gesendet werden.

**Entscheidung:**
- Der Agent-Lauf endet mit dem Vorschlag und wird nie fortgesetzt. Das Schreib-Tool hat `requires_approval=True`, sein Funktionsrumpf wirft immer einen Fehler.
- Während der Wartezeit läuft kein Workflow. Nach dem Ja startet ein Dispatcher einen neuen Workflow ohne weiteren Modellaufruf. Die Datenbank ist die einzige Warteschlange; der Dispatcher prüft sie beim Start, alle 5 Sekunden und nach Aktionen in der Oberfläche.
- Die Entscheidung gilt nur für den angezeigten Vorschlag (Fingerabdruck über Aktion, Version, Zielsystem, Bereich und Werte).
- Vor dem Aufruf werden die Ausführung (`executions`, höchstens eine je Freigabe) und das Ereignis `execution.started` gespeichert. Gibt es die Ausführung schon, wird nie erneut gesendet.
- Direkt vor dieser Reservierung wartet derselbe DBOS-Schritt, bis n8n bereit ist. Nach einem Neustart prüft er n8n deshalb erneut. Datenbankfehler verzögern die Ausführung nur.
- Ergebnisse: `executed`, `not_executed` oder `unknown`. `not_executed` gibt es nur, wenn sicher nichts geschrieben wurde (Entscheidung 0025). Nach einem Datenbankfehler wird nur das Speichern des Ergebnisses wiederholt, etwa 2 Minuten lang.
- Ohne gespeichertes Ergebnis gilt die Ausführung 2 Minuten nach der Reservierung als unklar. Ein Mensch prüft dann das Zielsystem und trägt das Ergebnis ein. Ein späteres Ergebnis wird zusätzlich gespeichert, überschreibt diese Klärung aber nie.
- Alle Fristen richten sich nach der Datenbankzeit. Anfragen gelten 7 Tage, Freigaben sind 60 Minuten lang ausführbar (Entwurfswerte, einstellbar).

**Alternativen:** im selben Workflow tagelang pausieren; den zweiten Workflow direkt nach der Entscheidung starten; DBOS-Enqueue in derselben Transaktion; Idempotenz-Schlüssel im Zielsystem (nicht Teil des Pipeline-Vertrags); automatisch ein zweites Mal schreiben.

**Folgen:**
- Auch ein Absturz kurz vor dem Senden gilt als unklar und muss von einem Menschen geklärt werden.
- In der Messung vom 30.11.2026 antwortete n8n mit 502, das Ticket entstand trotzdem. Ein zweiter Versuch hätte es doppelt angelegt.
- Nach dem Einspielen eines Backups kann die Reservierung eines schon ausgeführten Schreibvorgangs fehlen. Den Ablauf dafür legt M9 fest.
