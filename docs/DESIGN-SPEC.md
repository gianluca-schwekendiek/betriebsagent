# Design-Spezifikation der Web-Oberfläche

Stand: 20.12.2026 · beschreibt den umgesetzten Look „Graphit“ in `web/`

Diese Spezifikation fasst zusammen, wie die Oberfläche heute aussieht und sich verhält. Maßgeblich ist der Code; das Warum und die verworfenen Alternativen stehen in [Entscheidung 0051](decisions/0051-frontend-graphit.md) und ihren Nachträgen.

| Quelle | Inhalt |
| --- | --- |
| `web/src/index.css` | Farb-Tokens, Navigation, Dropdowns, Scroll- und Ausblend-Klassen, Raster der Startseite |
| `web/src/work/styles.ts` | gemeinsame Klassen für Felder und Knöpfe |
| `web/src/work/components.tsx` | Bausteine: `Panel`, `ListCard`, `ButtonGroup`, `StatusIcon`, `InfoTip` u. a. |
| `web/src/components/ui.tsx` | `Card`, `Button`, `TextField`, `Alert` |
| `web/src/components/AppLayout.tsx` | Rahmen der App: Leiste links, Leiste unten, Fußzeile |
| `web/src/work/chatframe.tsx` | Zweispaltige Seiten, Eingabebox, Kopieren |
| `web/src/work/labels.ts` | Status-Texte, -Farben und -Icons, Datums- und Zahlenformate |

## 1. Grundsätze

- **Komplett dunkel.** Grau- und Schwarztöne, kein heller Modus (`color-scheme: dark`).
- **Farbe nur mit Bedeutung.** Grün erledigt, Gelb wartet, Rot Fehler, Blau in Arbeit. Alles andere ist grau.
- **Fläche statt Rahmen.** Panels, Kacheln und die Anmeldekarte heben sich nur durch ihre Fläche ab. Linien (`line`) trennen nur dort, wo es nötig ist: Leiste, Eingabebox, Infotext.
- **Wenig Text.** Kurze sichtbare Texte, Details hinter dem Infosymbol (`InfoTip`). Die Pflicht-Hinweise auf die KI bleiben ausgeschrieben.
- **Keine Bilder** auf Seiten, die fremde Inhalte zeigen; das Logo ist inline als SVG gezeichnet. Die Web-Tests prüfen das.
- **Name:** „Betriebsagent“ in allem Sichtbaren.

## 2. Farben

Die Tokens stehen in `@theme` in `web/src/index.css` und sind als Tailwind-Farben nutzbar (`bg-card`, `text-muted`, `border-line` …).

| Token | Wert | Verwendung |
| --- | --- | --- |
| `ground` | `#0E0E10` | Seitenhintergrund; Schrift auf hellen Knöpfen |
| `rail` | `#0B0B0D` | Leiste links und unten |
| `card` | `#141416` | Panels, Kacheln, Anmeldekarte |
| `raised` | `#1A1A1D` | Felder, Eingabebox, eigene Chat-Blase, Hover von Listeneinträgen und Menüpunkten, aufgeklappte Dropdowns |
| `line` | `#232327` | dezente Linien, Rahmen der Eingabebox, Fugen in Knopfgruppen |
| `field` | `#6B6B74` | Hover leiser Knöpfe, Ring der Kacheln im Bearbeiten-Modus, gestrichelter Rahmen, Platzhalter im Raster |
| `ink` | `#ECECEE` | Text; Fläche des primären Knopfs |
| `muted` | `#A1A1AA` | Nebentext, Platzhalter, Icons im Ruhezustand; Hover des primären Knopfs |
| `ok` | `#4ADE80` | erledigt, in Ordnung |
| `warn` | `#FACC15` | wartet; Zähler offener Freigaben; Hinweis auf Testdaten |
| `err` | `#F87171` | Fehler, unklar; Fehlermeldungen (`Alert`) |
| `info` | `#93C5FD` | in Arbeit |

Hinterlegte Meldungen nutzen die Statusfarbe mit 10 % Deckkraft als Fläche und die volle Farbe als Schrift (`bg-err/10 text-err`, `bg-warn/10 text-warn`).

**Kontraste** (WCAG 2.x, nachgerechnet am 20.12.2026 aus den Werten oben):

