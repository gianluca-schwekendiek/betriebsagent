# 0003 Python- und PostgreSQL-Version

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** DBOS und slack-bolt führen Python bis 3.14; 3.13 bekommt nur noch Sicherheitsfixes. n8n unterstützt PostgreSQL 17 und 18 (16 zur Kompatibilität), PG 19 nicht. DBOS testet in seiner CI nur PG 17 und nennt sich „compatible with any Postgres“.

**Entscheidung:** Python 3.14 (Image `python:3.14.10-slim-trixie`, `requires-python = ">=3.14,<3.15"`). PostgreSQL 18 mit pgvector 0.8.7 (`pgvector/pgvector:0.8.7-pg18-trixie`).

**Alternativen:** PG 17 (von DBOS getestet, Support bis 11/2029); PG 19 (n8n nicht unterstützt); Python 3.15 (von DBOS nicht geführt).

**Folgen:** In M3 ein eigener DBOS-Smoke-Test gegen PG 18. Mit reinen Testdaten wäre ein Wechsel auf 17 billig. Ab PG 18 liegt das Volume unter `/var/lib/postgresql`.
