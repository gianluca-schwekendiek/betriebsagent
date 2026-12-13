# 0056 CI: Tests in zwei parallelen Jobs

Datum: 09.12.2026 · Status: angenommen · nach Meilenstein 9 · ergänzt 0001 und 0050

**Kontext:** Der Job „Lint, type check, tests, images“ brauchte im Push-Lauf 48159939260 (PR #50) 33:13 Minuten, die Grenze liegt bei 45. Schrittzeiten: Build 2:32, `dev check` 9:37 (pytest 7:53), Start des Stacks 3:49 (davon 1:57 für den Pull von `n8nio/n8n`), E2E 11:25, Neustart-, Wissens-, Wiederherstellungs-Test und Serverkonfiguration zusammen 5:23. Private Repos laufen auf Runnern mit 2 vCPU; GitHub Free enthält 12 USD Guthaben für Actions (etwa 2.000 Linux-Minuten).

**Entscheidung (09.12.2026, per Dialog):**
- Zwei Jobs laufen parallel. `unit` („Lint, type check, unit and integration tests“) baut nur das Dev- und das api-Image und ruft `dev check`; er braucht nur Postgres und kein gVisor. `stack` („Stack, end-to-end and acceptance tests“) enthält alle übrigen Schritte unverändert.
- In `stack` laden `docker compose pull --ignore-buildable` die fremden Images, während die eigenen gebaut werden.
- `images` baut nur, wenn beide Jobs grün sind oder `tested` gilt (0050).
- Geschätzt: etwa 21 bis 22 Minuten bis zum Ergebnis statt 33, bei etwa gleich vielen Runner-Minuten je Lauf.

**Alternativen:**
- Drei Jobs (E2E und Abnahmetests getrennt): etwa 16 Minuten, aber etwa 17 % mehr Runner-Minuten.
- Nur den Pull vorziehen: etwa 31 Minuten.

**Folgen:**
- Jeder Job baut seine Images selbst; scheitert einer, läuft der andere zu Ende, gebaut wird dann nichts.
- Das Merge-Skript wartet weiter auf den ganzen Push-Lauf; `tested` prüft weiter den Lauf, nicht einzelne Jobs.
- Am längsten dauern danach `test_crash_recovery.py` (4:14) und das Anschließen von Systemen in den E2E-Tests, weil `n8n-connect` je Schritt die n8n-CLI startet. Beides wäre eine eigene Entscheidung.

**Nachtrag (09.12.2026):** Beide Jobs laufen seit 0058 auf arm64. Seit 0059 hängen sie am Job `checks` statt an `tested`.

**Nachtrag (13.12.2026, per Dialog): nur noch `stack`**
- Der Job `unit` entfällt. Lint, Typprüfung, Unit- und Integrationstests laufen vor jedem Push lokal mit `docker compose run --rm dev check`, bei angehaltenem Stack. Die CI wiederholt sie nicht.
- `stack` bleibt der einzige Testjob: End-to-End und Abnahmetests mit gVisor auf arm64, wie auf dem Server. Diese Tests laufen lokal nicht noch einmal vollständig, nur einzelne Dateien, die eine Änderung betrifft.
- **Grund:** Jede Prüfung läuft genau einmal. Der Job `unit` kostete etwa 12 von 36 Minuten je Lauf.
- **Alternative:** auch End-to-End nur lokal und in der CI nur Bau, gVisor-Selbsttest und Server-Konfiguration. Etwa 0,05 statt 0,14 USD je PR, aber End-to-End liefe dann nie mit gVisor; die Rechnungstests nutzen die Sandbox.
- **Folge:** Ein grüner Push-Lauf belegt den lokalen Check nicht. Der Bericht jedes PRs nennt deshalb den Befehl und sein Ergebnis.
