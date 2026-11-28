# 0010 Paket app/core

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Alle Module brauchen Settings, Datenbankzugang und Logging; CLAUDE.md listet dafür kein Modul.

**Entscheidung:** `backend/app/core` als gemeinsame Infrastruktur ohne Tabellen und ohne Fachlogik, von allen Modulen importierbar. `core` importiert kein Fachmodul; das prüft der Contract `core-independent` in import-linter. CLAUDE.md ist entsprechend ergänzt.

**Alternativen:** kein Kern, Settings und DB-Sitzung werden vom Einstiegspunkt injiziert (mehr Verdrahtung).

**Folgen:** Neue gemeinsame Bausteine gehören nur dann in `core`, wenn sie keine Fachlogik und keine Tabellen enthalten.
