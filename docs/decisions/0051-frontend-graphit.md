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

**Feinschliff (07.12.2026, per Dialog):**
- **Status als Icon:** Tags zeigen nur noch ein Icon in ihrer Farbe; der Text ist Tooltip und Name für Screenreader. Ausgeführt und Abgeschlossen `circle-check`, Abgelehnt `circle-x`, an einen Menschen übergeben `user-round-arrow-left`, in Ordnung `circle-check`. Dazu nach meinem Vorschlag: wartet `clock`, freigegeben und wartet auf Ausführung `hourglass`, in Arbeit und wird ausgeführt `loader-circle`, unklar `circle-question-mark`, abgelaufen `timer-off`, zurückgezogen `undo-2`, sicher nicht ausgeführt `circle-slash`, gestört und Fehler `circle-alert`. In Detailseiten bleibt der Status Text.
- **Listen wie „Deine Chats“:** Einträge in Freigaben, Vorgängen, Wissen, Rechnungen, Abgleich und Pipelines liegen ohne Rahmen und Hintergrund im Panel und zeigen sich erst beim Hover oder Tastaturfokus als Kachel. Titel ohne Unterstrich, Größen wie bisher. Das gilt auch für künftige Listen (`ListCard`).
- **Buttons:** Zusammengehörige Knöpfe bilden eine Gruppe (`ButtonGroup`). Als Auswahl ist der aktive Knopf weiß mit schwarzer Schrift, die anderen invertiert: der Zeitraum aller vier Tagesdiagramme. Als Aktion sind alle invertiert und werden beim Hover weiß: Freigeben, Ändern, Ablehnen. Nebenaktionen wie „Anpassen“, die Schnellaktionen und „+ Artikel“ haben keinen Rahmen und werden beim Hover hellgrau. „+ Chat“, „Anfrage senden“ (mit Send-Icon) und „Rechnung hochladen“ haben Größe und Form von „Senden“.
- **Startseite:** Kacheln ohne Rahmen; nur im Bearbeiten-Modus zeigt eine Linie ihre Grenze. Das Raster hat keinen Innenabstand, damit „Anpassen“ bündig mit der obersten rechten Kachel endet.
- **Chats:** In „Deine Chats“ pulsiert rechts ein ruhiger Punkt: blau, solange die KI arbeitet, gelb, solange zu einer Nachricht eine Freigabe offen und nicht abgelaufen ist. Blau hat Vorrang. Bei „Bewegung reduzieren“ steht er still. Die Liste der API hat dafür `busy` und `waiting_approval`; `channels` fragt die Freigaben gebündelt über das Interface von `approvals` ab. Sie aktualisiert sich über die Live-Verbindung wie die anderen Listen.
- **Wissen:** Suche, Quelle und Suchknopf in einer Zeile gleicher Höhe, ohne Rahmen und sichtbare Überschriften (für Screenreader bleiben sie), mit Lupe im Feld und als Icon-Knopf.
- **Leiste unten:** Abmelden ohne Rahmen und mit dem Hover der Menüpunkte; Rollen und Bereiche auf je einer eigenen, heller lesbaren Zeile, die umbrechen darf.

**Chats und Vorgänge wie gängige KI-Chats (07.12.2026, Stufe A per Dialog, PR B `chat-pages`):**
- **Aufteilung:** Links die Liste („Deine Chats“ oder „Vorgänge“), etwa ein Fünftel der Breite; rechts der Chat oder der Vorgang. Die Seite füllt die Höhe des Fensters; die Fußzeile mit dem KI-Hinweis bleibt.
- **Liste:** Mit `panel-left-close` klappt sie zu einer schmalen Leiste ein, in der „+ Chat“ als Icon bleibt; `panel-left-open` klappt sie wieder auf. Der Zustand bleibt je Seite im Browser (`localStorage`), weil er nur ein Ja oder Nein ohne Personenbezug ist. Die Liste scrollt für sich, sichtbar nur unter dem Mauszeiger oder mit Tastaturfokus; auf Touch-Geräten immer.
- **Chat:** Ohne Rahmen, Kopf- und Trennlinien. Die eigene Nachricht steht als ruhige Blase rechts, der Text der KI ohne Rahmen direkt im Fenster; der Verlauf ist mittig und blendet oben weiter aus. Die KI-Hinweise bleiben: der Text vor der ersten Nachricht, „Hier antwortet eine KI“ über dem Chat und die Fußzeile. Ein Vorschlag zur Freigabe bleibt eine leicht abgesetzte Fläche ohne Linie.
- **Eingabe:** Eine dezente, abgerundete Box unten mittig. Enter sendet, Shift+Enter macht eine neue Zeile; das Feld wächst mit dem Text. Unten links die Modellwahl (Entscheidung 0054), unten rechts ein runder Senden-Knopf mit Pfeil. Ohne Auswahl, etwa mit dem Testmodell, fehlt das Feld.
- **Kopieren:** Unter jeder Nachricht ein Kopier-Icon; es erscheint bei Hover oder Fokus, auf Touch-Geräten immer (Nachtrag zu 0035).
- **Vorgänge:** Rechts steht ohne geöffneten Vorgang die Testanfrage als Eingabebox mit Modellwahl, weiter mit der Aufgabe `support`. Ein geöffneter Vorgang sieht aus wie bisher, mit der Liste daneben.

