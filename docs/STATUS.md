# Stand des Projekts

Stand: 28.11.2026 · Phase 1 · Branch `m2-mocks-pipelines`

## Meilensteine

| Nr. | Meilenstein | Status | Nachweis |
| --- | --- | --- | --- |
| 1 | Fundament | abgeschlossen; PR #1 gemergt | siehe „Nachweis Meilenstein 1“ |
| 2 | Mock-Systeme und Pipelines | in Arbeit (Design freigegeben) | – |
| 3 | Agent-Core und Freigaben | offen | – |
| 4 | Wissen | offen | – |
| 5 | Ticket-Triage | offen | – |
| 6 | Eingangsrechnungen | offen | – |
| 7 | Telefon | offen | – |
| 8 | Dashboard und Benchmark | offen | – |
| 9 | Betrieb | offen | – |

## Nachweis Meilenstein 1

Abnahmekriterium laut Plan: Ein Befehl startet alles, die Anmeldung funktioniert. Lokal belegt am 28.11.2026:

| Prüfung | Befehl | Ergebnis |
| --- | --- | --- |
| Start mit einem Befehl | `docker compose up -d --wait --build` | `postgres`, `api` und `caddy` sind healthy; `init-secrets`, `db-bootstrap`, `migrate` und `seed-test-users` sind mit Exit 0 beendet |
| Anmeldung über Caddy (HTTPS) | `docker compose run --rm e2e` | 2 passed: Web-UI mit SPA-Fallback und CSP; Login, TOTP-Einrichtung, Sitzung mit Rolle, Abmeldung, Wiederherstellungscode einmalig |
| Lint, Typprüfung, Tests | `docker compose run --rm dev check` | ruff ohne Befund; import-linter 2 von 2 Contracts eingehalten; Attributions-Selbsttest bestanden; oxlint 0 Warnungen, 0 Fehler; mypy strict ohne Befund (55 Dateien); `tsc -b` ohne Fehler; pytest 30 passed (inkl. `alembic check`); Vitest 4 passed |
| Grenzregel greift | temporärer Import `app.api.state -> app.auth.service`, dann `docker compose run --rm dev lint` | Contract „Cross-module imports only via <module>.interface“ BROKEN; danach zurückgenommen |
| commit-msg-Hook | `git hook run commit-msg` mit Attribution bzw. ohne | Exit 1 bzw. Exit 0 |

| CI auf GitHub | Push und PR #1 | „Lint, type check, tests, images“ pass (2:24 Min.), „No AI attribution“ pass für Push und PR |

## Offene Punkte

- GitHub Free privat: Branch-Schutz und Pflicht-Checks sind nicht erzwingbar (Entscheidung 0001).
- Prüfung auf bekannte Lücken in Abhängigkeiten (Dependabot, pip-audit oder uv audit) ist noch nicht eingerichtet.
- M2: n8n mit eigener Datenbank und eigenem Runner-Sidecar; Subdomain statt Unterpfad.
- M3: DBOS-Importregel, Freigabe-Muster (neuer Workflow nach Entscheidung), eigene DBOS-System-DB, DBOS-Smoke-Test gegen PG 18 und SQLAlchemy 2.1, Paketwahl Pydantic AI.
- M9: HSTS, echte Domain, Geheimnisse auf dem VPS, Backups inklusive Secrets-Volume, Limit je IP bzw. progressiver Delay beim Login, Einrichtungscode für den zweiten Faktor, `FORWARDED_ALLOW_IPS` einschränken.
- Web-UI: Passwortänderung durch den Nutzer selbst (in M1 nur per CLI).

## Entscheidungen

Siehe `docs/decisions/`.
