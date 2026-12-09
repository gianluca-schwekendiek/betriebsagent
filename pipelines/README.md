# Pipelines

Je Programm ein Ordner: `workflows/` (n8n-JSON), `mapping.md` (Feldzuordnung), `testdata/` (Anfragen mit erwarteter Antwort), `README.md` (Steckbrief). `smoke/` prüft nur die Technik. Systeme, die es nur angeschlossen gibt (Zammad), haben `templates/` statt `workflows/` (Entscheidung 0053).

## Vertrag

`POST http://n8n:5678/webhook/<programm>/<read|write>` mit Header `X-Pipeline-Token`, nur im Compose-Netz:

```json
{"object": "contact", "op": "get", "params": {"id": "K-1001"}}
```

| Status | Body | Bedeutung |
| --- | --- | --- |
| 200 | `{"items": [ … ]}` | kanonische Objekte, auch bei `get` und beim Schreiben als Liste |
| 400 | `{"error": "invalid_request"}` | Operation oder Parameter ungültig |
| 404 | `{"error": "not_found"}` | Objekt existiert nicht. Ein 404 ohne diesen Code heißt: Webhook nicht registriert. |
| 502 | `{"error": "upstream_error"}` | Fremdsystem nicht erreichbar oder unerwartete Antwort. Beim Schreiben ist offen, ob die Aktion ausgeführt wurde. |

Ein fehlendes oder falsches Token liefert 401 oder 403, ein Fehler im Workflow selbst 500.

Beim Schreiben beweisen nur diese Fälle, dass nichts geändert wurde: keine Verbindung zu n8n, 401, 403, 400 mit `invalid_request`, 404 mit `not_found` und 404 ohne Fehlercode. Alles andere gilt als unklar.

Ob eine Schreib-Pipeline bereit ist, prüft der Connector mit einer leeren Anfrage (`{}`). Nur 400 mit `invalid_request` heißt „bereit“. Deshalb muss jede Schreib-Pipeline eine leere Anfrage ablehnen, ohne das Fremdsystem aufzurufen. Ein Test prüft das.

Die Prüfung läuft vor jeder Schreibaktion. Im Log von `api` steht deshalb kurz vor dem `200` des eigentlichen Aufrufs eine Zeile des Loggers `httpx2` mit `POST …/webhook/<system>/write "HTTP/1.1 400 Bad Request"`. Das ist kein Fehler; der Connector selbst loggt die Prüfung nicht, und n8n zeigt dafür je Schreibaktion eine zusätzliche Ausführung.

## Kanonische Objekte

Alle haben `source_system`, `external_id` und `synced_at` (UTC, ISO 8601). Beträge und Mengen sind Strings, fehlende Werte `null`.

| Objekt | Felder |
| --- | --- |
| `contact` | `name`, `type` (`customer`, `supplier`), `address` (`street`, `postal_code`, `city`, `country`), `vat_id`, `default_account` |
| `article` | `number`, `name`, `unit`, `price`, `currency`, `stock` |
| `document` | `type`, `number`, `status`, `partner_id`, `partner_vat_id` (USt-IdNr. des Partners, falls das System sie nennt; Entscheidung 0055), `reference`, `date`, `due_date`, `currency`, `net_total`, `tax_total`, `gross_total`, `account`, `file`, `lines` (`position`, `article_number`, `description`, `quantity`, `unit_price`, `tax_rate`) |
| `ticket` | `subject`, `description`, `category`, `urgency` (`low`, `normal`, `high`), `status` (`open`, `in_progress`, `waiting`, `closed`), `contact_id`, `assignee`, `comments` (`author`, `text`, `created_at`) |

| `message` | `status` (`received`, `draft`, `sent`), `sender`, `recipients` (Liste), `cc` (Liste), `subject`, `text`, `created_at`, `thread_id` (Verlauf), `in_reply_to` (beantwortete Nachricht oder `null`), `bulk` (Massenmail, etwa mit `List-Unsubscribe`), `labels` (Labels oder Ordner, sonst leer), `attachments` (`name`, `media_type`, `size`, `sha256`, `content` als Base64 oder `null`) |

`task` und `appointment` haben noch keine Pipeline. `message` ist das siebte Objekt, seit M6 (Entscheidung 0037).

## Regeln

- Keine Modellaufrufe, keine Geschäftsregeln, kein Code-Node. Erlaubt sind nur Formatprüfung und Feldzuordnung.
- IDs müssen `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$` entsprechen, bevor sie in eine URL kommen.
- HTTP-Nodes folgen keinen Weiterleitungen und wiederholen nichts.
- Jira-Workflows enthalten statt der Site den Platzhalter `https://jira-site.invalid`. Der Import ersetzt ihn durch `JIRA_SITE_URL`. Fehlt die Variable oder ist sie leer, importiert er die Workflows nicht und nimmt bereits veröffentlichte offline.
- Einzige Ausnahme vom kanonischen Modell ist `jira/meta` (Entscheidung 0020).
- **Angeschlossene Systeme** (Entscheidung 0053): Ein Admin schließt auf der Seite Pipelines ein System aus einer Vorlage an, zum Beispiel Jira. Der Dienst `n8n-connect` legt dafür Kopien der Workflows dieses Ordners mit eigenen IDs (`Conn…`) und eigenen Zugangsdaten an; die Webhook-Pfade bleiben gleich. Der Import beim Start lässt diese Kopien in Ruhe. Eine neue Vorlage braucht einen Eintrag in `backend/app/connectors/catalog.py`.
- **Quelle ist das Repo.** Jeder `docker compose up` und jeder `docker compose run --rm e2e` vergleicht die Workflows mit n8n, importiert nur abweichende und überschreibt dabei Änderungen aus dem Editor. Was bleiben soll, dort exportieren und hier einchecken.
- Unveränderte Workflows laufen beim Import weiter. Läuft n8n schon, kann ein geänderter Workflow etwa 15 Sekunden lang 404 liefern. Der Importjob wartet das ab.