**Feinschliff Chat, Felder und Dropdowns (08.12.2026, deine Liste und Dialog, PR `chat-polish`):**
- **Eingabebox:**
  - Sie reicht bis direkt über die Fußzeile mit dem KI-Hinweis; die Fußzeile bleibt.
  - Ihr Rahmen ist kaum sichtbar (Farbe `line`). Mit Tastaturfokus wird er etwas heller.
  - Der Senden-Knopf ist ein Viereck mit abgerundeten Ecken.
- **Eingabefelder überall, auch Einstellungen und Anmeldung:** wie das Suchfeld der Seite Wissen, eine dunkle Fläche ohne Rahmen. Nur der Tastaturfokus zeigt einen schwachen Ring. Damit gilt die Regel oben („Eingabefelder behalten 3:1 mit `--field`“) auf deine Entscheidung nicht mehr. Erkennbar bleiben die Felder an der dunkleren Fläche, dem Platzhalter und der Beschriftung. Gemeinsame Stile: `FIELD_LOOK`, `FIELD`, `INPUT` in `web/src/work/styles.ts`.
- **Dropdowns:**
  - Zugeklappt sehen sie aus wie „Alle Quellen“ auf der Seite Wissen. Die Modellwahl im Chat bleibt klein und schlicht, abgerundet.
  - Aufgeklappt sind sie eine abgerundete dunkle Liste mit Abstand, Hover-Fläche, fett markierter Auswahl und einem Pfeil, der sich dreht.
  - Technik: `appearance: base-select` (gestaltbare Auswahlliste, nur CSS). Browser ohne diese Technik zeigen weiter ihre eigene Liste; Tastatur und Screenreader bleiben die des Browsers.
  - Verworfen: eine eigene Dropdown-Komponente (in allen Browsern gleich, aber mehr Code und eigene Tastaturbedienung).
- **Freigabe im Chat:**
  - Der unterstrichene Link „Zur Freigabe“ wird der Knopf „→ Freigabe“ (`arrow-right`) in der Gruppe Freigeben, Ändern, Ablehnen, im selben Aussehen.
  - Nach der Entscheidung steht er rechts neben „Freigegeben von …, Datum“ (ebenso neben „Mit deiner Rolle kannst du hier nicht entscheiden.“); darunter steht keiner mehr.
  - In den übrigen Nachrichten mit Freigabe, etwa „Erledigt“, ist er ein schlichter Knopf wie ein Eintrag in „Deine Chats“: ohne Unterstrich, ohne Rahmen, Hover-Fläche.

**Alternativen (Dialog):** hell oder umschaltbar; eine Akzentfarbe; obere Leiste statt Seitenleiste; eigene SVG-Icons; gridstack oder Eigenbau für das Grid; Speichern der Anordnung nur im Browser; komplette Umbenennung mit Migration der Volumes und Datenbanken.

**Folgen:**
- Ein Slack-App-Manifest nach `docs/SLACK.md` heißt jetzt „Betriebs-Agent (Test)“; eine schon angelegte App behält ihren Namen, bis du ihn in Slack änderst.
- Kommentare, die schon im Mock-Ticketsystem stehen, behalten den Autor `business-agent`.
- Seiten, die erst in PR 2 bis 5 neu aufgebaut werden, haben bis dahin den neuen Look mit dem alten Aufbau.

**Nachtrag (11.12.2026, Frontend-Runde 2, PR 1 `ui-polish`, per Dialog):**
- **Panels:** Alle Panels und die Anmeldekarte haben keinen Rahmen mehr, die Fläche allein hebt sie ab. Ebenso die vier Bereichskacheln unter Wissen.
- **Einstellungen:**
  - Die einzelnen Einstellungen stehen ohne eigene Karte bündig unter der Überschrift.
  - Das Infosymbol steht direkt hinter dem Titel.
  - „Speichern“ und „Zurücksetzen“ sehen aus wie die Schnellaktionen.
  - Der Verlauf zeigt die neuesten 20 Einträge und lädt auf Wunsch weitere.
  - „Nur zur Ansicht“ nennt das Modell jeder Aufgabe mit Namen, die ID steht als Tooltip; im Modus `scripted` heißt es „Testmodell“.
