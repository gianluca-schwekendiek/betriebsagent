# 0007 Lokale Geheimnisse

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Secrets stehen nie im Repo; `.env` wird von Claude nicht gelesen. „Ein Befehl startet alles“ soll schon ab dem frischen Clone gelten.

**Entscheidung:** Der Einmal-Dienst `init-secrets` (`ops/secretgen/init_secrets.py`) erzeugt fehlende Zufallswerte im Docker-Volume `secrets`. Jede Datei gehört nur dem Dienstnutzer, der sie braucht (postgres uid 999, app uid 10001), Modus 0400. Die Dienste lesen sie unter `/run/secrets`.

**Alternativen:** `.env` von Hand aus `.env.example` (manueller Schritt, Klartext im Projektordner).

**Folgen:** `secrets` und `pgdata` gehören zusammen; zurücksetzen nur mit `docker compose --profile tools down -v`. Auf dem VPS (M9) braucht es eine eigene Lösung samt Backup.

**Nachtrag (13.12.2026, per Dialog): eigene Geheimnisse für die Mock-Systeme**
- `mocks` und `seed-mocks` laufen als eigener Nutzer `mocks` (uid 10002) und binden nur das Volume `mocks_secrets` ein. Es enthält `mocks_db_password` und `mocks_api_token`, je Modus 0400.
- `init-secrets` kopiert die beiden Werte bei jedem Start aus `secrets`; `secrets` bleibt die Quelle. `db-bootstrap` und `n8n-import` lesen sie weiter dort.
- Bestehende Installationen stellt der nächste Start ohne Handgriff um, mit denselben Werten.
- Nach einer Wiederherstellung gleicht `init-secrets` die Kopien an das eingespielte `secrets` an. `mocks_secrets` gehört deshalb nicht ins Backup, und alte Backups passen weiter.
- **Alternativen:**
  - die beiden Werte nur noch in `mocks_secrets`: `db-bootstrap` und `n8n-import` müssten es zusätzlich einbinden, und Backups von vorher enthielten es nicht
  - nur eine eigene Nutzer-ID mit passenden Dateirechten im gemeinsamen Volume: weniger Umbau, aber `mocks` sähe weiter alle Namen, und ein falscher Modus gäbe wieder alles frei

**Nachtrag (13.12.2026, per Dialog, Variante V1): internes Netz `backend`**
- `postgres` und `mocks` hängen nur im neuen Netz `backend` mit `internal: true` und erreichen das Internet nicht. Alle Dienste, die sie brauchen, hängen zusätzlich dort: `api`, `n8n`, `n8n-connect`, die Einmal-Dienste beim Start, `dev`, `benchmark`, `backup-dump` und die Dienste der Wiederherstellung, die die Datenbank schreiben.
- Laut Docker-Doku erreicht ein Dienst in einem internen und einem normalen Netz das Internet weiter über das normale ([Docker-Doku](https://docs.docker.com/compose/how-tos/networking/)).
- `caddy` ist auf dem Server nicht in `backend` (`networks: !override` in `compose.prod.yml`); es erreicht `api` weiter nur über `default` mit seiner festen Adresse. Lokal und in der CI hängt es zusätzlich dort, weil `e2e` in seinem Netz läuft und Datenbank und Mocks direkt prüft.
- **Prüfungen in der CI:** `mocks` erreicht das Internet nicht; mit `compose.prod.yml` löst Caddys Netz `postgres` und `mocks` nicht auf.
- **Alternativen:**
  - V2: feine Netze je Paar (Datenbank, Mocks, Rand, Ausgang). Stärkste Trennung, aber `e2e` müsste aus Caddys Netz heraus, mit neuer Adressierung in allen Tests.
  - V3: ein Netz, dazu `pg_hba` je Rolle und Quelle. Wenig Aufwand, schwächste Trennung.
- **Folge:** Lokal und in der CI ist Caddy breiter angebunden als auf dem Server.
