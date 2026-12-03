# mock-mail

Mock-Postfach des Agenten, fiktive Daten (Entscheidung 0037). Eingang mit Anhängen; Entwürfe werden nur angelegt, nie versendet. Anders als die übrigen Mocks behält es seine Nachrichten beim Neustart, damit sich Nummern nie wiederholen. Für Tests liefert `POST /mail/inbox` eine Nachricht von außen ein; das ist keine Pipeline.

| Pipeline | Objekt und Operation | Parameter |
| --- | --- | --- |
| `mock-mail/read` | `message.list` | `after` (Nummer, optional), `limit` (1 bis 100, optional); nur der Eingang, ohne Inhalte der Anhänge |
| `mock-mail/read` | `message.get` | `id`; mit den Inhalten der Anhänge (Base64) |
| `mock-mail/write` | `message.create` | `recipient`, `subject`, `text`; legt einen Entwurf an |

Zugang: Credential `mock-token`. Fremdsystem: `http://mocks:8100/mail`.
