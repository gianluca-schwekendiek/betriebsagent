# 0004 Datenbankzugriff

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** CLAUDE.md legt den Datenbankzugriff nicht fest. DBOS bringt SQLAlchemy und psycopg 3 ohnehin als Pflicht-Abhängigkeiten mit.

**Entscheidung:** SQLAlchemy 2.1 ORM, asynchron, mit psycopg 3 (`postgresql+psycopg`). Typisierte Modelle über `Mapped[...]`; Migrationen mit Alembic.

**Alternativen:** SQLAlchemy 2.0.58 (von DBOS getestet), SQLAlchemy Core ohne ORM, psycopg direkt mit eigenem SQL, asyncpg (ohne Typen).

**Folgen:** psycopg async läuft unter Windows nicht mit der Proactor-Event-Loop; deshalb laufen Backend und Tests im Linux-Container (0006). DBOS selbst testet noch mit SQLAlchemy 2.0; das prüft M3.