| Vordergrund | auf `rail` | auf `ground` | auf `card` | auf `raised` |
| --- | --- | --- | --- | --- |
| `ink` | 16,7:1 | 16,3:1 | 15,6:1 | 14,7:1 |
| `muted` | 7,7:1 | 7,5:1 | 7,2:1 | 6,8:1 |
| `ok` | 11,3:1 | 11,1:1 | 10,6:1 | 10,0:1 |
| `warn` | 12,8:1 | 12,6:1 | 12,0:1 | 11,3:1 |
| `err` | 7,1:1 | 7,0:1 | 6,7:1 | 6,3:1 |
| `info` | 10,9:1 | 10,7:1 | 10,2:1 | 9,6:1 |
| `field` (Linien) | 3,7:1 | 3,7:1 | 3,5:1 | 3,3:1 |

Weitere Paare: `ground` auf `ink` 16,3:1 (primärer Knopf), `ground` auf `muted` 7,5:1 (dessen Hover), `ink` auf `field` 4,47:1 (Hover leiser Knöpfe).

## 3. Typografie

- **Schrift:** Systemschrift (`system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif`), keine eigene Webschrift; Code in `font-mono`.
- **Größen** (Tailwind): Seitentitel der Anmeldekarte `text-xl`, Panel-Überschrift `text-lg`, Fließtext Standard, Formulare und Listen `text-sm`, Nebentext, Hinweise und Fußzeile `text-xs`, Leiste unten und Zähler `text-[11px]`.
- **Gewichte:** Überschriften `font-semibold`, Titel von Listeneinträgen `font-medium`, Zähler `font-bold`, sonst normal.
- **Formate:** Deutsch über `Intl` mit `de-DE`: Datum und Uhrzeit mittel (`06.12.2026, 10:12:00`), Beträge in $ oder €, kleine Beträge mit zwei gültigen Stellen.

## 4. Form

- **Radien:** `rounded-md` Felder, Knöpfe, Infotexte · `rounded-lg` Panels, Listeneinträge, Menüpunkte, Senden-Knopf · `rounded-xl` Kacheln, Anmeldekarte, Dropdown-Liste, Vorschlag zur Freigabe · `rounded-2xl` Eingabebox, eigene Chat-Blase · `rounded-full` Zähler, Initialen, Status-Punkt.
- **Abstände:** Panels `p-4`, ab `sm` `p-6`; Kacheln `p-4`; Raster der Startseite 16 px Abstand, kein Innenabstand; Seiteninhalt `px-4`.
- **Breiten:** Panels und Chat höchstens `max-w-3xl`, Anmeldekarte `max-w-md`, eigene Chat-Blase höchstens 80 %.
- **Schatten** nur für Überlagerndes: aufgeklappte Leiste (`12px 0 32px` schwarz 50 %) und aufgeklappte Dropdown-Liste (`0 12px 32px` schwarz 50 %).

## 5. Navigation

**Breite Bildschirme (ab 768 px): Leiste links**
- Sticky, volle Höhe, Fläche `rail`, Linie rechts. Zu 4 rem breit, nur Icons (20 px, Strich 1,8).
- Bei Hover oder Tastaturfokus klappt sie auf 15,5 rem über den Inhalt auf (150 ms) und blendet die Beschriftungen ein (100 ms).
- Oben Logo und „Betriebsagent“. Darunter die Seiten nach Rechten, durch eine Linie getrennt die Seiten der Leitung und der Admins.
- Aktiver Eintrag `bg-raised text-ink`, übrige `text-muted`, Hover wie aktiv.
- Offene Freigaben als gelber Zähler am Icon, auch bei zugeklappter Leiste.
- Unten: Initialen im Kreis, Name, Rollen und Bereiche (je eine Zeile, darf umbrechen, `text-ink/80`), dazu „Passwort ändern“ und „Abmelden“ als Icon-Knöpfe.

**Schmale Bildschirme (unter 768 px): Leiste unten**
- Fest am unteren Rand: Start, Chats, Freigaben (mit Zähler), Vorgänge und „Mehr“, Icons 22 px mit Text darunter.
- „Mehr“ öffnet darüber die übrigen Seiten in zwei Spalten, den Namen, „Passwort“ und „Abmelden“. Escape oder ein Seitenwechsel schließt die Liste.
- Die Seiten bekommen unten 4 rem Platz.

