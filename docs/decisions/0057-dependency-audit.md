# 0057 Prüfung der Abhängigkeiten auf bekannte Lücken

Datum: 09.12.2026 · Status: angenommen · nach Meilenstein 9 · ergänzt 0001 und 0056

**Kontext:** Der Plan verlangt eine automatische Prüfung der fixierten Versionen auf bekannte Lücken; eingerichtet war keine. Dependabot-Alerts waren im Repo aus. Laut GitHub-Doku liest der Abhängigkeitsgraph `package-lock.json` und die Workflows, aber kein `uv.lock`.

**Entscheidung (09.12.2026, per Dialog):**
- Neue Aufgabe `docker compose run --rm --no-deps dev audit`:
  - `uv audit --locked` prüft alle Pakete aus `uv.lock`, auch die Dev-, Benchmark- und Sandbox-Gruppe, gegen OSV. In uv 0.13.10 ist der Befehl eine Vorschau-Funktion; `--preview-features audit-command` schaltet sie bewusst ein.
  - `npm audit --package-lock-only` prüft alle Pakete aus `web/package-lock.json`, Dev-Pakete eingeschlossen, gegen die npm-Registry.
  - Jeder Fund, gleich welcher Stufe, beendet die Aufgabe mit einem Fehler.
- Die CI ruft die Aufgabe bei jedem Push im Job `unit` auf. Ein Fund macht den Push-Lauf rot; das Merge-Skript merged dann nicht.
- Der Workflow `audit.yml` prüft zusätzlich montags um 05:00 UTC und auf Knopfdruck, für neue Meldungen zu unveränderten Paketen. Er reagiert nicht auf Pushes, damit Merge-Skript und `tested` nur Läufe von `ci.yml` sehen.
- Dependabot-Alerts für npm und Actions schaltest du ein oder gibst sie frei; Dependabot-PRs bleiben aus.
- Ausnahmen nur mit Begründung in dieser Notiz: für Python per `[tool.uv.audit] ignore` in `pyproject.toml`. Die Doku von `npm audit` nennt nur eine Schwelle (`--audit-level`), keine Ausnahmeliste; dort hilft nur ein Update oder `overrides`.

**Alternativen:** `pip-audit` (PyPA, Apache-2.0) als neue Dev-Abhängigkeit; nur melden, ohne den Push-Lauf rot zu machen; nur im Push-Lauf, ohne Zeitplan.

**Folgen:**
- Eine neue Meldung zu einem unveränderten Paket blockiert jeden Merge, bis ein Update oder eine begründete Ausnahme kommt.
- Ohne OSV oder npm-Registry scheitert die Prüfung; dann den Lauf neu starten.
- Nicht geprüft werden die Basis-Images (python, node, n8n, postgres, caddy, restic) mit ihren Systempaketen und die Pakete im n8n-Image.
- Der Zeitplan meldet Fehlschläge laut GitHub-Doku der Person, die ihn zuletzt geändert hat.
- Die Vorschau-Funktion kann sich mit einem Update von uv ändern; das zeigt dann die CI.

**Korrektur (09.12.2026, nach dem Einschalten der Alerts):** Der Abhängigkeitsgraph liest auch `uv.lock`. GitHub baut ihn dafür in einem eigenen Lauf („Graph Update: uv in /.“). Die SBOM des Repos enthält 106 Pakete aus PyPI, 312 aus npm und `actions/checkout` mit seinem SHA. Die Dependabot-Alerts gelten damit auch für die Python-Pakete. Ungeprüft: ob ein Alert auf einen per SHA fixierten Stand einer Action anspringt.

**Nachtrag (13.12.2026):** Seit dem Nachtrag in 0056 gibt es den Job `unit` nicht mehr. Die Prüfung läuft im Job `stack` direkt nach dem Bau der Images; ein Fund macht den Push-Lauf weiter rot.

**Nachtrag (13.12.2026, per Dialog, Variante V1): Prüfung der Images mit Grype**
- `ops/ci/scan-images.sh` prüft die eigenen Images `api`, `mocks`, `sandbox`, `mail-bridge` und `caddy` mit Grype 0.122.1 (Apache-2.0), als Container per Digest fixiert. Es läuft im Job `stack` nach dem Bau und wöchentlich in `audit.yml`.
- **Sperre:** behebbare Funde der Stufe hoch oder kritisch (`--only-fixed`). `caddy` meldet nur, bis ein Caddy-Release die Go-Module im Programm aktualisiert.
- **Fremde Images:** postgres, n8n und restic prüft der wöchentliche Lauf nur als Bericht; ein Fund dort soll keinen Merge sperren.
- **Ausgabe:** nur Zahlen je Stufe. Die einzelnen Funde zeigt derselbe Aufruf lokal.
- Für einen sauberen Stand wurden das Python-Basis-Image auf 3.14.11 gehoben und im Caddy-Image die Alpine-Pakete beim Bau aktualisiert (`apk upgrade`).
- **Alternativen:** Trivy (im März 2026 waren Action-Tags und ein Release kompromittiert, [GitHub-Advisory](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23)); Docker Scout (braucht ein Konto und ein Token in der CI).

**Nachtrag (17.12.2026, per Dialog): Updates beim Bau**
- Die Debian-Pakete des Python-Basis-Images bekommen beim Bau ihre Sicherheitsupdates (`apt-get upgrade` in der gemeinsamen Stufe `python`), wie die Alpine-Pakete im Caddy-Image. Darauf bauen `api`, `mocks`, `mail-bridge`, `sandbox` und `dev` auf.
- Die CI baut ohne Cache und holt neue Updates deshalb bei jedem Lauf. Lokal bleibt die Stufe im Cache; neue Updates kommen dort erst mit `docker compose build --no-cache`.
- Der AWS-Helfer im Image von `api` wird aus dem Quelltext gebaut (Nachtrag in 0045).
- **Alternativen:** auf einen neuen Digest des Basis-Images warten (der Zeitpunkt liegt bei Docker Hub); Paketversionen festschreiben (bricht, sobald Debian nachliefert).
