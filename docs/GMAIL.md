# Gmail-Postfach des Agenten einrichten

Stand: 09.12.2026. „Du“ meint den Projektinhaber. Quelle ist die Google-Doku; Menünamen stehen wie dort auf Englisch. Das Postfach ist die einzige Ausnahme von der Regel „nur Testdaten“ (Entscheidung 0060).

- **Nie in den Chat, ins Repo oder in `.env`:** das Client-Secret und alles, was Google beim Anmelden zurückgibt. Das Secret gibst du verdeckt mit `docker compose run --rm google-key` ein; nur der Dienst `n8n-connect` liest es.
- Die App sieht kein Token. `n8n-connect` tauscht den Code der Anmeldung gegen das Token und legt es als Zugangsart `gmailOAuth2` in n8n ab. n8n schickt es nur an `gmail.googleapis.com` und erneuert es selbst.
- Solange in den Einstellungen das Postfach `gmail` gewählt ist, laufen lokal keine E2E- und Neustart-Tests: Sie würden echte Mails senden (CLAUDE.md). Die Tests prüfen das selbst und brechen vor der ersten Anfrage ab.
- Ungeprüft: die genauen Beschriftungen in der aktuellen Google-Oberfläche. Die Schritte folgen der Google-Doku.

## 1. OAuth-Client bei Google anlegen

Melde dich mit einem Konto deines Workspace an.

1. **Projekt anlegen:** https://console.cloud.google.com/projectcreate. Gib einen Namen ein. Als **Location** wählst du deine Workspace-Organisation, sonst ist „Intern“ später nicht möglich.
2. **Gmail-API einschalten:** https://console.cloud.google.com/apis/enableflow;apiid=gmail.googleapis.com, dann **Enable**.
3. **Zustimmungsbildschirm einrichten:** https://console.developers.google.com/auth/branding
   - Erscheint „Get Started“, gibst du App-Name und Support-Mail ein, wählst als **Audience** die Option **Internal**, trägst eine Kontakt-Mail ein und stimmst der Richtlinie zu. Dann **Create**.
   - Scopes musst du bei „Internal“ laut Doku nicht eintragen.
4. **OAuth-Client anlegen:** https://console.developers.google.com/auth/clients → **Create Client** → **Web application**, als Name etwa „Betriebsagent“.
   - Unter **Authorized redirect URIs** stehen genau diese Adressen, mit Port und ohne Schrägstrich am Ende:
     - `https://<deine Domain>/api/pipelines/oauth/google/callback`
     - `https://localhost:8443/api/pipelines/oauth/google/callback`
   - „Authorized JavaScript origins“ brauchst du nicht.
5. **Client-ID und Client-Secret sichern:** Google zeigt das Secret nur direkt nach dem Anlegen. Speichere beides in deinem Passwort-Manager.
6. **Admin-Konsole prüfen:** https://admin.google.com/ac/owl (Security → Access and data control → API controls). Ist Gmail dort auf „Restricted“ gestellt, setzt du unter **Settings** den Haken bei **Trust internal apps**. Sonst meldet Google beim Verbinden `admin_policy_enforced`.

Eine interne App braucht keine Prüfung durch Google, und ihr Refresh-Token läuft nicht nach 7 Tagen ab.

## 2. Client in die App geben

Lokal im Projektordner, auf dem Server ebenso im Ordner der App:

```powershell
docker compose run --rm google-key
```

Das Werkzeug fragt Client-ID und Client-Secret verdeckt ab und legt beide im Volume `google_secrets` ab. Ein Neustart ist nicht nötig: `n8n-connect` liest sie bei jeder Anmeldung. `docker compose run --rm google-key delete` löscht sie wieder.

## 3. Postfach verbinden

1. Melde dich in der App als Admin an und öffne **Pipelines**.
2. Wähle unter **System anschließen** die Vorlage **Gmail** und klicke **Mit Google verbinden**.
3. Melde dich bei Google mit dem Postfach des Agenten an und erlaube den Zugriff.
4. Google schickt dich zur App zurück. Die Seite schließt den Anschluss ab, legt die Pipelines in n8n an und testet sie. Danach steht dort „Gmail ist verbunden.“

Gelesen werden nur Mails, die ab diesem Zeitpunkt im Posteingang ankommen. Die Anmeldung gilt 10 Minuten und nur für den Admin, der sie gestartet hat.

## 4. Label für Rechnungen

Der Rechnungseingang nimmt aus Gmail nur Mails mit dem Label **Rechnungen** (Einstellung `MAILBOX_INVOICE_LABEL`).

1. Lege in Gmail das Label `Rechnungen` an.
2. Lege einen Filter an, der Mails deiner Lieferanten mit diesem Label versieht, oder setze es von Hand.

Andere Mails mit Anhängen werden nicht als Rechnung gelesen. Für sie schlägt der Agent wie für jede Mail eine Antwort vor, wenn eine nötig ist.

## 5. Postfach umschalten

Unter **Einstellungen → Postfach** wählst du `gmail`. Ab dann gilt:
- Neue Mails kommen in die Seite **Mail** und ins Wissen.
- Der Agent schlägt Antworten vor; gesendet wird erst nach der Freigabe durch `management`.
- Was der Agent dabei nutzen darf, legt die Stufe des Absenders im Reiter **Kontakte** fest (Entscheidung 0063). „Eigene Vorgänge“ gilt nur, wenn Gmail die Absenderprüfung (DMARC) als bestanden meldet.
- Der Rechnungseingang liest Mails mit dem Label.

Zurück auf das Mock-Postfach geht es mit `mock-mail`.

## Trennen und neu verbinden

- **Pipelines → Trennen** nimmt die Pipelines vom Netz und leert die Zugangsart in n8n.
- Den Zugriff im Google-Konto entziehst du zusätzlich unter https://myaccount.google.com/permissions.
- Nach einem neuen Client-Secret, nach `invalid_grant` in den Logs von n8n oder wenn das Postfach nicht mehr liest: neu verbinden wie in Schritt 3.

## Fehlerbilder

| Meldung | Bedeutung | Was tun |
| --- | --- | --- |
| „Erst den OAuth-Client mit google-key eingeben“ | Client fehlt | Schritt 2 |
| `redirect_uri_mismatch` bei Google | Adresse nicht eingetragen | Schritt 1.4, Adresse buchstabengenau |
| `admin_policy_enforced` bei Google | Gmail in der Admin-Konsole eingeschränkt | Schritt 1.6 |
| „Die Anmeldung bei Google wurde abgebrochen.“ | Zugriff nicht erlaubt | Schritt 3 wiederholen |
| „Die Anmeldung ist abgelaufen, schon verwendet oder von einem anderen Konto gestartet.“ | älter als 10 Minuten, doppelt oder anderer Admin | Schritt 3 wiederholen |
| „Google hat kein Refresh-Token geliefert“ | Google gibt es nur bei der ersten Zustimmung | Zugriff unter myaccount.google.com/permissions entfernen, neu verbinden |
| „Testabruf fehlgeschlagen“ | n8n erreicht Gmail nicht mit dem Token | Logs von n8n prüfen, neu verbinden |

## Datenschutz

- Mails dieses Postfachs liegen im Wissen, in Vorgängen und Freigaben, in n8n-Ausführungen 7 Tage und in Backups bis 3 Monate (Entscheidung 0060).
- Auskunft und Löschung je Absender: `export-person --email` und `delete-person --email` (CLAUDE.md), samt Kontakt-Eintrag der Adresse. Die Mails in Gmail selbst löschst du von Hand.
