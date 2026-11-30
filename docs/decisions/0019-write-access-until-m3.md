# 0019 Schreibzugriff bis Meilenstein 3

Datum: 29.11.2026 · Status: ersetzt durch 0021 und 0025 (30.11.2026) · Meilenstein 2, galt bis Meilenstein 3

**Kontext:** Jede Schreibaktion nach außen läuft laut Architektur über `approvals` und wird in `audit` protokolliert. Beide Module entstehen erst in M3, die Abnahme von M2 verlangt aber, dass der Connector ein Ticket anlegt.

**Entscheidung:** Befristete Ausnahme von dieser Regel, vom Projektinhaber entschieden:
- Schreiben geht nur über die CLI, die ein Mensch startet. Ohne `--confirm` zeigt sie nur die geplante Änderung.
- Kein Agent und kein API-Endpunkt ist angebunden. Ein Contract in import-linter verbietet allen anderen Modulen, `app.connectors` zu importieren.
- Jede Schreibaktion erzeugt genau eine Log-Zeile mit System, Operation, ID und Ergebnis, ohne Inhalte.
- In M2 sind nur die Mocks und ein Jira-Testprojekt ohne echte Daten erlaubt.

```powershell
docker compose exec api python -m app.connectors.cli create-ticket --system mock-tickets --subject "Test" --confirm
```

**Alternativen:** `approvals` und `audit` vorziehen; die Schreib-Abnahme nach M3 verschieben; getrennte Interfaces zum Lesen und Schreiben.

**Folgen:** Die Log-Zeile ersetzt keinen Audit-Eintrag. `--confirm` ist eine bewusste Bestätigung, aber kein technischer Nachweis, dass ein Mensch den Befehl gestartet hat. M3 hebt die Ausnahme auf: Schreibaktionen laufen dann nur noch über `approvals`, und der Contract und die Schreibbefehle der CLI werden angepasst.

**Einmalige Ausnahme am 30.11.2026:** Der Befehl, der `SCRUM-7` in Jira angelegt hat, wurde auf ausdrückliche Anweisung des Projektinhabers nicht von einem Menschen gestartet. Das gilt nicht für weitere Schreibaktionen.
