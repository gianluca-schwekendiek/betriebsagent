# 0007 Lokale Geheimnisse

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Secrets stehen nie im Repo; `.env` wird von Claude nicht gelesen. „Ein Befehl startet alles“ soll schon ab dem frischen Clone gelten.

**Entscheidung:** Der Einmal-Dienst `init-secrets` (`ops/secretgen/init_secrets.py`) erzeugt fehlende Zufallswerte im Docker-Volume `secrets`. Jede Datei gehört nur dem Dienstnutzer, der sie braucht (postgres uid 999, app uid 10001), Modus 0400. Die Dienste lesen sie unter `/run/secrets`.

**Alternativen:** `.env` von Hand aus `.env.example` (manueller Schritt, Klartext im Projektordner).

**Folgen:** `secrets` und `pgdata` gehören zusammen; zurücksetzen nur mit `docker compose --profile tools down -v`. Auf dem VPS (M9) braucht es eine eigene Lösung samt Backup.
