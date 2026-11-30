# Stand des Projekts

Stand: 30.11.2026 · Phase 1 · Branch `m3-agent-approvals`

## Meilensteine

| Nr. | Meilenstein | Status | Nachweis |
| --- | --- | --- | --- |
| 1 | Fundament | abgeschlossen; PR #1 gemergt | siehe „Nachweis Meilenstein 1“ |
| 2 | Mock-Systeme und Pipelines | abgeschlossen; PR #2 gemergt | siehe „Nachweis Meilenstein 2“ |
| 3 | Agent-Core und Freigaben | in Umsetzung | – |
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

## Nachweis Meilenstein 2

Abnahmekriterium laut Plan: Der Connector liefert einen Kontakt und legt ein Ticket an. Lokal belegt am 30.11.2026, die Importregeln am 28. und 29.11.2026:

| Prüfung | Befehl | Ergebnis |
| --- | --- | --- |
| Start mit einem Befehl | `docker compose up -d --wait --build` | Exit 0; 5 Dienste sind healthy, 6 Einmal-Jobs sind mit Exit 0 beendet |
| Kontakt lesen | `docker compose exec api python -m app.connectors.cli get-contact --system mock-crm K-1001` | liefert `K-1001` („Musterbau Ahornweg GmbH“) |
| Ticket im Mock anlegen | `docker compose exec api python -m app.connectors.cli create-ticket --system mock-tickets --subject "M2-Abnahme" --confirm` | `T-5104` angelegt, Exit 0 |
| Ticket in Jira lesen | `docker compose exec api python -m app.connectors.cli get-ticket --system jira SCRUM-6` | Exit 0; Nummer, Status, Priorität, leere Beschreibung und fehlende Zuweisung stimmen mit Jira überein |
| Ticket in Jira anlegen | `docker compose exec api python -m app.connectors.cli create-ticket --system jira --subject "M2-Abnahme" --confirm` | `SCRUM-7` angelegt und erneut gelesen (Typ `Task`); direkt danach war für diesen Tag genau eine Ausführung der Schreib-Pipeline gespeichert |
| Lint, Typprüfung, Tests | `docker compose run --rm dev check` | Exit 0; 4 von 4 Contracts eingehalten; mypy strict ohne Befund (84 Dateien); pytest 168 passed; Vitest 4 passed |
| End-to-End | `docker compose run --rm e2e` | 29 passed, ohne Jira |
| Importregeln greifen | temporäre Imports `app -> mock_systems`, `mock_systems -> app` und `app.agent -> app.connectors.interface` | jeweils BROKEN; danach zurückgenommen |
| Jira abschalten | Start mit leerer `JIRA_SITE_URL`, danach wieder normal | leer: alle drei Jira-Pipelines 404, die geprüften Mock- und Smoke-Pipelines aktiv; normal: Jira wieder aktiv, Credential unverändert |
| Jira-Testdaten | drei Anfragen aus `pipelines/jira/testdata` an n8n | dreimal 400 wie erwartet; kein HTTP-Node lief |
| KI-Module in n8n | Liste der aktiven Module in den Einstellungen von n8n | `instance-ai` und `agents` sind nicht aktiv |
| CI auf GitHub | Push von `c86908c` | „Lint, type check, tests, images“ pass (4:31 Min.; pytest 168, Vitest 4, e2e 29 passed), „No AI attribution“ pass; Start auf einem neuen Runner ohne vorhandene Daten |

Mit dem echten Jira nicht getestet: Kommentare, Zuweisungen und Statuswechsel. Die CI testet Jira nicht.

## Offene Punkte

- GitHub Free privat: Branch-Schutz und Pflicht-Checks sind nicht erzwingbar (Entscheidung 0001).
- Prüfung auf bekannte Lücken in Abhängigkeiten (Dependabot, pip-audit oder uv audit) ist noch nicht eingerichtet.
- Jira: Kommentare, Zuweisungen und Statuswechsel sind mit dem echten Jira noch nicht getestet. Typ, Prioritäten und Zielstatus stehen als IDs in den Workflows und müssen nach Änderungen in Jira mit `jira/meta` geprüft werden.
- n8n: Ob die weiter aktiven Module, zum Beispiel `chat-hub` und `workflow-builder`, Modelle aufrufen können, ist nicht geklärt. Aus dem Repo entfernte Workflows bleiben in n8n aktiv; nur die Jira-Workflows gehen bei leerer `JIRA_SITE_URL` offline.
- n8n: Dass `mock-token` für andere Hosts blockiert wird, ist nicht getestet.
- M3: DBOS-Importregel, Freigabe-Muster (neuer Workflow nach Entscheidung), eigene DBOS-System-DB, DBOS-Smoke-Test gegen PG 18 und SQLAlchemy 2.1, Paketwahl Pydantic AI.
- M9: Speicherung und Löschfristen der n8n-Ausführungen, SSRF-Schutz in n8n (Standard: aus), Image-Target ohne Mocks, engere `CONNECT`-Rechte je Datenbank, Größengrenze für Connector-Antworten, HSTS, echte Domain, Geheimnisse auf dem VPS, Backups inklusive Secrets-Volume, Limit je IP bzw. progressiver Delay beim Login, Einrichtungscode für den zweiten Faktor, `FORWARDED_ALLOW_IPS` einschränken.
- Web-UI: Passwortänderung durch den Nutzer selbst (in M1 nur per CLI).

## Entscheidungen

Siehe `docs/decisions/`.
