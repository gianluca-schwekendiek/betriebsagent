# 0051 Neues Frontend: Graphit, Icon-Leiste, Name „Betriebs-Agent“

Datum: 06.12.2026 · Status: angenommen · nach Meilenstein 9 · ergänzt 0008 und 0040

**Kontext:** Das Frontend wirkte kahl, die Navigation war umständlich (Abmelden nur auf Start), Zahlen standen als Sätze statt als Kacheln. Du hast die Neugestaltung per Dialog festgelegt und eine klickbare Vorschau mit Beispieldaten freigegeben.

**Entscheidung (Dialoge vom 06.12.2026):**
- **Look:** komplett dunkel, Palette „Graphit“ mit dezenten Linien und flacher Abstufung. Farbe nur für den Status: grün erledigt, gelb wartet, rot Fehler, blau in Arbeit. Die Werte stehen als Tokens in `web/src/index.css` (`ground`, `rail`, `card`, `raised`, `line`, `field`, `ink`, `muted`, `ok`, `warn`, `err`, `info`) und erfüllen WCAG AA: Text auf Karte 15,6:1, Nebentext 7,2:1, Ränder von Eingabefeldern 3,3:1, Statusfarben mindestens 6,3:1.
- **Navigation:** eine Icon-Leiste links, die beim Scrollen stehen bleibt. Beim Hovern oder per Tastatur klappt sie über den Inhalt auf und zeigt die Beschriftungen. Der Zähler offener Freigaben sitzt am Icon. Unten stehen Person, Rolle und Abmelden.
- **Icons:** `lucide-react` 1.88.0 (ISC, React 19, keine weiteren Abhängigkeiten). Freigeben und Ablehnen zeigen Icon und Text; Bearbeiten, Ändern, Anpassen, Auf- und Zuklappen nur das Icon, mit Tooltip und Namen für Screenreader. Neues Anlegen: „+ Chat“ (message-square-plus), „+ Artikel“ (book-plus); Wissen in der Leiste: brain.
- **Name:** „Betriebs-Agent“ für alles Sichtbare: Web, Titel der API, Herausgeber beim zweiten Faktor (bestehende Einträge in Authenticator-Apps behalten den alten Namen), Kommentar-Autor im Mock-Ticketsystem, Doku. Technische Namen bleiben `business-agent`/`business_agent` (Compose-Projekt, Volumes, Datenbanken, DBOS-App-Name, Images, Pfade und Dienste auf dem Server), damit Daten und Backups erreichbar bleiben.
- **Reihenfolge:** fünf Pull Requests. 1 Grundgerüst (dieser), 2 Listen als Karten mit schnellem Entscheiden, 3 Chat zweispaltig, 4 Dashboard mit verschiebbaren Kacheln (`react-grid-layout` 2.4.0, MIT), gespeicherter Anordnung im neuen Modul `dashboard`, Standards und erlaubten Kacheln je Rolle durch die Leitung und Diagrammen je Tag, 5 Wissen, Verwaltung und Anmeldung.

**Dashboard (PR 4):**
- **Kacheln:** offene Freigaben, Fehler, Vorgänge nach Ablauf, Modellkosten heute, „Wartet auf dich“, zuletzt geänderte Vorgänge, Diagramme je Tag (Vorgänge, Freigaben, Fehler, Kosten; 7 oder 30 Tage) und Schnellaktionen. Die Kosten-Kacheln gibt es nur für die Leitung, wie die Kosten der Übersicht (Entscheidung 0040).
- **Anpassen:** Der Stift schaltet in den Bearbeiten-Modus. Kacheln lassen sich am Griff verschieben und an der Ecke in der Größe ändern (`react-grid-layout` 2.4.0, MIT; mit `react-draggable`, `react-resizable`, `clsx`, `fast-equals`, `prop-types`, alle MIT). Jede Kachel hat dazu Knöpfe für vor, zurück, Größe und Ausblenden, damit das auch per Tastatur geht. Ausgeblendete Kacheln kommen über „Ausgeblendete Kacheln“ zurück. „Standard wiederherstellen“ löscht die eigene Anordnung. Unter 760 px Breite stehen die Kacheln untereinander.
- **Speichern:** Das neue Modul `dashboard` besitzt die Tabellen `dashboard.user_layouts` (eine Anordnung je Person) und `dashboard.role_defaults` (Anordnung und erlaubte Kacheln je Rolle). Ohne eigene Anordnung gilt der Standard der Rolle, ohne diesen der eingebaute. Bei mehreren Rollen zählt die stärkste: Leitung, Buchhaltung, Mitarbeiter.
- **Leitung:** Im Bearbeiten-Modus wählt sie eine Rolle, hakt deren erlaubte Kacheln an und speichert die eigene Anordnung als Standard dieser Rolle. Eine Kachel, die eine Rolle nicht mehr darf, fällt auch aus den eigenen Anordnungen heraus. Der Server prüft Raster, Doppelte, unbekannte und nicht erlaubte Kacheln.
- **API:** `GET`/`PUT`/`DELETE /api/dashboard/layout`, `GET`/`PUT /api/dashboard/roles/{role}` (nur Leitung), `GET /api/dashboard/history?days=7|30`. Die Zahlen je Tag (UTC) kommen aus `audit` (`daily_counts`) und gelten nur für die eigenen Bereiche; Kosten nur für die Leitung.
- **Datenschutz:** Die eigene Anordnung ist Teil von Export und Löschung je Person (Entscheidung 0024).
- **Weggelassen:** die Schnellaktion „+ Artikel“. Wer Artikel anlegen darf, entscheidet der Server je Bereich (Entscheidung 0047); die Startseite kennt diese Angabe nicht und würde das Recht sonst falsch nachbauen. Der Knopf bleibt auf der Seite Wissen.

**Alternativen (Dialog):** hell oder umschaltbar; eine Akzentfarbe; obere Leiste statt Seitenleiste; eigene SVG-Icons; gridstack oder Eigenbau für das Grid; Speichern der Anordnung nur im Browser; komplette Umbenennung mit Migration der Volumes und Datenbanken.

**Folgen:**
- Ein Slack-App-Manifest nach `docs/SLACK.md` heißt jetzt „Betriebs-Agent (Test)“; eine schon angelegte App behält ihren Namen, bis du ihn in Slack änderst.
- Kommentare, die schon im Mock-Ticketsystem stehen, behalten den Autor `business-agent`.
- Seiten, die erst in PR 2 bis 5 neu aufgebaut werden, haben bis dahin den neuen Look mit dem alten Aufbau.
