# Start-Prompt: Meilenstein 1, Stufe A

Du setzt in diesem Repo Phase 1 des Prototyps „Business-Agent“ um. Verbindlich sind `CLAUDE.md` und `docs/PLAN.md`. Diese Aufgabe ist Meilenstein 1 „Fundament“, Stufe A: nur der Vorschlag. Schreibe und ändere keine Datei, installiere nichts, committe nichts.

Ausgangslage: Der Ordner enthält `CLAUDE.md`, `docs/` und eine ältere `.claude/settings.json` ohne PowerShell-Regeln. Maßgeblich sind die Einstellungen in `docs/claude-settings.json`. Es gibt noch kein Git-Repo. Ich arbeite ausschließlich unter Windows.

## Schritte

1. Lies `CLAUDE.md`, `docs/PLAN.md` und `docs/START.md` vollständig.
2. Prüfe die Umgebung nur lesend: Windows-Version, PowerShell, Git für Windows, Docker und Docker Compose, uv, Node. Melde, was fehlt oder zu alt ist.
3. Prüfe die Versionstabelle in `docs/START.md` gegen PyPI, npm und die offizielle Doku. Verlass dich bei keiner Bibliothek auf dein Trainingswissen: Lies für Pydantic AI, DBOS, FastAPI, Alembic, Vite und n8n die aktuelle Doku, bevor du Code vorschlägst, und nenne die Quelle je Bibliothek.
4. Stelle mir alle Fragen, deren Antwort den Vorschlag ändert, gesammelt und mit Optionen zum Auswählen. Mindestens: Git-Hosting und CI-System, Sprache der Commit-Nachrichten. Warte auf meine Antworten.
5. Lege den Vorschlag für Meilenstein 1 nach `CLAUDE.md`, Abschnitt „Arbeitsweise“, vor.
6. Halte an und warte auf meine Freigabe.

## Umfang von Meilenstein 1

Laut Plan: Repo-Struktur, Docker Compose, Postgres mit Migrationen, Anmeldung mit Rollen, leere Web-Oberfläche, CI. Abnahme: Ein Befehl startet alles, die Anmeldung funktioniert.

Stufe B beginnt mit der Einrichtung, in dieser Reihenfolge:

1. `git init` mit dem Branch `main`.
2. `.claude/settings.json` durch eine unveränderte Kopie von `docs/claude-settings.json` ersetzen. Die Vorlage wird als letzter Schritt von Meilenstein 1 entfernt.
3. `.gitignore` und `.gitattributes` anlegen, mit LF-Zeilenenden für alles, was in einen Container gelangt.
4. Einen commit-msg-Hook einrichten, der jede KI-Attribution in Commit-Nachrichten ablehnt. Er ist aktiv, bevor der erste Commit entsteht.
5. Erster Commit mit den vorhandenen Dateien auf `main`, danach der Branch für Meilenstein 1.

Zum Vorschlag gehören außerdem:

- Varianten mit Trade-offs und Empfehlung für jede Technikwahl, die `CLAUDE.md` nicht festlegt: Python- und Postgres-Version, Datenbankzugriff, Typprüfer, Anmeldung und Sitzungen, Grundausstattung der Web-Oberfläche, CI, lokale Ausführung von Backend und Tests (nativ unter Windows oder im Container), Form der Hilfsskripte.
- Eine Lint-Regel, die Importe über Modulgrenzen nur über `interface.py` zulässt.
- Ein CI-Schritt, der jede KI-Attribution in Commit-Nachrichten ablehnt.
- Der Abschnitt „Befehle“ für `CLAUDE.md` und eine erste `docs/STATUS.md`.
- Ein Vorschlag für `permissions.allow` in `.claude/settings.json`: nur die Befehle, die Stufe B wirklich braucht, jeweils für Bash und PowerShell.
- Die Aufteilung in Commits und der Nachweis für das Abnahmekriterium.

Prüfe nach jedem Commit mit `git log -1 --format=%B`, dass die Nachricht keine KI-Attribution enthält.

Wenn etwas im Plan fehlt, widersprüchlich oder technisch überholt ist: Benenne es und schlage Varianten vor, statt es stillschweigend zu entscheiden.
