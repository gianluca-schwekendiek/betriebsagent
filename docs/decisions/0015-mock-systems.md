# 0015 Mock-Systeme

Datum: 28.11.2026 · Status: angenommen · Meilenstein 2

**Kontext:** Pipelines, Tests und Benchmark brauchen reproduzierbare Gegenstellen für ERP, Buchhaltung, CRM und Tickets.

**Entscheidung:**
- Ein FastAPI-Dienst `mocks` (Paket `mock_systems`) mit dem Image der API, aber ohne gegenseitige Importe mit `app`; import-linter prüft das.
- Eigene Rolle und Datenbank `mocks`, Tests in `mocks_test`; ein Schema je System, keine Fremdschlüssel zwischen Systemen.
- Keine Migrationen: `seed-mocks` löscht bei jedem Start die vier Schemas und legt sie in einer Transaktion aus `data/seed/*.csv` neu an. Das geht nur in `mocks` und `mocks_test`.
- Feldnamen sind systemeigen, nicht kanonisch. Beträge sind Strings.
- Zugriff nur im Compose-Netz und mit `X-Mock-Token`.

**Alternativen:** vier getrennte Dienste; eigene Alembic-Historie; Seed-Daten als JSON oder Python.

**Folgen:** Änderungen an Mock-Daten gehen beim nächsten Start verloren. Schreibende Endpunkte der Buchhaltung kommen mit M6.
