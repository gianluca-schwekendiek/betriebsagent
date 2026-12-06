# 0051 Neues Frontend: Graphit, Icon-Leiste, Name „Betriebs-Agent“

Datum: 06.12.2026 · Status: angenommen · nach Meilenstein 9 · ergänzt 0008 und 0040

**Kontext:** Das Frontend wirkte kahl, die Navigation war umständlich (Abmelden nur auf Start), Zahlen standen als Sätze statt als Kacheln. Du hast die Neugestaltung per Dialog festgelegt und eine klickbare Vorschau mit Beispieldaten freigegeben.

**Entscheidung (Dialoge vom 06.12.2026):**
- **Look:** komplett dunkel, Palette „Graphit“ mit dezenten Linien und flacher Abstufung. Farbe nur für den Status: grün erledigt, gelb wartet, rot Fehler, blau in Arbeit. Die Werte stehen als Tokens in `web/src/index.css` (`ground`, `rail`, `card`, `raised`, `line`, `field`, `ink`, `muted`, `ok`, `warn`, `err`, `info`) und erfüllen WCAG AA: Text auf Karte 15,6:1, Nebentext 7,2:1, Ränder von Eingabefeldern 3,3:1, Statusfarben mindestens 6,3:1.
- **Navigation:** eine Icon-Leiste links, die beim Scrollen stehen bleibt. Beim Hovern oder per Tastatur klappt sie über den Inhalt auf und zeigt die Beschriftungen. Der Zähler offener Freigaben sitzt am Icon. Unten stehen Person, Rolle und Abmelden.
- **Icons:** `lucide-react` 1.88.0 (ISC, React 19, keine weiteren Abhängigkeiten). Freigeben und Ablehnen zeigen Icon und Text; Bearbeiten, Ändern, Anpassen, Auf- und Zuklappen nur das Icon, mit Tooltip und Namen für Screenreader. Neues Anlegen: „+ Chat“ (message-square-plus), „+ Artikel“ (book-plus); Wissen in der Leiste: brain.
- **Name:** „Betriebs-Agent“ für alles Sichtbare: Web, Titel der API, Herausgeber beim zweiten Faktor (bestehende Einträge in Authenticator-Apps behalten den alten Namen), Kommentar-Autor im Mock-Ticketsystem, Doku. Technische Namen bleiben `business-agent`/`business_agent` (Compose-Projekt, Volumes, Datenbanken, DBOS-App-Name, Images, Pfade und Dienste auf dem Server), damit Daten und Backups erreichbar bleiben.
- **Reihenfolge:** fünf Pull Requests. 1 Grundgerüst (dieser), 2 Listen als Karten mit schnellem Entscheiden, 3 Chat zweispaltig, 4 Dashboard mit verschiebbaren Kacheln (`react-grid-layout` 2.4.0, MIT), gespeicherter Anordnung im neuen Modul `dashboard`, Standards und erlaubten Kacheln je Rolle durch die Leitung und Diagrammen je Tag, 5 Wissen, Verwaltung und Anmeldung.

**Alternativen (Dialog):** hell oder umschaltbar; eine Akzentfarbe; obere Leiste statt Seitenleiste; eigene SVG-Icons; gridstack oder Eigenbau für das Grid; Speichern der Anordnung nur im Browser; komplette Umbenennung mit Migration der Volumes und Datenbanken.

**Folgen:**
- Ein Slack-App-Manifest nach `docs/SLACK.md` heißt jetzt „Betriebs-Agent (Test)“; eine schon angelegte App behält ihren Namen, bis du ihn in Slack änderst.
- Kommentare, die schon im Mock-Ticketsystem stehen, behalten den Autor `business-agent`.
- Seiten, die erst in PR 2 bis 5 neu aufgebaut werden, haben bis dahin den neuen Look mit dem alten Aufbau.
