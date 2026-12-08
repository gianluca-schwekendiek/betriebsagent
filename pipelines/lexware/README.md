# lexware

Lexware Office als Buchhaltung (Entscheidung 0055): Eingangsrechnungen buchen, Belege lesen und suchen, Lieferanten finden. Es gibt Lexware nur angeschlossen: Die Vorlagen liegen unter `templates`, ein Admin schließt sie auf der Seite **Pipelines** an. In den Einstellungen wird es dann unter **Buchhaltung** wählbar.

| Pipeline | Objekt und Operation | Parameter | Aufrufe bei Lexware |
| --- | --- | --- | --- |
| `lexware/read` | `document.get` | `id` (UUID des Belegs) | `GET /v1/vouchers/<id>` |
| `lexware/read` | `document.search` | `number` (Belegnummer, 1 bis 50 Zeichen) | `GET /v1/voucherlist?voucherType=purchaseinvoice&voucherStatus=any&voucherNumber=…` |
| `lexware/read` | `contact.search` | `query` (USt-IdNr., Teil des Namens oder Lieferantennummer), optional `limit` | `GET /v1/contacts?vendor=true&size=250`, dann Auswahl der passenden |
| `lexware/write` | `document.create` | Buchung wie bei mock-accounting | `POST /v1/vouchers`, dann `POST /v1/vouchers/<id>/files` mit dem Original, dann `GET /v1/vouchers/<id>` |

## Einrichten

1. API-Key unter `app.lexware.de/addons/public-api` erzeugen. Die Public API braucht Lexware XL, der Testzugang hat alle Funktionen von XL ([Hilfe](https://help.lexware.de/de-form/articles/548863-alles-rund-um-public-api)).
2. Buchungskategorien mit `GET /v1/posting-categories` nachsehen.
3. In den Einstellungen unter **Konten für Lexware Office** jedem Aufwandskonto die ID seiner Kategorie (Typ `outgo`) zuordnen, etwa `6815=<ID>`.
4. Die Lieferanten in Lexware brauchen ihre USt-IdNr.: Die Prüfung findet sie darüber.

Zugang: Der API-Key geht als `Authorization: Bearer <Key>` nur an `api.lexware.io`. Lexware erlaubt 2 Anfragen pro Sekunde.

## Grenzen

- Gebucht wird genau, was freigegeben ist: eine Position mit Netto, Steuer, Steuersatz und Kategorie. Lexware prüft die Steuer je Steuersatz.
  - Rechnungen mit mehreren Steuersätzen oder in anderer Währung als EUR lehnt die Pipeline ab, bevor sie etwas sendet; dann übernimmt ein Mensch.
  - Weicht die Steuer im Cent von Lexwares Rechnung ab, lehnt Lexware ab (`invalid_request`, nicht ausgeführt).
- Beleg und Datei sind zwei Aufrufe. Scheitert der Upload nach dem Anlegen, meldet die Pipeline `upstream_error` mit der Beleg-ID. Die Freigabe wird „unklar“, ein Mensch prüft den Beleg in Lexware. Es gibt kein automatisches Wiederholen (Entscheidung 0021).
- Bei 429, 500 und 504 ist der Ausgang unklar: Lexware meldet mit 500 auch eine überschrittene Grenze, und nach 504 kann der Aufruf trotzdem verarbeitet sein.
- Lieferanten werden aus den ersten 250 Kontakten mit der Rolle Lieferant gesucht.

Mock: `http://mocks:8100/lexware` mit dem Token der Mock-Systeme als Key.
- Lieferanten sind die des Mock-CRM.
- Kategorien: Bürobedarf `a5f3c3a0-6815-4c6e-9d1e-000000006815`, Porto `a5f3c3a0-6800-4c6e-9d1e-000000006800`.

Ungeprüft gegen ein echtes Lexware:
- die Statuscodes beim Anlegen (die Pipeline nimmt 200 und 201) und beim Upload (200 bis 202);
- ob ein Kontakt nur mit der Rolle Lieferant angenommen wird (die Doku widerspricht sich).
