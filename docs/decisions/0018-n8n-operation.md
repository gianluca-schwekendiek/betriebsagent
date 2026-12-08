# 0018 Betrieb von n8n

Datum: 28.11.2026 · Status: angenommen · Meilenstein 2

**Kontext:** M2 bringt n8n (Entscheidung 0014). Pipelines liegen als JSON im Repo, der Agent ruft Webhooks im Compose-Netz auf.

**Entscheidung:**
- n8n 2.49.8 mit eigener Datenbank und Rolle `n8n`.
- Ein Einmal-Dienst `n8n-import` importiert bei jedem Start die Credentials mit festen IDs. Workflows importiert und publiziert er nur, wenn sie vom Stand in n8n abweichen (Entscheidung 0017).
- Editor unter `https://n8n.localhost:8443`; Webhook- und Form-Pfade sind in Caddy gesperrt.
- Nodes per Whitelist (`NODES_INCLUDE`): kein Code-Node, keine KI-Nodes.
- KI-Assistent und KI-Agents von n8n sind abgeschaltet (`N8N_DISABLED_MODULES=instance-ai,agents`). Ob andere aktive Module Modelle aufrufen können, ist noch offen.
- Kein Task-Runner-Sidecar, solange kein Code-Node erlaubt ist.
- Owner-Konto richtest du beim ersten Aufruf ein; Steuerung per Umgebung wird in M9 geprüft.

**Alternativen:** Runner-Sidecar `n8nio/runners` (Token nur als Klartext im Environment, da kein `_FILE`); Owner per `N8N_INSTANCE_OWNER_*` (bcrypt-Hash im Init-Schritt nötig); manueller Import.

**Folgen:** Zugangsdaten zu Fremdsystemen liegen nur in n8n (Volume und Datenbank `n8n`); `docker compose --profile tools down -v` löscht sie. Neue Nodes brauchen eine Änderung der Whitelist und dieser Notiz.

**Nachtrag (08.12.2026, dein Dialog zu PR E `ticket-knowledge`):** Die Whitelist enthält jetzt auch `n8n-nodes-base.splitOut`. Der Knoten teilt nur eine Liste in einzelne Einträge, ohne Code und ohne KI. Die Ticket-Listen von Jira und Zammad brauchen ihn, um je Ticket Kommentare bzw. Artikel nachzuladen. Der Test der erlaubten Knoten (`test_pipelines.py`) kennt ihn ebenfalls.
