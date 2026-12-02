# Start mit Claude Code

Stand: 27.11.2026. Diese Datei beschreibt, wie Phase 1 mit Claude Code (Opus 5.5, ultracode) unter Windows gestartet und Meilenstein für Meilenstein geführt wird. „Du“ meint hier den Projektinhaber.

## 1. Start

Voraussetzungen auf dem Windows-Rechner:

- Claude Code CLI ab Version 2.1.280 (Opus 5.5), besser ab 2.1.284 (ultracode lässt sich dann in der Sitzung abschalten). Installation in PowerShell: `irm https://claude.ai/install.ps1 | iex`, Prüfung mit `claude --version`.
- Git für Windows.
- Docker mit Compose.

Im Ordner liegt alles bereit:

| Datei | Zweck |
| --- | --- |
| `CLAUDE.md` | Regeln für jede Sitzung |
| `docs/PLAN.md` | Freigegebener Umsetzungsplan |
| `docs/PROMPT.md` | Start-Prompt für Meilenstein 1 |
| `docs/claude-settings.json` | Einstellungen: keine Attribution, Start im Plan-Modus, Rückfrage vor Push |
| `.claude/settings.json` | Ältere Fassung der Einstellungen ohne PowerShell-Regeln; Meilenstein 1 ersetzt sie |
| `docs/START.md` | Diese Datei |

Erster Start, in PowerShell im Projektordner:

```powershell
claude --model claude-opus-5-5 --effort ultracode --permission-mode plan --settings docs\claude-settings.json
```

Dann dieser eine Prompt:

```text
Lies docs/PROMPT.md und führe es aus.
```

Meilenstein 1 legt das Git-Repo an, ersetzt `.claude/settings.json` durch die Vorlage und entfernt die Vorlage am Ende. Danach genügt für jeden weiteren Start:

```powershell
claude --model claude-opus-5-5 --effort ultracode --permission-mode plan
```

In der Sitzung kontrollieren: `/model` nennt Opus 5.5, im Regler von `/effort` ist Ultracode eingeschaltet, die Modus-Anzeige steht auf Plan.

Hinweise:

- `--effort ultracode` setzt den Effort auf `xhigh` und lässt Claude für jede größere Aufgabe selbst einen Workflow aus Subagents planen. Das verbraucht deutlich mehr Tokens und erreicht Nutzungsgrenzen früher.
- Im Pro-Plan müssen dynamische Workflows zuerst in `/config` eingeschaltet werden.
- Das Schlüsselwort `ultracode` in einem getippten Prompt startet für diese eine Aufgabe einen Workflow, auch ohne die Einstellung. Die Prompts hier enthalten es deshalb nicht.
- Verbrauch begrenzen: `/config workflowSizeGuideline=small` (Richtwert unter 5 Agents; Standard ist `medium` mit unter 10, im Pro-Plan `small`). `/workflows` zeigt den Verbrauch je Agent.
- Für Routinearbeit ohne Workflows: `/effort ultracode off`.
- Die VS-Code-Erweiterung liest den Startmodus nicht aus den Projekt-Einstellungen. Dort den Plan-Modus von Hand wählen.
- Die Regeln in den Einstellungen gibt es doppelt, für das Bash-Werkzeug (Git Bash) und für PowerShell.

## 2. Ablauf je Meilenstein

1. **Stufe A im Plan-Modus.** Claude liest, recherchiert, fragt nach und legt den Vorschlag vor. Bearbeitungen sind gesperrt.
2. **Prüfen und freigeben.** Varianten wählen, Änderungen nennen, dann den Plan bestätigen. Mit der Bestätigung beginnt Stufe B.
3. **Stufe B im Modus „accept edits“.** Modus-Anzeige prüfen und mit `Shift+Tab` wechseln, nicht auf „auto“. In „accept edits“ zeigt Claude Code vor jedem Workflow die geplanten Phasen und wartet auf ein Ja; im Auto-Modus entfällt diese Rückfrage.
4. **Abschluss.** Bericht und Diff prüfen, Push und Pull Request einzeln erlauben, selbst mergen.
5. **Neue Sitzung** für den nächsten Meilenstein. Den Stand tragen `docs/STATUS.md` und `docs/decisions/`.

Ein laufender Workflow nimmt keine Eingaben an. Deshalb ist jede Stufe ein eigener Auftrag. `/workflows` zeigt den Fortschritt; dort pausiert `p` einen Lauf und `x` stoppt ihn.

## 3. Folge-Prompts

Freigabe mit Änderungen, falls die Bestätigung im Dialog nicht reicht:

```text
Freigabe für Meilenstein <N> wie vorgelegt, mit diesen Änderungen: <Liste>. Setze Stufe B um, nur im freigegebenen Umfang, auf dem Branch des Meilensteins. Halte an, sobald etwas vom Vorschlag abweicht. Schließe mit dem Bericht nach CLAUDE.md und frage vor Push und Pull Request.
```

