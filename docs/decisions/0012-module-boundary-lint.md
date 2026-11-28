# 0012 Lint der Modulgrenzen

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** CLAUDE.md verlangt einen Lint-Schritt, der Importe über Modulgrenzen nur über `interface.py` zulässt.

**Entscheidung:** import-linter 2.17 mit zwei Contracts in `pyproject.toml`: `protected` für die zehn Module (erlaubt ist nur `app.** -> app.*.interface`) und `forbidden` für `app.core`. Importe unter `TYPE_CHECKING` werden mitgeprüft. Läuft in `docker compose run --rm dev lint`.

**Alternativen:** Tach (Beta, mehr Abhängigkeiten); eigenes grimp-Skript; Ruff TID251 (kann „nur interface“ nicht ausdrücken).

**Folgen:** Tests unter `backend/tests` werden nicht geprüft und dürfen Interna importieren. Dynamische Importe (`importlib`) erkennt der Lint nicht. Deny-Regeln in `.claude/settings.json` sind keine Sicherheitsgrenze; maßgeblich bleiben Hook und CI.
