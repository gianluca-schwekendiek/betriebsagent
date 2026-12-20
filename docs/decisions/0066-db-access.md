# 0066 Datenbank des Servers mit DBeaver lesen

Datum: 18.12.2026 · Status: angenommen · ergänzt 0007 und 0042

**Kontext:** Du willst jederzeit mit DBeaver in die Datenbank des Servers schauen. `postgres` hängt nur im internen Netz `backend` (Nachtrag zu 0007); ein internes Netz lässt keinen Zugriff von außerhalb des Docker-Hosts zu ([Docker-Doku](https://docs.docker.com/engine/network/drivers/bridge/)), also auch keinen veröffentlichten Port.

**Entscheidung (Dialoge vom 18.12.2026):**
- **Nur auf dem Server**, lokal nicht.
- **Proxy `db-access`, dauerhaft an:** ein kleines Python-Skript (`ops/dbaccess/proxy.py`) im Image von `api`, ohne neue Abhängigkeit. Es hängt in `backend` und im eigenen Netz `db_edge` und reicht Bytes unverändert an `postgres` weiter. Compose veröffentlicht den Port nur auf `127.0.0.1:5432` des Servers; erreichbar ist er nur über einen SSH-Tunnel, wie der n8n-Editor. Höchstens vier Verbindungen; das Log nennt nur Anzahlen.
- **Rolle `reader`, nur lesend:**
  - `CONNECT` auf `business_agent` und `business_agent_dbos`, keine weitere Datenbank.
  - `SELECT` auf alle Schemas der Anwendung außer `auth` (Passwort-Hashes, zweiter Faktor, Sitzungen), auch auf spätere Tabellen und Schemas (Migration 0034). Im Schema `dbos` vergibt `db-bootstrap` die Rechte bei jedem Start.
  - Das Passwort erzeugt `init-secrets` (`reader_db_password`); PostgreSQL prüft es, nicht der Proxy.

**Alternativen:** `postgres` zusätzlich ins Netz `default` (weniger Teile, aber ein Weg ins Internet für die Datenbank); der Proxy nur auf Abruf (jedes Mal von Hand zu starten); der Superuser `postgres` statt einer Rolle nur zum Lesen.

**Folgen:**
- Lesezugriffe aus DBeaver stehen nicht im Audit der Anwendung.
- Ein Neustart von `postgres` oder `db-access` trennt die Verbindung; DBeaver verbindet sich neu.
- Die Einrichtung steht in [OPERATIONS.md](../OPERATIONS.md), Abschnitt 9.
