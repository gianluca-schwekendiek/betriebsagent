# Architektur des Betriebs-Agenten

Stand: 07.12.2026

Diese Seiten zeigen den Betriebs-Agenten in Diagrammen: wer ihn nutzt, aus welchen Diensten und Modulen er besteht, wie Anfragen, Rechnungen, Anrufe und das Wissen durch das System laufen und wie Betrieb und Sicherheit geregelt sind. Alle Diagramme sind Mermaid und werden auf GitHub direkt dargestellt.

Grundlage ist der Stand des Repos: Code, Compose-Dateien, `ops/`, `docs/PLAN.md`, `docs/STATUS.md`, `docs/OPERATIONS.md` und die Entscheidungen 0001 bis 0053 in `docs/decisions/`. Bei Abweichungen gelten Code und Entscheidungen. Ungeprüftes ist mit „Annahme:“ gekennzeichnet.

Annahme: Die Diagramme werden auf GitHub fehlerfrei dargestellt. Die Mermaid-Syntax ist von Hand geprüft, nicht mit einem Renderer.

## Inhalt

| Datei | Inhalt |
| --- | --- |
| [01-kontext-und-container.md](01-kontext-und-container.md) | Systemkontext, laufende Dienste, Startreihenfolge, Hintergrund-Schleifen, Werkzeugdienste |
| [02-module.md](02-module.md) | Backend-Module und ihre echten Abhängigkeiten, Import-Verträge, Tabellen je Modul |
| [03-ablaeufe.md](03-ablaeufe.md) | Chat und Slack, Freigabe und Ausführung, Eingangsrechnung, Anruf, Wissensabgleich und Suche, Zustände von Vorgang, Freigabe und Anruf |
| [04-betrieb-und-sicherheit.md](04-betrieb-und-sicherheit.md) | Server, Deploy, Vertrauensgrenzen, Geheimnisse, Datenbank-Rollen, Schreibweg, personenbezogene Daten, Backup |

## So liest du die Seiten

**01 Kontext und Container.** Fang hier an. Das erste Diagramm zeigt das System als einen Kasten mit allen Menschen und Diensten drumherum. Das zweite öffnet den Kasten und zeigt die Docker-Container mit ihren Netzen und Verbindungen; Pfeile gehen in Richtung des Aufrufs, gestrichelte Pfeile sind vorgesehen, aber noch nicht eingerichtet oder nur auf dem Server so. Die Tabellen danach erklären, welche Schleifen im Prozess `api` laufen und welche Dienste nur auf Befehl starten.

**02 Module.** Diese Seite blickt in den Container `api`. Ein Pfeil heißt „importiert das Interface von“; die Pfeile sind aus den echten Importen im Code ermittelt, nicht aus dem Plan. Danach folgen die Regeln, die das Lint prüft, und die Tabellen je Modul. In den ER-Diagrammen sind durchgezogene Linien Fremdschlüssel, gestrichelte Linien nur gespeicherte IDs.

**03 Abläufe.** Jedes Sequenzdiagramm liest du von oben nach unten; die Nummern zeigen die Reihenfolge. `alt` und `else` sind Verzweigungen, `opt` ein Schritt, der nur manchmal läuft, `loop` eine Wiederholung. Am Ende stehen Zustandsdiagramme mit den Status-Werten genau so, wie sie in der Datenbank stehen.

**04 Betrieb und Sicherheit.** Hier geht es um den Server und den Schutz der Daten. Das Diagramm der Vertrauensgrenzen zeigt an jedem Pfeil, womit sich die Gegenseite ausweist. Der Abschnitt zu personenbezogenen Daten zeigt, wo Daten liegen, wohin sie gehen und wie sie gelöscht werden. Abschnitt 6 erklärt die wichtigste Regel: Jede Schreibaktion nach außen läuft über eine Freigabe und steht im Verlauf.

## Begriffe

| Begriff | Bedeutung |
| --- | --- |
| Vorgang | Eine Anfrage und was aus ihr wurde (`workflows.cases`): eine Chat-Nachricht, eine Testanfrage, ein Satz am Telefon oder eine Rechnung |
| Freigabe | Ein Vorschlag des Agenten für eine Schreibaktion und die Entscheidung eines Menschen darüber (`approvals.approvals`) |
| Ausführung | Der höchstens einmalige Aufruf der Schreib-Pipeline nach einer Freigabe (`approvals.executions`) |
| Verlauf | Die nur anfügbaren Ereignisse eines Vorgangs (`audit.case_events`), ohne Inhalte |
| Pipeline | Ein n8n-Workflow, der ein Fremdsystem in das kanonische Datenmodell übersetzt, je Programm eine zum Lesen und eine zum Schreiben |
| Mock-System | Nachgebildetes Fremdsystem mit Testdaten im Dienst `mocks`: CRM, ERP, Buchhaltung, Tickets, Postfach, Zammad |
| Angeschlossenes System | Ein Fremdsystem, das ein Admin auf der Seite Pipelines aus einer Vorlage anschließt (Jira, Zammad; Entscheidung 0053) |
| Bereich | `support` oder `finance`; bestimmt mit der Rolle, was jemand sieht und entscheidet |