Nächster Meilenstein, neue Sitzung im Plan-Modus:

```text
Meilenstein <N> „<Titel>“, Stufe A: nur der Vorschlag, keine Datei schreiben. Lies CLAUDE.md, docs/STATUS.md und in docs/PLAN.md die Abschnitte zu diesem Meilenstein. Prüfe die aktuelle Doku der betroffenen Bibliotheken und Dienste. Stelle Fragen gesammelt mit Optionen, lege dann den Vorschlag nach CLAUDE.md vor und warte auf meine Freigabe.
```

## 4. Was du je Meilenstein bereitstellst

Umfang und Abnahmekriterien stehen in `docs/PLAN.md`, Abschnitt „Phasen und Meilensteine“.

| Nr. | Meilenstein | Vorab von dir |
| --- | --- | --- |
| 1 | Fundament | Git-Hosting für das Remote |
| 2 | Mock-Systeme und Pipelines | Jira-Testinstanz mit Dienstkonto |
| 3 | Agent-Core und Freigaben | AWS-Konto mit Bedrock-Zugriff in einer EU-Region, siehe `docs/BEDROCK.md` |
| 4 | Wissen | |
| 5 | Ticket-Triage | Slack-Workspace mit App |
| 6 | Eingangsrechnungen | Postfach des Agenten |
| 7 | Telefon | sipgate-Konto mit Flow und Rufnummer, öffentlicher HTTPS-Endpunkt |
| 8 | Dashboard und Benchmark | |
| 9 | Betrieb | VPS, Domain |

## 5. Versionen

Abgefragt am 25.11.2026 bei PyPI, npm und Docker Hub. Der Stand ist ein Ausgangspunkt: Vor dem Fixieren erneut prüfen. „Kandidat“ heißt nicht entschieden.

| Paket | Version | Status |
| --- | --- | --- |
| pydantic-ai-slim | 2.77.0 | Festgelegt, mit dem Extra `bedrock`; am 30.11.2026 aktualisiert |
| dbos | 3.7.0 | Festgelegt |
| fastapi | 0.165.0 | Festgelegt; verlangt Python ab 3.11 |
| alembic | 1.20.1 | Festgelegt |
| slack-bolt | 1.30.0 | Festgelegt |
| uv | 0.13.10 | Festgelegt |
| ruff | 0.17.6 | Festgelegt |
| pytest | 9.2.0 | Festgelegt |
| pydantic | 2.14.4 | Kommt mit Pydantic AI |
| uvicorn | 0.54.0 | Kandidat |
| SQLAlchemy | 2.1.9 | Kandidat |
| psycopg | 3.3.9 | Kandidat |
| pgvector (Python) | 0.5.1 | Kandidat |
| httpx | 0.28.1 | Kandidat |
| boto3 | 1.44.11 | Festgelegt; am 30.11.2026 entschieden |
| pgvector (Python) | 0.5.1 | Festgelegt; am 02.12.2026 entschieden (Wissensdatenbank) |
| pypdf | 7.2.0 | Festgelegt; am 02.12.2026 entschieden |
| python-docx | 1.2.0 | Festgelegt; am 02.12.2026 entschieden, `lxml` bleibt bei 6.1.1 |
| reportlab | 5.1.2 | Nur Entwicklung (Test-PDFs); am 02.12.2026 entschieden |
| fastembed | 0.9.1 | Nur Benchmark-Image; am 02.12.2026 entschieden |
| pydantic-evals | 2.74.0 | Kandidat für den Benchmark |
| pyright | 1.1.414 | Kandidat |
| import-linter | 2.17 | Kandidat |
| structlog | 26.1.0 | Kandidat |
| react | 19.3.1 | Festgelegt |
| typescript | 7.0.2 | Festgelegt |
| vite | 8.3.8 | Festgelegt |
| @vitejs/plugin-react | 6.3.0 | Kommt mit Vite und React |
| n8n | 2.49.8 | Festgelegt; am 28.11.2026 aktualisiert |
| tailwindcss | 4.3.5 | Kandidat |
| @tanstack/react-query | 5.108.4 | Kandidat |
| react-router | 8.5.3 | Kandidat |
| vitest | 5.1.2 | Kandidat |
| @playwright/test | 1.65.1 | Kandidat |
| pgvector/pgvector (Image) | 0.8.7 | Festgelegt; Tags für pg13 bis pg19 |

- Python: 3.14 ist die höchste Version, die pydantic-ai, dbos, fastapi, SQLAlchemy, psycopg und slack-bolt in ihren PyPI-Angaben gemeinsam nennen; dbos und slack-bolt führen 3.15 noch nicht.
- PostgreSQL: Die Hauptversion ist offen. Vor der Wahl die Verträglichkeit mit DBOS prüfen.
