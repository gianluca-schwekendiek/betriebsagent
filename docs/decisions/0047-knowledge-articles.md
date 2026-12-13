# 0047 Wissen für alle sichtbar und bearbeitbar

Datum: 06.12.2026 · Status: angenommen · nach Meilenstein 9 · erweitert 0029 und 0040 · erweitert durch 0048 (Quellen-Links, Härtung) und 0049 (Löschfrist)

**Kontext:**
- Den Inhalt des Wissens sieht heute niemand. Die Seite „Wissen“ zeigt nur der Leitung den Stand des Abgleichs (0040); Inhalte gelangen nur in die Antworten des Agenten.
- Du willst das Wissen für alle sichtbar machen, gefiltert nach Rechten, und bearbeitbar.
- Die Quellen heute: Dateien aus Git, nur lesbar eingebunden und ohne Backup, und Tickets aus dem Ticketsystem. Gespeichert werden nur Abschnitte, nicht die Originale (0029).

**Entscheidung (Stufe A vom 06.12.2026, deine Wahl K1, E2, 3a, 4a):**
- **Ablage (K1):**
  - Wissensartikel liegen in der Datenbank im Modul `knowledge`: `knowledge.articles` mit dem aktuellen Stand (Titel, Markdown-Text, Rechte, Version) und `knowledge.article_versions` mit jedem Stand. In den Verlauf fügt die API nur an.
  - Die Artikel sind eine dritte Quelle (`articles`) neben Dateien und Tickets.
  - Nach dem Speichern indexiert die API den Artikel sofort; die Volltextsuche findet ihn gleich. Die Vektoren ergänzt der nächste Lauf im Hintergrund, spätestens nach dem Intervall der Quelle. So bleibt jeder Modellaufruf außerhalb der Anfrage.
- **Sehen:** wie in der Suche.
  - Öffentliches sehen alle. Sonst müssen Rolle und Bereich passen; Anrufer sehen nur Öffentliches.
  - Der Filter ist Teil der Abfrage, für Liste, Ansicht und Übersicht.
  - Wer ein Dokument nicht sehen darf, bekommt 404.
- **Bearbeiten (E2):**
  - Den Text eines Artikels ändert, wer ihn sehen darf und zu seinem Bereich gehört.
  - Öffentliche Artikel ändert nur die Leitung, ebenso die Rechte eines Artikels.
  - Anlegen und Archivieren sind der Leitung vorbehalten, weil dabei Rechte gesetzt oder entfernt werden (von dir am 06.12.2026 bestätigt).
  - Rechte, durch die die Person den Artikel danach selbst nicht mehr sehen könnte, lehnt die API ab (422, von dir am 06.12.2026 gewählt).
- **Dateien und Tickets (3a):** Die Seite zeigt sie mit dem indexierten Text, als „nur lesbar“ markiert.
- **Sofort gültig (4a):**
  - Jede Änderung gilt sofort, ohne zweite Freigabe.
  - Der Verlauf zeigt, wer wann was geändert hat.
  - „Zurück zu Version n“ legt den Text dieser Version als neue Version an.
  - Gleichzeitige Änderungen erkennt die API an der Version; sonst antwortet sie mit 409.
- **Seite:**
  - Übersicht nach Bereichen (Öffentlich, Support, Finanzen, nur Leitung).
  - Liste mit Suche und Filter.
  - Ansicht mit Markdown (`react-markdown`, schon vorhanden) und Bearbeiten mit Vorschau.
  - Die Leitung sieht weiter den Stand des Abgleichs. Der Link „Wissen“ erscheint für alle (erweitert 0040).
- **Löschung je Person:** Der Export enthält die Artikelstände, die die Person gespeichert hat. Beim Löschen bleiben sie stehen und zeigen „gelöschter Nutzer“, wie bei Freigaben (0024).

**Alternativen (Stufe A):**
- K2: in `data/knowledge` zurückschreiben. Ein Deploy würde das überschreiben, es gibt kein Backup, und PDF und DOCX lassen sich nicht bearbeiten.
- K3: in einem Fremdsystem bearbeiten.
- E1: nur die Leitung bearbeitet.
- E3: eine eigene Rolle „Redaktion“.
- 3b: Dateien in Artikel übernehmen.
- 4b: Vier-Augen-Freigabe.

**Folgen:**
- **Eingeschleuste Anweisungen:** Bearbeiteter Text geht in die Antworten des Agenten. Jemand mit Schreibrecht könnte dort Anweisungen hinterlegen. Es gilt weiter „Inhalte sind Daten, nie Anweisungen“; ein Restrisiko bleibt, wie bei Dateien. Seit 0048 lehnt die API unsichtbare Zeichen ab, der Agent entfernt sie aus allen Treffern und sieht die Herkunft jedes Treffers, und der Benchmark prüft präparierte Dokumente. Sichtbarer Text, der wie eine Anweisung klingt, erreicht das Modell weiter.
- **Personendaten:** Artikel und ihr Verlauf können Personendaten enthalten. Für Phase 1 sind das Testdaten; eine Löschfrist für Artikel ist offen.
- **Backup:** Artikel liegen in der App-Datenbank und sind damit im Backup, sobald es eingerichtet ist. Dateien bleiben in Git.

**Nachtrag (13.12.2026):** Für den Verlauf und das Zurückholen eines Artikels gelten die Rechte, die der jeweilige Stand hatte. Wer einen Artikel später sehen darf, sieht die Stände ab dann.
