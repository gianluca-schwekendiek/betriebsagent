# 0014 n8n ab Meilenstein 2

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Der Plan ordnet n8n mit seinen Pipelines Meilenstein 2 zu.

**Entscheidung:** Der n8n-Container kommt erst in M2. M1 legt die Datenbank-Initialisierung idempotent an (`db-bootstrap`, `ops/postgres/bootstrap.sql`), sodass M2 Rolle und Datenbank für n8n ohne Umbau ergänzt.

**Alternativen:** n8n-Container schon in M1, noch ohne Pipelines.

**Folgen:** Für M2 vorgemerkt: eigene Datenbank und Rolle, Task-Runner als Sidecar (`n8nio/runners` in gleicher Version), Subdomain statt Unterpfad, `N8N_WEBHOOK_URL` statt `WEBHOOK_URL`.

Ergänzt durch 0018: Der Task-Runner-Sidecar entfällt, solange kein Code-Node erlaubt ist.
