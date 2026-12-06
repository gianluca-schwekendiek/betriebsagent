# Betriebs-Agent

KI-Agent, der betriebswirtschaftliche Abläufe mit menschlicher Freigabe erledigt. Phase 1 ist ein Prototyp mit Testdaten; Plan und Stand stehen in `docs/PLAN.md` und `docs/STATUS.md`, die Arbeitsregeln in `CLAUDE.md`.

Der Name „Betriebs-Agent“ gilt für alles, was Menschen sehen. Technische Namen heißen weiter `business-agent` oder `business_agent`: Compose-Projekt, Volumes, Datenbanken, Images, Pfade und Dienste auf dem Server. So bleiben bestehende Daten und Backups erreichbar (Entscheidung 0051).

## Voraussetzungen

- Git für Windows
- Docker mit Compose (Docker Desktop)

Weitere Werkzeuge sind nicht nötig: Lint, Tests und Builds laufen in Containern.

## Schnellstart (PowerShell)

```powershell
git config core.hooksPath .githooks
docker compose up -d --wait --build
```

Danach läuft die Web-Oberfläche unter https://localhost:8443. Die Zugangsdaten der drei Testnutzer zeigt:

```powershell
docker compose run --rm dev test-logins
```

Beim ersten Login richtest du den zweiten Faktor mit einer Authenticator-App ein (TOTP). Dafür fragt die Seite nach dem Einrichtungscode; bei den Testnutzern ist es ihr Passwort.

## Testanfrage und Freigabe

Melde dich mit einem Testnutzer aus dem Bereich Support an, der Mitarbeiter ist oder zur Leitung gehört. Gib nur Testdaten ein:

1. Stelle unter **Vorgänge** eine Testanfrage. Endet sie mit einem Fragezeichen, antwortet das Testmodell. Sonst schlägt es ein Ticket vor.
2. Prüfe den Vorschlag unter **Freigaben** und gib ihn frei, ändere ihn oder lehne ihn ab.
3. Erst nach der Freigabe wird das Ticket angelegt, und zwar nur im Mock-Ticketsystem. Alle Schritte stehen im Verlauf des Vorgangs.

Ist ein Ergebnis unklar, wird nicht noch einmal geschrieben. Dann prüft ein Mensch das Zielsystem und trägt das Ergebnis bei der Freigabe ein.

Standardmäßig antwortet ein fest programmiertes Testmodell, und es werden keine Daten an AWS gesendet. Den Test mit Claude über AWS Bedrock beschreibt `docs/BEDROCK.md`, den Betrieb auf dem Server mit Deploy, Backup und Überwachung `docs/OPERATIONS.md`.

## Wissensdatenbank

Die fiktiven Beispieldokumente liegen in `data/knowledge`. Welche Rolle sie lesen darf, steht in `data/knowledge/zugriff.json`; eine Datei ohne Eintrag wird nicht eingelesen. Dazu kommt die Ticket-Historie des Mock-Ticketsystems.

- `api` gleicht die Quellen alle fünf Minuten ab. Geänderte, gelöschte und nicht mehr freigegebene Dokumente sind danach aktuell.
- Stellst du im Testformular eine Frage, die mit `?` endet, sucht der Agent im Wissen mit deinen Rechten und nennt seine Quellen ([Q1] usw.). Die Vorgangsseite listet sie auf.
- Sofort abgleichen und ohne Modell suchen: `docker compose exec api python -m app.knowledge.cli sync` · `… sync --source tickets` · `… search "Toner" --role employee --area support`.

## Lokale Zertifizierungsstelle vertrauen (optional)

Caddy stellt für `localhost` ein Zertifikat seiner eigenen CA aus. Damit der Browser nicht warnt, vertraust du dieser CA im Benutzer-Speicher (ohne Adminrechte):

```powershell
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$env:TEMP\business-agent-root.crt"
Import-Certificate -FilePath "$env:TEMP\business-agent-root.crt" -CertStoreLocation Cert:\CurrentUser\Root
```

Firefox nutzt einen eigenen Zertifikatsspeicher; dort die Ausnahme im Browser bestätigen.

## Weitere Befehle

Siehe Abschnitt „Befehle“ in `CLAUDE.md`.
