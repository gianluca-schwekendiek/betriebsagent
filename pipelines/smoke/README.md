# Smoke-Pipeline

Prüft die Kette Import, Credential, Publish und Header-Auth. Kein Fremdsystem, keine Daten.

- `POST http://n8n:5678/webhook/smoke/echo` mit Header `X-Pipeline-Token`
- Antwort: `{"ok": true, "echo": <Request-Body>}`
- Nur im Compose-Netz erreichbar; über Caddy gesperrt.