- **Vorgangsseite:** Die Antwort der KI ist formatiert wie im Chat (0035), rohes HTML bleibt Text. Codes stehen in Worten, unbekannte als „Code …“. Kosten haben deutsche Zahlen, kleine Beträge zwei gültige Stellen.
- **Startseite:**
  - Die erste Reihe der eingebauten Anordnung ist vier Zeilen hoch, die Kostenkachel ist kompakter.
  - Eigene und von der Leitung festgelegte Anordnungen behalten ihre Größen.

**Nachtrag (11.12.2026, Frontend-Runde 2, PR 3 `dashboard-tiles`, per Dialog):**
- **Währung:** Die Modellkosten der Startseite lassen sich in $ oder € zeigen.
  - Die Wahl gilt je Person und steht in einer eigenen Tabelle `dashboard.user_preferences` neben der Anordnung. „Standard wiederherstellen“ lässt sie stehen; Export und Löschung je Person umfassen sie.
  - Den Kurs pflegt ein Admin als Einstellung „Kurs: Euro je US-Dollar“, Startwert `EUR_PER_USD`. Ohne Kurs ist € gesperrt.
  - Gespeichert werden die Kosten weiter in USD, umgerechnet wird nur in der Anzeige.
- **Neue Kacheln:**
  - **Modelle im Einsatz:** heute oder 7 Tage, Leitung. Je Modell Aufrufe, fehlgeschlagene, Median der Dauer und Kosten.
  - **Systemzustand:** Leitung. Pipelines und Wissensabgleich, mit den Fehlern.
  - **Freigaben-Bilanz:** alle in den eigenen Bereichen, 7 oder 30 Tage. Freigegeben, abgelehnt, abgelaufen und der Median bis zur Entscheidung.
  - **Kosten je Aufgabe:** Leitung, 7 oder 30 Tage. Aufrufe des kostenlosen Testmodells zählen nicht als „ohne Preis“.
- **„Vorgänge nach Ablauf“:** Hinter den Zahlen stehen die gewohnten Status-Symbole statt Wörtern; das Wort bleibt Name und Tooltip.

**Nachtrag (11.12.2026, Frontend-Runde 2, PR 4 `mobile-nav`, per Dialog):**
- **Leiste unten:** Unter 768 px Breite ersetzt sie die Leiste links, die sich nur bei Hover öffnet und auf Touch-Geräten schlecht geht.
  - Unten stehen Start, Chats, Freigaben mit dem Zähler, Vorgänge und „Mehr“.
  - „Mehr“ öffnet darüber die übrigen Seiten nach Rechten, den Namen und „Abmelden“.
  - Escape oder eine neue Seite schließt die Liste.
- **Platz:** Die Seiten bekommen unten Platz für die Leiste; der Chat rechnet sie in seine Höhe ein.
- **Startseite:** Die Kacheln stehen dort schon untereinander (siehe oben), daran ändert sich nichts.
- **Erkennung:** Die Breite erkennt die App über `matchMedia`. Auf breiten Bildschirmen gibt es nur die Leiste links, auf schmalen nur die unten.

**Nachtrag (12.12.2026, PR `rename-betriebsagent`, per Chat):** Das Produkt heißt überall „Betriebsagent“, in einem Wort. Das ersetzt die Schreibweise „Betriebs-Agent“ aus dieser Entscheidung.
- **Geändert:** Web, Titel der API, Herausgeber beim zweiten Faktor, Kommentar-Autor im Mock-Ticketsystem (`betriebsagent`), Doku.
- **Bleibt:** die technischen Namen `business-agent` und `business_agent`, aus demselben Grund wie oben.
- **Folgen:** Bestehende Einträge in Authenticator-Apps, vorhandene Kommentare und eine schon angelegte Slack-App behalten den alten Namen. Eingeklappte Bereiche im Chat öffnen sich einmal wieder, weil der Schlüssel im Browser mit umbenannt ist.

**Nachtrag (13.12.2026, per Chat): Logo**
- Das Zeichen des Betriebsagenten, ein „B“ als Roboter mit Haken, ersetzt das Kästchen „BA“ in der Leiste und auf der Anmeldeseite. Es steht auch im Browser-Tab, auf dem Startbildschirm von Handys, in den READMEs und im Vorschaubild.
- In der Oberfläche ist es als SVG direkt gezeichnet (`Logo.tsx`), nicht als Bild eingebunden. So gilt weiter ohne Ausnahme, dass Seiten mit fremden Inhalten keine Bilder enthalten; das prüfen die Web-Tests.
- Im Tab wechselt es mit dem Farbschema: weiß auf dunkel, schwarz auf hell.
