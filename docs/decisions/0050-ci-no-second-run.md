# 0050 CI: kein zweiter Testlauf nach dem Merge

Datum: 06.12.2026 · Status: angenommen · nach Meilenstein 9 · ergänzt 0001 und 0042

**Kontext:** Der Job „Lint, type check, tests, images“ läuft für jeden Push, also für den Branch und nach dem Merge noch einmal auf `main`, meist für genau dieselben Dateien (je 18 bis 23 Minuten). Du willst nichts doppelt testen.

**Entscheidung (06.12.2026, per Dialog):**
- Auf `main` prüft ein vorgeschalteter Job „Already tested on the branch“: Hat der Merge-Commit genau die Dateien seines zweiten Elternteils (gleicher Tree), und hat dieser Branch-Commit einen grünen CI-Lauf aus einem Push? Dann entfällt der Testjob, und die arm64-Images bauen sofort.
- Hat sich `main` seit dem Branch bewegt, war der Branch-Lauf nicht grün, oder ist der Push kein Merge, läuft alles wie bisher.
- Die doppelte Prüfung auf KI-Attribution (Push- und PR-Lauf) bleibt; sie dauert Sekunden.

**Alternativen:** Tests nur für Pull Requests statt für jeden Branch-Push (nach dem Merge weiter doppelt); alles so lassen.

**Folgen:**
- Gemergt wird nur nach einem grünen Push-Lauf des Branches; das prüft auch das Merge-Skript.
- Ein Fehler, der nur auf `main` aufträte, obwohl die Dateien gleich sind, etwa durch einen zufällig scheiternden Test, fällt erst beim nächsten Lauf auf.

**Nachtrag (09.12.2026):** Seit 0059 ist die Prüfung kein eigener Job mehr, sondern ein Teil des Schritts „Test selection“ im Job `checks`.
