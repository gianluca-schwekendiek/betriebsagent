# mail-bridge

Der Mail-Adapter zwischen n8n und Postfächern über IMAP und SMTP (Entscheidung 0061). Er ist nur im Compose-Netz `mail` unter `http://mail-bridge:8300` erreichbar, und nur n8n spricht mit ihm.

- Jede Anfrage bringt Adresse und Passwort des Postfachs als Basic Auth mit; sie leben nur so lange wie die Anfrage. Gespeichert wird nichts.
- Server: nur die festen Hosts von GMX, WEB.DE, IONOS und STRATO (`mail_bridge/providers.py`), mit TLS und geprüftem Zertifikat. GreenMail nur, wenn `MAIL_BRIDGE_TEST_SERVER` gesetzt ist (lokal und in der CI, nie auf dem Server).
- Log: je Anfrage Operation, Anbieter, Status, Zahl der Mails und Dauer. Keine Adresse, kein Header, kein Inhalt; Fehlertexte der Server werden zu festen Codes.

| Endpunkt | Zweck |
| --- | --- |
| `GET /<Anbieter>/messages?after=&limit=&since=&folder=` | Mails aus INBOX und dem Rechnungsordner ab Lesezeiger und Anschluss, die ältesten zuerst, ohne Inhalt der Anhänge |
| `GET /<Anbieter>/messages/<id>?folder=` | eine Mail mit Anhängen bis 5 MB; die ID `0-i-0-0` prüft nur die Anmeldung bei IMAP und SMTP und antwortet 404 |
| `POST /<Anbieter>/send?folder=` | senden per SMTP, Kopie in „Gesendet“ |
| `POST /<Anbieter>/drafts?folder=` | Entwurf in „Entwürfe“ |
| `GET /health` | läuft |

Antworten: `{"items": […]}` oder `{"error": "<code>"}` mit 400, 401, 404 oder 502. Die Vorlage `pipelines/imap` reicht sie an die App weiter; dort stehen auch IDs, Ordner und Grenzen.
