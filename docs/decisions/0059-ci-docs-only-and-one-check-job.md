# 0059 CI: ein Prüfjob, keine Tests bei reiner Doku

Datum: 09.12.2026 · Status: angenommen · nach Meilenstein 9 · ändert 0050, ergänzt 0056 und 0058

**Kontext:** Das Guthaben für Actions war am 09.12.2026 aufgebraucht (0058). GitHub rechnet jeden Job auf volle Minuten auf: Die Abrechnung je Tag gleicht der Summe der aufgerundeten Jobzeiten. Die Jobs „No AI attribution“ (rund 8 Sekunden) und „Already tested on the branch“ kosteten deshalb je eine Minute. PRs, die nur Doku änderten (#26, #33, #37), liefen durch die ganze Testsuite, je rund 34 Minuten.

**Entscheidung (09.12.2026, per Dialog, Variante D2):**
- Ein Job `checks` („No AI attribution, test selection“) übernimmt die Prüfung auf KI-Attribution, die Prüfung auf Geheimnis-Dateien und den Schritt „Test selection“. Der Job `tested` aus 0050 entfällt; seine Prüfung ist jetzt ein Teil dieses Schritts.
- Die Tests (`unit`, `stack`) entfallen bei einem Push, wenn
  - auf `main` der Merge-Commit dieselben Dateien hat wie ein Branch-Commit mit grünem Push-Lauf (wie 0050), oder
  - auf `main` gegenüber dem ersten Elternteil nur Doku geändert ist und dieser Elternteil einen grünen Push-Lauf hat, oder
  - auf einem Branch seit dem gemeinsamen Stand mit `main` nur Doku geändert ist, über alle Commits des Branches, nicht nur die des Pushes.
- Doku heißt: Dateien unter `docs/` und Markdown-Dateien im Wurzelordner (`ops/git/docs-only.sh`, mit Selbsttest `ops/git/test-docs-only.sh` in der CI und in `dev lint`). Andere Markdown-Dateien zählen als Code, weil Unit-Tests `pipelines/*/README.md` prüfen. Umbenennungen zählen als Löschen und Anlegen (`--no-renames`).
- `unit` und `stack` starten erst nach `checks`. Schlägt `checks` fehl, laufen sie nicht.
- `images` baut auf `main`, wenn beide Testjobs grün sind oder die Tests entfallen durften.

**Alternativen:**
- D1: die Doku-Regel nur im Job `attribution`; `tested` bliebe ein eigener Job (eine Minute mehr je Lauf auf `main`).
- Doku nur mit dem nächsten Code-PR mergen, ohne Regel in der CI.

**Folgen:**
- Ein PR nur mit Doku kostet etwa 1 Minute im Push-Lauf statt rund 35.
- Jeder Lauf auf `main` hat einen Job weniger.
- Die Tests beginnen rund 20 Sekunden später, weil sie auf `checks` warten.
- Doku-PRs überspringen auch die Prüfung der Abhängigkeiten; neue Meldungen findet der Lauf am Montag (0057).
- Ein Dateiname mit Umlaut steht in der Ausgabe von git in Anführungszeichen und zählt deshalb als Code; dann laufen die Tests.
