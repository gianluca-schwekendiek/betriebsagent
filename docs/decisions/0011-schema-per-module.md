# 0011 Ein Postgres-Schema je Modul

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Jede Tabelle gehört genau einem Modul; DBOS (M3) und n8n (M2) legen eigene Tabellen an.

**Entscheidung:** Jedes Modul mit Tabellen hat ein eigenes Postgres-Schema mit seinem Namen (`auth.users` …) und eine eigene `MetaData`. Eine gemeinsame Alembic-Historie; `include_schemas` mit Allowlist der Modul-Schemas, `alembic_version` liegt in `public`. Ein Test prüft, dass jede Tabelle im Schema ihres Moduls liegt und Alembic jedes Schema kennt.

**Alternativen:** ein Schema mit Präfix je Modul; Zuordnung nur über den Code.

**Folgen:** Schemas werden in der Migration angelegt. Rechte je Schema sind später möglich. Rohes SQL auf fremde Schemas erkennt der Import-Lint nicht.