Erkannt wird die Breite über `matchMedia('(max-width: 767px)')`; es gibt immer nur eine der beiden Leisten.

| Seite | Icon | sichtbar für |
| --- | --- | --- |
| Start | `house` | alle |
| Chats | `messages-square` | alle |
| Freigaben | `circle-check` | alle |
| Vorgänge | `clipboard-list` | alle |
| Wissen | `brain` | alle |
| Mail | `mail` | alle |
| Rechnungen | `receipt` | Bereich Finanzen |
| Pipelines | `workflow` | Leitung, Admin |
| Benchmark | `chart-column` | Leitung |
| Einstellungen | `sliders-horizontal` | Admin |

## 6. Bausteine

### Knöpfe
| Art | Aussehen | Einsatz |
| --- | --- | --- |
| Primär (`Button`) | `bg-ink text-ground`, Hover `bg-muted`; voll breit oder `small` | Anmelden, Senden, „+ Chat“, „Anfrage senden“, „Rechnung hochladen“ |
| Leise (`QUIET_BUTTON`, `SMALL_ACTION`) | `bg-raised text-ink`, Hover `bg-field`, ohne Rahmen | Nebenaktionen: „Anpassen“, Schnellaktionen, „+ Artikel“, „Speichern“ und „Zurücksetzen“ in den Einstellungen |
| Icon-Knopf | 32 px, `text-muted`, Hover `bg-raised text-ink`; Tooltip und `aria-label` | Bearbeiten, Kopieren, Liste ein- und ausklappen |
| Senden im Chat | 32 px, Viereck mit abgerundeten Ecken, primär, Pfeil `arrow-up` | Eingabebox |

**Gruppen (`ButtonGroup`, `GroupButton`):** Zusammengehörige Knöpfe stehen in einer Gruppe mit 1 px Fuge in `line` und gemeinsamen runden Ecken; `wide` verteilt sie über die Zeile.
- **Als Auswahl** (`pressed`): gewählt `bg-ink text-ground`, übrige `bg-raised`, Hover `bg-field`. Beispiel: Zeitraum 7 oder 30 Tage der Tagesdiagramme.
- **Als Aktion:** alle `bg-raised`, Hover weiß (`bg-ink text-ground`). Beispiel: Freigeben (`check`), Ändern (`pen-line`), Ablehnen (`x`), „→ Freigabe“ (`arrow-right`). Freigeben und Ablehnen zeigen Icon und Text.

### Felder
- `FIELD_LOOK`: dunkle Fläche `bg-raised` ohne Rahmen, Platzhalter `muted`. Nur der Tastaturfokus zeigt einen schwachen Ring (`ring-1 ring-muted/50`).
- `FIELD` steht auf eigener Zeile, `INPUT` darunter mit kleinem Abstand zur Beschriftung, `LABEL` ist `text-sm text-ink`. `TextField` setzt das für Formulare zusammen.
- Erkennbar sind Felder an Fläche, Platzhalter und Beschriftung. Das gilt überall, auch in Einstellungen und Anmeldung.

### Dropdowns
- Zugeklappt sehen sie aus wie ein Feld; die Modellwahl im Chat bleibt klein und transparent.
- Aufgeklappt: abgerundete dunkle Liste (`raised`, Linie `line`, Schatten) mit Abstand, Hover-Fläche `card`, fett markierter Auswahl und einem Pfeil, der sich um 180° dreht.
- Technik: `appearance: base-select`, nur CSS. Browser ohne diese Technik zeigen ihre eigene Liste; Tastatur und Screenreader bleiben die des Browsers.

### Flächen
- **`Panel`:** `card`, `rounded-lg`, Überschrift `text-lg font-semibold`, zentriert, höchstens `max-w-3xl`, ohne Rahmen.
- **`Card`:** Anmeldekarte, `card`, `rounded-xl`, `max-w-md`.
- **`ListCard`:** Eintrag einer Liste ohne Rahmen und Hintergrund. Erst bei Hover oder Tastaturfokus zeigt er sich als Kachel (`bg-raised`). Titel (`LIST_TITLE`) ohne Unterstrich. Gilt für Freigaben, Vorgänge, Wissen, Rechnungen, Abgleich, Pipelines und künftige Listen.
- **`InfoTip`:** Infosymbol (`info`, 15 px) direkt hinter dem Titel. Öffnet einen kleinen Text in `raised` mit Linie, auch per Tastatur (`details`/`summary`).
- **`Alert`:** Fehlermeldung `bg-err/10 text-err`, `role="alert"`.
- **`TestDataNote`:** gelber Hinweis, wenn das fest programmierte Testmodell geantwortet hat.

