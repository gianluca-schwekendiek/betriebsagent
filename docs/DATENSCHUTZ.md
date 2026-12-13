# Datenschutz und Compliance

Stand: 13.12.2026 · [English version](DATENSCHUTZ.en.md)

Dieses Dokument beschreibt, wie der Betriebsagent mit personenbezogenen Daten umgeht und welche Regeln für KI er einhält. Es ist eine technische Beschreibung des Prototyps, keine Rechtsberatung.

## Geltungsbereich

- **Phase 1 ist ein Prototyp mit Testdaten.** Code, Tests, Seeds und Logs enthalten keine echten Kunden- oder Mitarbeiterdaten; angeschlossene Systeme sind Nachbildungen oder Testkonten.
- **Einzige Ausnahme:** das Postfach des Agenten (Entscheidung 0060). Seine Mails gelangen nie in Code, Tests, Seeds, Logs oder die CI.

## Wo Daten verarbeitet werden

| Ort | Zweck |
| --- | --- |
| Eigener Server bei Hetzner in Deutschland | Anwendung, Datenbank, Pipelines |
| AWS Bedrock in der EU (EU-Inferenzprofile, Frankfurt) | Sprachmodelle und Embeddings (Entscheidung 0052) |
| Google Vertex AI, Endpunkt `eu` | Claude-Modelle als zweiter Anbieter (Entscheidung 0062) |
| Slack | Chat-Kanal, Nachrichten der Nutzer |
| sipgate Flow | Sprache zu Text am Telefon; gespeichert wird das Transkript, kein Audio |

- Laut AWS gibt Bedrock Prompts und Antworten nicht an die Modellanbieter weiter; laut Google speichert Vertex AI Prompts dieser Modelle nicht zur Missbrauchsprüfung und trainiert nicht damit.
- Prompts enthalten nur die Daten des jeweiligen Vorgangs.
- Logs enthalten IDs und Codes, keine Inhalte.

## Personenbezogene Daten und Löschung

Welche Daten wo liegen und wie sie gelöscht werden, zeigt die Tabelle in [Betrieb und Sicherheit, Abschnitt 7.2](architecture/04-betrieb-und-sicherheit.md). Kurz:

- **Konten, Gespräche, Vorgänge, Freigaben:** in der App-Datenbank, Export und Löschung je Person.
- **Anrufe:** die Rufnummer nur als HMAC, nie im Klartext; Transkript erst nach Einwilligung.
- **Mails des Postfachs:** im Wissen und in Vorgängen; Export und Löschung je Absender.
- **Kontakte:** die Stufe je Mail-Adresse (Entscheidung 0063); Export und Löschung je Adresse.
- **Verlauf (`case_events`):** nur IDs und Codes, nur anfügbar.

**Rechte der Betroffenen** (Befehle in [CLAUDE.md](../CLAUDE.md)):
- Auskunft und Löschung je E-Mail-Adresse, Rufnummer oder Name einer zuständigen Person: `python -m app.privacy.cli export-person` und `delete-person`.
- **Löschfristen** für abgeschlossene Vorgänge, Artikelstände, den Verlauf der Einstellungen und Mail-Vorgänge; Admins setzen sie auf der Seite Einstellungen oder per Befehl; anfangs sind sie aus (Entscheidung 0049).

## Transparenz

- **Jeder Kanal sagt spätestens bei der ersten Interaktion, dass eine KI antwortet.**
- **Telefon:** Ansage in der Reihenfolge Begrüßung, KI-Hinweis, Verweis auf die Datenschutzseite, Einwilligungsfrage. Ohne Einwilligung übernimmt ein Mensch, und es wird nichts gespeichert.
- **Anrufer und Absender von Mails** gelten als extern: Die KI nutzt für sie nur öffentliches Wissen, bei bestätigten Kontakten zusätzlich deren eigene Vorgänge (Entscheidung 0063).
- Die Begründung der KI ist in jeder Freigabe als ungeprüft gekennzeichnet; von der KI gelesene Werte einer Rechnung ebenso.

## Menschliche Aufsicht

- **Jede Schreibaktion in ein anderes System braucht die Freigabe eines Menschen.** Die Freigabe zeigt vorher alle Werte, und jede Aktion läuft höchstens einmal.
- Jeder Schritt steht im Verlauf des Vorgangs: Anfrage, Modellaufruf, Vorschlag, Entscheidung, Ausführung.
- **Abläufe, die über Personal oder Bonität entscheiden, werden nicht gebaut.** Sie zählen zum Hochrisiko-Bereich der KI-Verordnung der EU.
- Tagesgrenzen je Person, Absender und Rufnummer und eine Kostengrenze je Tag begrenzen die Nutzung (Entscheidungen 0032, 0064).

## Technische und organisatorische Maßnahmen

- **Zugang:** Anmeldung mit Passwort und zweitem Faktor (TOTP); Rollen und Bereiche je Person; der Rechtefilter der Wissenssuche ist Teil der Datenbankabfrage.
- **Übertragung:** HTTPS mit HSTS; Modelle und Dienste über verschlüsselte Verbindungen.
- **Trennung:** getrennte Datenbankrollen, eigenes internes Netz für Datenbank und Mock-Systeme, Dateien unbekannter Herkunft nur in einer Sandbox ohne Netz (gVisor).
- **Geheimnisse:** nie im Repo; Zugangsdaten zu Fremdsystemen nur in n8n; am Server kurzlebige Anmeldungen bei AWS und Google statt langlebiger Schlüssel.
- **Pflege:** automatische Sicherheitsupdates des Servers und von Docker; Prüfung der Abhängigkeiten und Images auf bekannte Schwachstellen bei jedem Push.
- **Nachvollziehbarkeit:** jede Entscheidung mit Grund und Alternativen in [`docs/decisions/`](decisions), jede Abnahme mit Befehl und Ergebnis in [`NACHWEISE.md`](NACHWEISE.md).

## Vor dem Echtbetrieb zu klären

- Verträge zur Auftragsverarbeitung mit den Anbietern (Hetzner, AWS, Google, Slack, sipgate).
- Eine Datenschutz-Folgenabschätzung für die Kanäle mit Kundendaten.
- Löschfristen je Datenart und für Backups, die erst für den Echtbetrieb eingerichtet werden.
- Ob Nutzer-IDs im Verlauf bleiben dürfen und welche Werte der Export enthalten muss (Entscheidung 0024).
- Die Datenschutzseite, auf die die Ansage am Telefon verweist.
