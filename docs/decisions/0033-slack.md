# 0033 Slack

Datum: 02.12.2026 · Status: angenommen (Stufe A von M5) · Meilenstein 5 · ergänzt 0026 und 0031

**Kontext:** Laut Plan kommt die Ticket-Triage in M5 auch nach Slack: Fragen im Thread, Freigabe-Buttons, Benachrichtigungen. Du hast am 02.12.2026 Slack statt Teams gewählt (Teams bleibt in Phase 2) und entschieden, dass in Slack per Button und Dialog entschieden wird, mit einem einmal per Code verknüpften Konto.

**Entscheidung:**
- **Anbindung (Variante A):** `slack-bolt` mit `AsyncApp` im Socket Mode, im Prozess von `api`. Socket Mode braucht keinen öffentlichen Endpunkt. Nur `channels` importiert `slack_bolt` und `slack_sdk` (neue Importregel).
- **Nur Direktnachrichten.** Jede Nachricht außerhalb eines Threads startet eine Unterhaltung; die App antwortet im Thread, Antworten im Thread setzen sie fort. Doppelt gesendete Ereignisse erkennt die App an Team, Kanal und Zeitstempel.
- **Konto verknüpfen:** In der Web-UI (mit zweitem Faktor) entsteht ein Code, 8 Zeichen, 10 Minuten gültig, nur einmal nutzbar, gespeichert als SHA-256. Die Person schreibt der App `verbinden <Code>`. Je Person ein Slack-Konto und umgekehrt; eine neue Verknüpfung ersetzt die alte. Ohne Verknüpfung antwortet die App nur mit dem KI-Hinweis und der Anleitung, ohne Modellaufruf.
- **Entscheiden:** Unter einem Vorschlag stehen **Freigeben**, **Ändern** (Dialog) und **Ablehnen**, aber nur, wenn die Person entscheiden darf. Jeder Klick liest die Rechte neu und geht durch `ApprovalService.decide` mit Fingerabdruck und Fristen. Fehler sieht nur, wer geklickt hat.
- **Zustellung:** Eine Schleife in `api` sendet Antworten, die noch nicht in Slack stehen, mindestens einmal, höchstens 10 je Runde. Bei einem Rate-Limit (429) oder einem Serverfehler pausiert sie (`Retry-After`, sonst 30 Sekunden); die Antworten bleiben in der Warteschlange. Lehnt Slack eine Nachricht ab, etwa wegen eines unbekannten Kanals, gibt sie auf und protokolliert nur den Fehlercode.
- **Verbindung:** Scheitert der erste Verbindungsaufbau, versucht `api` es alle 30 Sekunden erneut. Antworten senden geht auch ohne Socket-Verbindung.
- **Text:** Text von Personen und Modell geht als `plain_text` an Slack, der Benachrichtigungstext maskiert `&`, `<` und `>`. So entstehen keine Erwähnungen und keine Links. Unsichtbare Zeichen erscheinen wie in der Web-UI als `[U+XXXX]`.
- **Tokens:** Bot- und App-Level-Token liegen im eigenen Volume `slack_secrets`. Schreiben kann nur der kurzlebige Dienst `slack-key` mit verdeckter Eingabe; `api` liest nur. Ohne beide Tokens bleibt Slack aus.
- **Pakete:**

| Paket | Version | Lizenz laut PyPI | Grund |
| --- | --- | --- | --- |
| slack-bolt | 1.30.0 | MIT | festgelegt in START.md |
| slack-sdk | 3.48.0 | MIT | mit slack-bolt |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT | `AsyncApp` und Socket Mode |
| aiohappyeyeballs | 2.7.1 | PSF-2.0 | mit aiohttp |
| aiosignal | 1.4.0 | Apache-2.0 | mit aiohttp |
| attrs | 26.1.0 | MIT | mit aiohttp |
| frozenlist | 1.8.0 | Apache-2.0 | mit aiohttp |
| multidict | 7.2.1 | Apache-2.0 | mit aiohttp |
| propcache | 0.5.4 | Apache-2.0 | mit aiohttp |
| yarl | 1.25.1 | Apache-2.0 (ungeprüft: nicht wörtlich gelesen) | mit aiohttp |

**Unter Vorbehalt (ohne Rückfrage entschieden, 02.12.2026):**
- Den Freigabe-Stopp nach dem Sperren der Pakete habe ich auf deine Anweisung vom 02.12.2026 („allein weiterlaufen“) übersprungen. Die Liste oben ist zur Prüfung; alles ist lokal und nicht gepusht.
- Werte, die länger als 3.000 Zeichen sind, lassen sich nicht im Slack-Dialog ändern (Grenze der Eingabefelder); die App verweist dann auf die Web-UI.
- Nach dem Klick ersetzt die App die Buttons durch „Freigegeben/Abgelehnt von …“.
- Keine Begrenzung der Fehlversuche beim Code: 31^8 Möglichkeiten in 10 Minuten, nur für Mitglieder des Workspaces.

**Alternativen:** B, synchroner Bolt mit eingebautem Socket-Client in einem Thread (keine Zusatzpakete, aber eine Brücke zwischen Threads und Event-Loop); HTTP-Modus (öffentlicher Endpunkt); Teams (Tenant und öffentlicher Endpunkt nötig); Entscheiden nur in der Web-UI; Verknüpfung über die E-Mail-Adresse in Slack.

**Folgen:**
- In Slack gilt der zweite Faktor der App nicht; die Bindung entsteht einmal über den Code aus der Web-UI.
- Nachrichten in Slack löscht die App nicht, auch nicht bei der Löschung einer Person (wie Tickets in Jira, 0024).
- Die CI testet Slack ohne Slack (`async_dispatch` und ein nachgebildeter Web-API-Server). Der echte Test mit deinem Workspace folgt nach `docs/SLACK.md`.

**Nachtrag (13.12.2026):** Ein Vorschlag zeigt in Slack vor den Knöpfen jeden Wert in einem eigenen, immer ausgeklappten Abschnitt (`expand`). Passt ein Wert nicht in die 3.000 Zeichen eines Abschnitts, gibt es keine Knöpfe, nur den Link zur Web-UI. So gilt auch hier die Regel aus 0026: Wer entscheidet, sieht alle Werte.