### Status
- **In Listen und Kacheln** zeigt `StatusIcon` nur ein Icon (17 px) in der Farbe des Status (`Tone`: `ok`, `warn`, `err`, `info`, `muted`). Der Text ist Tooltip und Name für Screenreader.
- **In Detailseiten** bleibt der Status Text.

| Status | Icon | Farbe |
| --- | --- | --- |
| In Arbeit, wird ausgeführt | `loader-circle` | `info` |
| Wartet (auf Freigabe oder Entscheidung) | `clock` | `warn` |
| Freigegeben, wartet auf Ausführung | `hourglass` | |
| Abgeschlossen, Ausgeführt, in Ordnung | `circle-check` | `ok` |
| An einen Menschen übergeben | `user-round-arrow-left` | `warn` |
| Unklar | `circle-question-mark` | `err` |
| Abgelehnt | `circle-x` | |
| Abgelaufen | `timer-off` | |
| Zurückgezogen | `undo-2` | |
| Sicher nicht ausgeführt | `circle-slash` | |
| Gestört, Fehler | `circle-alert` | `err` |

Ohne Eintrag in der Spalte Farbe legt die jeweilige Seite den `Tone` fest.

### Logo
Ein „B“ als Roboter mit Haken (`Logo.tsx`), inline als SVG in `currentColor`, in Leiste und Anmeldekopf 32 px. Für Browser-Tab und Startbildschirm liegen `public/logo.svg` und `public/logo-light.svg` bereit: weiß auf dunkel, schwarz auf hell.

## 7. Icons

- Satz: `lucide-react`, keine eigenen SVG-Icons außer dem Logo.
- **Icon und Text:** Freigeben, Ablehnen und Anlegen mit kurzem Text, also „+ Chat“ (`message-square-plus`) und „+ Artikel“ (`book-plus`).
- **Nur Icon,** dann immer mit Tooltip (`title`) und Namen für Screenreader (`aria-label`): Bearbeiten, Ändern und Anpassen (`pen-line`), Zuklappen (`minimize-2`), alle Werte zeigen (`maximize-2`), Kopieren (`copy`, danach `check`), Liste ein- und ausblenden (`panel-left-open`, `panel-left-close`), Passwort (`key-round`), Abmelden (`log-out`).
- Größen: Navigation 20 bis 22 px mit Strich 1,8; Status 17 px; Icon-Knöpfe 15 bis 18 px.

## 8. Seitenmuster

### Startseite
- Raster mit 12 Spalten, Zeilenhöhe 40 px, Abstand 16 px, ohne Innenabstand, damit „Anpassen“ bündig mit der obersten rechten Kachel endet (`react-grid-layout`).
- Kacheln: `card`, `rounded-xl`, ohne Rahmen.
- Bearbeiten-Modus über den Stift: jede Kachel zeigt einen Ring in `field`, lässt sich am Griff verschieben und an der Ecke in der Größe ändern. Dazu kommen Knöpfe für vor, zurück, Größe und Ausblenden, damit alles auch per Tastatur geht.
- Ausgeblendete Kacheln stehen in einem Bereich mit gestricheltem Rahmen in `field`. Der Platzhalter beim Ziehen ist `field` mit 25 % Deckkraft.
- Unter 760 px Breite stehen die Kacheln untereinander.
- Kacheln: Offene Freigaben, Fehler, Vorgänge nach Ablauf, Modellkosten heute, Wartet auf dich, Zuletzt geändert, Vorgänge/Freigaben/Fehler/Modellkosten je Tag, Schnellaktionen, Modelle im Einsatz, Systemzustand, Freigaben-Bilanz, Kosten je Aufgabe. Welche eine Person sieht, entscheidet der Server nach Rolle.

