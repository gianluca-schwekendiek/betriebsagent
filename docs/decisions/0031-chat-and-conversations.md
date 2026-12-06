# 0031 Chat und Unterhaltungen

Datum: 02.12.2026 · Status: angenommen (Stufe A von M5) · Meilenstein 5 · ersetzt in 0023 „es gibt keinen gespeicherten Nachrichtenverlauf“, ergänzt 0026 und 0028 · erweitert durch 0048 (Quellen-Links, Testformular wie Chat)

**Kontext:** M5 bringt die Ticket-Triage in den Web-Chat und nach Slack. Bisher stand jeder Lauf für sich; Rückfragen des Agenten ließen sich nicht beantworten.

**Entscheidung (Variante A):**
- **Ein Vorgang je Nachricht.** Jede Nachricht startet einen neuen Vorgang mit der Aufgabe `triage` und einer Kopie der letzten Nachrichten als Verlauf. Workflows, DBOS-IDs und die Garantien aus 0021 und 0022 bleiben unverändert.
- **Tabellen in `channels`:** `conversations` (eine Person, ein Kanal) und `messages`. Eine Nachricht der Person trägt die ID ihres Vorgangs, den zuletzt beantworteten Stand und ob noch etwas folgt.
- **Antworten:** Eine Schleife in `api` prüft jede Sekunde die Vorgänge offener Nachrichten und schreibt je neuem Stand genau eine Antwort (feste ID je Stand). Die Datenbank ist die einzige Warteschlange; nach einem Absturz legt die Schleife fehlende Vorgänge erneut an, was idempotent ist.
- **Höchstens ein Vorgang in Arbeit je Unterhaltung:** Eine neue Nachricht wartet, bis die vorige beantwortet ist (409).
- **Agent:** Aufgabe `triage` mit eigenem Prompt und Modell (`BEDROCK_MODEL_TRIAGE`). `ModelClient.run` bekommt den Verlauf als Text; Pydantic-AI-Typen verlassen `agent` weiter nicht. Neues Tool `hand_over`: Der Agent übergibt ohne belastbaren Treffer oder auf Wunsch an einen Menschen. Neue Vorschlags-Tools für Kommentar, Status und Zuweisung (0030).
- **Sichtbarkeit (Variante A):** Inhalte von Chat-Vorgängen sieht nur die fragende Person, weil der Agent mit ihren Rechten antwortet. Andere im Bereich sehen Status und Freigabe.
- **Chatten dürfen** dieselben Personen wie bei Testanfragen (0026). Das Testformular und die Aufgabe `support` bleiben unverändert.
- **KI-Hinweis:** Jede Unterhaltung beginnt mit dem Hinweis, dass eine KI antwortet; die Web-UI zeigt ihn schon vor der ersten Nachricht.
- **Klarstellung:** Antworten an die fragende Person in ihrem eigenen Kanal sind keine Schreibaktion nach außen im Sinne der Architekturregel. Schreibaktionen bleiben Aktionen in Fremdsystemen.
- **Datenschutz:** Export und Löschung je Person umfassen Unterhaltungen und Nachrichten. Unterhaltungen ohne neue Nachricht werden nach derselben Frist gelöscht wie abgeschlossene Vorgänge. Die Verlaufskopie im Vorgang wird mit dem Vorgang gelöscht.

**Unter Vorbehalt (ohne Rückfrage entschieden, 02.12.2026):**
- Verlauf: die letzten 10 Nachrichten, zusammen höchstens 8.000 Zeichen (`CHAT_HISTORY_MESSAGES`, `CHAT_HISTORY_CHARS`). Der KI-Hinweis zählt nicht dazu. Quellen-Kennzeichen früherer Antworten werden entfernt, weil eine Antwort nur Quellen desselben Laufs zitieren darf.
- Die Begründung der KI für eine Übergabe steht in der Antwort an die Person und im Vorgang.
- Antworttexte der Zustände (Vorschlag, Erledigt, Abgelehnt, unklar, Tageslimit) sind fest im Code (`channels/render.py`).
- Die Chat-Seite liegt unter `/chat` und lädt wie die anderen Seiten alle 5 Sekunden neu (0026).

**Alternativen:** B, ein Vorgang je Unterhaltung mit mehreren Läufen (Änderungen an Workflow-IDs, Status und `APPLICATION_VERSION`); gespeicherte Pydantic-AI-Nachrichten (Typen verlassen das Modul); Inhalte für den ganzen Bereich sichtbar.

**Folgen:**
- Auch „Danke“ startet einen Lauf mit Kosten. Die Vorgangsliste wächst je Nachricht (höchstens 200 angezeigt).
- Rückfragen zählen als Antworten (`answered`); für die Statistik in M8 zu beachten.
- Nachrichten, die schon in Slack stehen, löscht die App nicht.
