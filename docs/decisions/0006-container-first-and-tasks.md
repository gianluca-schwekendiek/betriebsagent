# 0006 Ausführung im Container und Aufgaben-Skript

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** CLAUDE.md erlaubt als Voraussetzung nur Git für Windows und Docker mit Compose; Hilfsskripte müssen ohne Zusatzinstallation laufen.

**Entscheidung:** Lint, Typprüfung, Tests, Migrationen und Lockfiles laufen im Dev-Container: `docker compose run --rm dev <aufgabe>`. Die Aufgaben verteilt `ops/dev/tasks.sh` (POSIX sh im Linux-Container). Die CI ruft dieselben Befehle auf.

**Alternativen:** nativ unter Windows (uv, Python 3.14 und Node nötig, Loop-Problem von psycopg); hybrid (zwei Wege); PowerShell-Skripte (ExecutionPolicy, PS 5.1); Make (unter Windows nicht vorhanden).

**Folgen:** `node_modules` liegt in einem benannten Volume, damit Linux-Binaries und Windows-Host getrennt bleiben. Ein lokales uv ist nur für den Editor optional.