### Chats und Vorgänge (`SideLayout`)
- Links die Liste, etwa ein Fünftel der Breite (mindestens 13 rem), rechts Chat oder Vorgang; ab `lg` füllt die Seite die Fensterhöhe bis über die Fußzeile.
- Die Liste klappt zu einem 2,5 rem schmalen Streifen ein, in dem nur das Icon von „+ Chat“ bleibt. Der Zustand bleibt je Seite im Browser (`localStorage`).
- Die Liste scrollt für sich, nur unter dem Mauszeiger oder mit Tastaturfokus (`hover-scroll`); auf Touch-Geräten immer.
- In „Deine Chats“ pulsiert rechts ein ruhiger Punkt: blau (`info`), solange die KI arbeitet, gelb (`warn`), solange eine Freigabe offen ist. Blau hat Vorrang.

### Chat
- Ohne Rahmen, Kopf- und Trennlinien. Die eigene Nachricht steht als Blase rechts (`raised`, `rounded-2xl`), der Text der KI ohne Rahmen direkt im Fenster.
- Der Verlauf ist mittig, das Neueste steht unten, oben blendet er über 6 rem aus (`fade-top`).
- Jede Nachricht zeigt Absender, Datum und Uhrzeit. Darunter erscheint das Kopier-Icon bei Hover oder Fokus, auf Touch-Geräten immer.
- Ein Vorschlag zur Freigabe ist eine leicht abgesetzte Fläche (`raised` mit 60 % Deckkraft) ohne Linie, mit der Gruppe Freigeben, Ändern, Ablehnen und „→ Freigabe“.
- **Eingabebox:** abgerundete Box (`rounded-2xl`, `raised`, Linie `line`, bei Fokus etwas heller) unten mittig, direkt über der Fußzeile. Das Feld wächst bis 192 px. Enter sendet, Shift+Enter macht eine neue Zeile. Unten links die Modellwahl, unten rechts der Senden-Knopf.
- KI-Hinweise: Text vor der ersten Nachricht, „Hier antwortet eine KI“ über dem Chat, Fußzeile auf jeder Seite.

### Listen, Detailseiten, Einstellungen, Anmeldung
- **Listen:** Einträge als `ListCard` mit Status-Icon, Titel, Zeit und kurzer Vorschau.
- **Detailseiten:** Panels; der Status steht als Text; Antworten der KI formatiert wie im Chat.
- **Wissen:** Suche, Quelle und Suchknopf in einer Zeile gleicher Höhe, mit Lupe im Feld; Überschriften nur für Screenreader.
- **Einstellungen:** Einträge ohne eigene Karte bündig unter der Überschrift, Infosymbol hinter dem Titel; „Speichern“ und „Zurücksetzen“ als leise Knöpfe.
- **Anmeldung:** Kopfzeile mit Logo und Name, darunter die `Card` mit den Feldern.

## 9. Bewegung

- Leiste: Breite 150 ms, Beschriftungen 100 ms; Pfeil der Dropdowns 150 ms; Kopier-Icon blendet über `transition-opacity` ein.
- Status-Punkt im Chat: `animate-pulse`.
- Bei „Bewegung reduzieren“ (`prefers-reduced-motion`) entfallen alle Übergänge, der Punkt steht still.

## 10. Responsive

| Breite | Verhalten |
| --- | --- |
| unter 760 px | Kacheln der Startseite untereinander |
| unter 768 px | Leiste unten statt links; Chat rechnet 4 rem für die Leiste ein |
| ab `lg` | Chats und Vorgänge zweispaltig auf Fensterhöhe |
| `hover: none` | Listen scrollen immer, Kopier-Icons immer sichtbar |

## 11. Barrierefreiheit

- Kontraste siehe Abschnitt 2.
- Jeder Knopf, der nur ein Icon zeigt, hat Tooltip und `aria-label`. Status-Icons sind `role="img"` mit Namen.
- Gruppen haben `role="group"` mit Namen; Auswahlknöpfe melden `aria-pressed`, Ein- und Ausklappen `aria-expanded`.
- Die Leiste öffnet sich auch per Tastatur (`focus-within`). Das Raster der Startseite lässt sich ohne Maus bedienen.
- Visuell versteckte Überschriften (`sr-only`) halten die Struktur für Screenreader, wo das Design keine zeigt.

## 12. Pflege

- Farben nur in `@theme` in `web/src/index.css` ändern. Klassen für Felder und Knöpfe in `web/src/work/styles.ts`, Bausteine in `web/src/work/components.tsx`, keine Einzellösungen auf den Seiten.
- Eine Änderung am Design bekommt einen Nachtrag in Entscheidung 0051 und eine Anpassung dieser Spezifikation.
