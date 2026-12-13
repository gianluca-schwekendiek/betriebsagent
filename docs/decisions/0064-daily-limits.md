# 0064 Tagesgrenzen und gleichzeitige Läufe

Datum: 13.12.2026 · Status: angenommen · ergänzt 0032, 0038, 0047 und 0060

**Kontext:** Die Kosten der Modelle begrenzt bisher nur die Tagesgrenze für alle zusammen (0032). Du willst, dass eine einzelne Person, ein Absender oder eine Rufnummer das Budget nicht allein aufbrauchen kann und dass Ablagen nicht unbegrenzt wachsen.

**Entscheidung (Dialoge vom 13.12.2026):**
- **Grenzen je Tag**, gezählt ab Mitternacht deutscher Zeit, alle in der `.env` änderbar. Auf dem Server setzt `compose.prod.yml` die Werte unten, solange die `.env` nichts setzt; ein leerer Wert schaltet eine Grenze ab. Lokal und in der CI sind die Grenzen aus, solange die `.env` sie nicht setzt, damit wiederholte Testläufe eines Tages sie nie erreichen; die Tests der Grenzen schalten sie selbst ein.

  | Schlüssel | Wert | Gezählt wird | Wenn erreicht |
  | --- | --- | --- | --- |
  | `AGENT_REQUESTS_PER_PERSON_DAY` | 100 | Vorgänge einer Person mit KI: Chat, Antwortentwürfe, neue Mails mit KI, hochgeladene Rechnungen | abgelehnt mit Hinweis, es entsteht kein Vorgang (HTTP 429, in Slack eine Antwort) |
  | `AGENT_REQUESTS_PER_SENDER_DAY` | 10 | Antwortvorschläge und Rechnungen aus den Mails eines Absenders | kein KI-Vorschlag; die Mail bleibt im Postfach und im Wissen, die Seite Mail zeigt „Tagesgrenze des Absenders erreicht“; „Antwort entwerfen“ geht weiter |
  | `PHONE_CALLS_PER_NUMBER_DAY` | 5 | Anrufe einer Rufnummer mit Einwilligung | Begrüßung und KI-Hinweis, dann Übergabe an einen Menschen ohne KI; ohne Nummer Ansage und Ende |
  | `INVOICE_UPLOADS_PER_PERSON_DAY` | 100 | hochgeladene Rechnungsdateien einer Person | abgelehnt mit Hinweis |
  | `ARTICLE_VERSIONS_PER_PERSON_DAY` | 500 | gespeicherte Fassungen von Wissensartikeln einer Person | abgelehnt mit Hinweis |

- **Gleichzeitige Läufe:** höchstens `AGENT_PARALLEL_RUNS` (4) Modellläufe auf einmal im Modul `agent`; weitere warten.
- Neue Mails aus dem Formular ohne KI zählen nicht. Gezählt wird über die neue Spalte `workflows.cases.counted`.
- Der Chat prüft die Grenze, bevor er eine Nachricht speichert; Slack antwortet mit dem Hinweis.
- Der Hinweis auf der Seite Mail gilt für eine Mail ohne Vorgang, deren Absender am Tag ihres Eingangs die Grenze erreicht hatte (Annahme: Der Eingangstag reicht als Maß, auch kurz nach Mitternacht).

**Alternativen:**
- Vorgang ohne KI an einen Menschen statt Ablehnen: nichts geht verloren, aber die Liste kann volllaufen.
- Strengere oder großzügigere Werte; sie lassen sich in der `.env` ändern.

**Folgen:**
- Die Grenzen sind Schätzungen für den Prototyp.
- Eine wiederholte Anfrage mit derselben Anfrage-ID zählt nicht doppelt.
- Die Grenze gleichzeitiger Läufe gilt je API-Prozess; es läuft einer.
