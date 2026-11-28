# Business-Agent

KI-Agent, der betriebswirtschaftliche Abläufe mit menschlicher Freigabe erledigt. Phase 1 ist ein Prototyp mit Testdaten; Plan und Stand stehen in `docs/PLAN.md` und `docs/STATUS.md`, die Arbeitsregeln in `CLAUDE.md`.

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

Beim ersten Login richtest du den zweiten Faktor mit einer Authenticator-App ein (TOTP).

## Lokale Zertifizierungsstelle vertrauen (optional)

Caddy stellt für `localhost` ein Zertifikat seiner eigenen CA aus. Damit der Browser nicht warnt, vertraust du dieser CA im Benutzer-Speicher (ohne Adminrechte):

```powershell
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$env:TEMP\business-agent-root.crt"
Import-Certificate -FilePath "$env:TEMP\business-agent-root.crt" -CertStoreLocation Cert:\CurrentUser\Root
```

Firefox nutzt einen eigenen Zertifikatsspeicher; dort die Ausnahme im Browser bestätigen.

## Weitere Befehle

Siehe Abschnitt „Befehle“ in `CLAUDE.md`.
