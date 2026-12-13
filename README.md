<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo.svg">
  <img src="docs/images/logo-light.svg" alt="Logo: ein B als Roboter mit Haken" width="120">
</picture>

# Betriebsagent

**KI-Agent für betriebliche Abläufe: bearbeitet Tickets, Eingangsrechnungen, Mails und Anrufe. Er schlägt vor, ein Mensch gibt frei, erst dann wird geschrieben. In laufender Entwicklung, weitere Systeme folgen.**

**Technik:** Python, FastAPI, Pydantic AI, DBOS, PostgreSQL mit pgvector · React, TypeScript, Vite · n8n · Docker Compose, Caddy · GitHub Actions

[English version](README.en.md) · [Doku-Wegweiser](docs/README.md) · [Architektur in Diagrammen](docs/architecture/README.md) · [Datenschutz und Compliance](docs/DATENSCHUTZ.md)

[![CI](https://github.com/gianluca-schwekendiek/betriebsagent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/gianluca-schwekendiek/betriebsagent/actions/workflows/ci.yml)

![Eine Anfrage im Chat wird zum Vorschlag, ein Mensch gibt ihn frei, danach entsteht das Ticket](docs/images/ablauf.gif)

<sub>Echte Aufnahme mit Claude Haiku 4.5 und Testdaten. Den Kunden K-1001 hat der Agent selbst gefunden.</sub>

## Worum es geht

In vielen Betrieben wandern dieselben Informationen von Hand durch mehrere Programme: Eine Mail wird zum Ticket, eine Rechnung zur Buchung, eine Rückfrage zum Telefonat. Der Betriebsagent übernimmt diese Zwischenschritte. Er liest die Anfrage, sucht die passenden Informationen in Wissensdatenbank, Tickets, CRM und Bestellungen und bereitet die Aktion fertig vor.

Entschieden wird weiter von Menschen. Jede Änderung in einem anderen System braucht eine Freigabe, zeigt vorher alle Werte und steht danach nachvollziehbar im Verlauf. So spart der Agent Zeit, ohne dass jemand die Kontrolle abgibt.

Er arbeitet dort, wo die Anfragen ankommen: im Web, in Slack, am Telefon und im Postfach.

## Was er kann

| Aufgabe | So läuft es |
| --- | --- |
| **Tickets** | Anfrage im Web-Chat oder in Slack. Der Agent sucht im Wissen, antwortet mit Quellen oder schlägt eine Ticket-Aktion vor. |
| **Eingangsrechnungen** | Liest XRechnung, ZUGFeRD und PDF, prüft Pflichtangaben, Dubletten und Bestellung und schlägt die Buchung oder eine Rückfrage vor. |
| **Wissen** | Findet Dokumente, Artikel und alte Tickets. Jede Person sieht nur, was ihre Rolle und ihr Bereich erlauben. |
| **Telefon** | Nennt sich als KI, fragt nach der Einwilligung, antwortet aus öffentlichem Wissen und übergibt auf Wunsch an einen Menschen. |
| **Überblick** | Dashboard mit Kosten, Freigaben und Systemzustand, dazu ein Benchmark der Modelle. |

| Antwort mit Quelle | Rechnung geprüft, Dublette erkannt |
| --- | --- |
| ![Antwort im Chat mit Betrag, Regel und Link zur Quelle](docs/images/antwort-mit-quelle.png) | ![Geprüfte Rechnung mit dem Befund „liegt uns bereits vor“ und dem Verlauf mit Kosten](docs/images/rechnung-dublette.png) |

<details>
<summary>Startseite und Benchmark ansehen</summary>

![Startseite mit offenen Freigaben, Modellkosten und Vorgängen](docs/images/startseite.png)

![Benchmark mit Qualität und Kosten je Modell](docs/images/benchmark.png)

</details>

## Auf einen Blick

Stand 13.12.2026:

- **1.852 automatische Tests** (1.664 im Backend, 188 in der Web-Oberfläche), dazu End-to-End-Tests gegen den laufenden Stack
- **7 Systeme zum Anschließen:** Jira, Zammad, HubSpot, ERPNext, Lexware Office, Gmail, IMAP/SMTP
- **64 Entscheidungen** mit Grund, Alternativen und Folgen in [`docs/decisions/`](docs/decisions)
- **14 Import-Verträge**, die die Modulgrenzen bei jedem Push prüfen
- **Im Betrieb** auf einem eigenen Server in Deutschland, mit Deploy per Befehl

## So funktioniert es

```mermaid
flowchart LR
  K["Web, Slack, Telefon,<br/>Postfach"] --> A["Agent<br/>(Pydantic AI)"]
  A <--> W["Wissen<br/>(PostgreSQL, pgvector)"]
  A <--> M["Sprachmodelle in der EU<br/>(AWS Bedrock)"]
  A -- Vorschlag --> F{"Freigabe<br/>durch einen Menschen"}
  F -- ja --> N["n8n-Pipelines"]
  F -- nein --> H["Übergabe an<br/>einen Menschen"]
  N --> S["Tickets, CRM, ERP,<br/>Buchhaltung"]
```

## Was daran technisch interessant ist

- **Höchstens einmal schreiben.** Eine freigegebene Aktion wird nie doppelt ausgeführt, auch nicht nach einem Absturz. Ist das Ergebnis unklar, versucht das System es nicht erneut, sondern fragt einen Menschen. In der CI wird der Server dafür zweimal hart beendet. → [0021](docs/decisions/0021-approval-and-execution.md)
- **Eingaben sind Daten, keine Befehle.** Nach dieser Regel behandelt der Agent Texte aus Dokumenten, Mails und Tickets. Präparierte Dokumente gehören fest zum Benchmark, und jede Schreibaktion braucht die Freigabe eines Menschen.
- **Rechte in der Datenbank.** Der Rechtefilter ist Teil der Suchabfrage. Das Modell bekommt gesperrte Inhalte nie zu sehen und kann die Rechte nicht ändern. → [0029](docs/decisions/0029-knowledge-base.md)
- **Fremde Dateien ohne Netz.** Rechnungen liest ein getrennter Container unter gVisor, ohne Netz und ohne Zugangsdaten. → [0036](docs/decisions/0036-sandbox-gvisor.md)
- **Getestete Wiederherstellung.** Die CI macht ein Backup, löscht die Daten, spielt sie zurück und prüft das Ergebnis. → [0043](docs/decisions/0043-backup.md)

## Welches Modell für welche Aufgabe?

Das entscheidet ein eigener Benchmark, nicht das Gefühl. Auszug vom 04.12.2026:

| Aufgabe | Modell | Qualität | Antwortzeit (Median) | Kosten je Fall |
| --- | --- | --- | --- | --- |
| Wissensfragen (50) | Claude Haiku 4.5 | 98,0 % | 2,0 s | 0,60 Cent |
| | Amazon Nova 2 Lite | 88,0 % | 1,5 s | 0,17 Cent |
| Ticket-Aktionen (30) | Claude Haiku 4.5 | 93,3 % | 1,8 s | 0,54 Cent |
| | Amazon Nova 2 Lite | 93,3 % | 1,3 s | 0,16 Cent |
| Rechnungsfelder (30) | Claude Haiku 4.5 | 99,5 % | 2,1 s | 0,53 Cent |
| | Amazon Nova 2 Lite | 99,3 % | 1,5 s | 0,17 Cent |

Je Modell ein Lauf mit erfundenen Testfällen. Alle Modelle und der Aufbau stehen in [0041](docs/decisions/0041-benchmark.md).

## Arbeitsweise

Dieses Projekt ist mit **Claude Code** entstanden. Der Code kommt überwiegend von der KI. Meine Arbeit war alles, was daraus ein verlässliches System macht:

- **Planen:** Ziel, Umfang, Architekturregeln und Abnahmekriterien je Meilenstein
- **Entscheiden:** zu jeder größeren Frage Varianten mit Vor- und Nachteilen, meine Wahl steht in den Entscheidungen
- **Freigeben:** erst der Vorschlag, dann mein Ja, dann die Umsetzung; Push, Merge und Deploy einzeln
- **Absichern:** Tests, Import-Verträge und CI prüfen jede Änderung, Abnahmen sind mit Befehl und Ergebnis belegt

Die Regeln dafür stehen offen in [`CLAUDE.md`](CLAUDE.md).

## Laufende Entwicklung

Das Projekt wird laufend weiterentwickelt. Jedes neue System hängt über eine eigene Pipeline am Agenten, ohne dass der Kern umgebaut werden muss. Deshalb werden es deutlich mehr:

| Bereich | Heute | Geplant, zum Beispiel |
| --- | --- | --- |
| Tickets und Projekte | Jira, Zammad | Zendesk, Freshdesk, Asana, ClickUp, Trello, Linear |
| CRM | HubSpot | Salesforce, Pipedrive, Zoho CRM |
| ERP und Warenwirtschaft | ERPNext | Odoo, weclapp |
| Buchhaltung | Lexware Office | DATEV, sevDesk, Xero |
| Mail und Kalender | Gmail, IMAP/SMTP | Outlook, Google Calendar |
| Chat und Wissen | Slack | Microsoft Teams, Notion, Confluence |
| Shops | – | Shopify, WooCommerce, Shopware |

Auch neue Abläufe kommen dazu, etwa Angebot bis Rechnung, Mahnwesen, Terminvergabe und Reporting.

## Stand und Grenzen

Ein Prototyp mit Testdaten, kein fertiges Produkt.

- **Mit echten Systemen getestet:** Slack, Jira (Tickets lesen, anlegen und ändern) und Sprachmodelle über AWS Bedrock.
- **Bisher nur gegen Nachbildungen getestet:** Zammad, HubSpot, ERPNext, Lexware Office, Gmail, IMAP/SMTP und das Telefon.
- **Offen:** ein echter Testanruf und Tests mit echten Konten der übrigen Systeme.

## Selbst starten

Nötig sind nur Git und Docker. Ohne weitere Einrichtung antwortet ein eingebautes Testmodell, es fallen keine Kosten an.

```powershell
git clone https://github.com/gianluca-schwekendiek/betriebsagent.git
cd betriebsagent
docker compose up -d --wait --build
docker compose run --rm dev test-logins
```

Danach läuft die Oberfläche unter https://localhost:8443. Anmeldung, erste Anfrage und lokales Zertifikat erklärt [`docs/ENTWICKLUNG.md`](docs/ENTWICKLUNG.md).

## Kontakt und Rechte

**Gian Luca Schwekendiek** · [GitHub-Profil](https://github.com/gianluca-schwekendiek)

© 2026 Gian Luca Schwekendiek. Alle Rechte vorbehalten: Ansehen ist ausdrücklich erwünscht, eine Nutzung des Codes braucht meine Zustimmung.
