# Claude über Google Vertex AI (Entscheidung 0062)

Neben AWS Bedrock kann die App Claude-Modelle über Google Vertex AI aufrufen. Jede Aufgabe, die Chat-Wahl und der Benchmark nehmen ein erlaubtes Modell eines der beiden Anbieter. Embeddings bleiben bei Bedrock.

- **Modelle:** `vertex:eu:claude-opus-5-5`, `vertex:eu:claude-sonnet-5-5`, `vertex:eu:claude-haiku-5-5`.
- **Regel:** nur der Endpunkt `eu`, der nur EU-Staaten nutzt. `global`, `us` und Einzelregionen lehnt die App beim Start ab.
- **Kosten:** 10 % Aufschlag gegenüber `global`; die App rechnet ihn ein. Die Tagesgrenze zählt Bedrock und Vertex zusammen.
- **Anmeldung:** lokal mit deinem Google-Konto über Application Default Credentials (ADC) oder, wenn dein Projekt es erlaubt, mit dem Schlüssel eines Dienstkontos; auf dem Server mit dem Server-Zertifikat (Abschnitt 4).

## 1. Im Google-Cloud-Projekt (einmalig, in der Google Cloud Console)

1. **Vertex AI API** (`aiplatform.googleapis.com`) im Projekt aktivieren. Das Projekt braucht eine Abrechnung.
2. **Model Garden:** Claude Opus 5.5, Sonnet 5.5 und Haiku 5.5 je einzeln aktivieren und die Bedingungen von Anthropic annehmen. Dafür braucht dein Konto die Rolle *Consumer Procurement Entitlement Manager*.
3. **Kontingente** unter IAM & Admin → Quotas (https://console.cloud.google.com/iam-admin/quotas):
   - Am 11.12.2026 stand in deinem Projekt `eu_multi_region_online_prediction_requests_per_base_model` für `anthropic-claude-haiku`, `-sonnet` und `-opus` auf 0. Jeder Aufruf kam als 429 zurück, die App meldete `model_rate_limit`. Die Standardwerte der Doku (etwa 1.000 Anfragen je Minute für Opus 5.5) galten dort nicht.
   - Eine Erhöhung beantragst du mit **Edit quotas** für diese Zeilen.
   - **Stand 13.12.2026:** Google hat die Erhöhung auf 10 Anfragen je Minute zweimal sofort abgelehnt, weil dem Abrechnungskonto die Historie fehlt. Der Weg über Vertex AI ruht deshalb. Ein neuer Antrag lohnt sich mit mehr Historie oder über den Vertrieb von Google.
   - Ungeprüft: ob auch Kontingente für Tokens je Minute auf 0 stehen.
4. **Datenschutz:**
   - Das Protokoll von Anfragen und Antworten bleibt aus (Standard).
   - Prompt-Caching, Websuche und Batch nutzt die App nicht.
   - Eine ZDR-Anmeldung ist für diese Claude-Modelle laut Google nicht nötig.

## 2. Lokal

### 2a. Mit deinem Google-Konto (ADC), am 10.12.2026 gewählt

Dein Projekt sperrt Schlüssel für Dienstkonten. Deshalb meldet sich die App lokal mit deinem Konto an.

1. Dein Konto braucht im Projekt die Rolle **Vertex AI User** (`roles/aiplatform.user`). Als Owner hast du sie schon.
2. **Anmelden,** in PowerShell im Projektordner:

   ```powershell
   docker compose run --rm vertex-login
   ```

   - **Ablauf:** gcloud (Image `google-cloud-cli` 594.0.0, Apache-2.0) läuft nur in diesem Container. Es zeigt einen Link; den öffnest du im Browser, meldest dich an und fügst den Code wieder ein.
   - **Ablage:** Die Zugangsdaten landen direkt im Volume `vertex_secrets`, nur für den API-Nutzer lesbar, nie auf deiner Festplatte. Ausgegeben wird nichts davon.
   - **Rechte:** Das Token darf alles, was dein Konto in all deinen Projekten darf (Scope `cloud-platform`). Die App nutzt es nur für Vertex AI im Projekt aus `VERTEX_PROJECT`.
   - **Löschen:** `docker compose run --rm vertex-key delete` löscht die Zugangsdaten.
   - **Ungeprüft:** ob Vertex AI mit Nutzer-Zugangsdaten ohne Quota-Projekt in der Datei auskommt. Das SDK sendet nur das Token, das Projekt steht in jeder Anfrage. Das zeigt `vertex-check` beziehungsweise der erste Aufruf.

### 2b. Mit dem Schlüssel eines Dienstkontos (wenn dein Projekt Schlüssel erlaubt)

1. **IAM & Admin → Service Accounts → Create:** Name nach Wahl, Rolle **Vertex AI User**.
2. Beim Dienstkonto **Keys → Add key → JSON**. Google lädt die Datei herunter.
   - Google rät von solchen Schlüsseln ab.
   - In Organisationen, die nach dem 03.05.2024 angelegt wurden, sperrt eine Richtlinie das Erzeugen ab Werk.
3. **Schlüssel ablegen,** danach die Datei löschen:

   ```powershell
   Get-Content <Pfad zur JSON-Datei> -Raw | docker compose run --rm -T vertex-key
   Remove-Item <Pfad zur JSON-Datei>
   ```

   Das Werkzeug läuft ohne Netz, prüft die Datei und gibt nur das Projekt aus, nie den Schlüssel. Eingetippt nimmt es nichts an. Es ersetzt die Daten aus 2a.

### 2c. Danach in beiden Fällen

1. **`.env`,** zum Beispiel:

   ```
   AGENT_MODEL_MODE=live
   VERTEX_PROJECT=<Projekt-ID>
   AGENT_ALLOWED_MODELS=eu.anthropic.claude-haiku-4-5-20251001-v1:0,vertex:eu:claude-sonnet-5-5
   AGENT_MODEL_INVOICE=vertex:eu:claude-sonnet-5-5
   AGENT_DAILY_COST_LIMIT_USD=2
   ```

2. **`api` neu starten und prüfen:**

   ```powershell
   docker compose up -d --wait --no-deps --force-recreate api
   docker compose exec api python -m app.agent.cli vertex-check
   ```

   `vertex-check` holt ein Token, ruft aber kein Modell auf. Es nennt Projekt, Art der Anmeldung (ohne Konto), Ort und die Vertex-Modelle der Aufgaben. Ein Schlüssel aus einem anderen Projekt als `VERTEX_PROJECT` ist ein Fehler.

## 3. Benchmark

Ein Vertex-Modell kommt wie jedes Modell erst nach einem Benchmark-Lauf in `AGENT_ALLOWED_MODELS` (Entscheidung 0041). Der Lauf braucht das Modell in `BENCHMARK_MODELS` und ein gesetztes `VERTEX_PROJECT`. Die Schätzung enthält den Aufschlag.

## 4. Server mit dem Zertifikat (Workload Identity Federation mit X.509)

Der Server meldet sich mit demselben Zertifikat an wie bei AWS ([`OPERATIONS.md`](OPERATIONS.md), Abschnitt 3). `compose.prod.yml` setzt `VERTEX_AUTH=workload_identity`. Die Schritte bei Google stehen in deren Doku: [Workload Identity Federation with X.509 certificates](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-x509-certificates).

1. **Pool** anlegen, Ort `global`.
2. **Provider vom Typ X.509** im Pool:
   - Trust Store: das CA-Zertifikat aus `aws-identity init` als Trust Anchor
   - Zuordnung: `google.subject=assertion.subject.dn.cn`, also der Name aus `init --name`
3. **Recht** für den Principal `principal://iam.googleapis.com/projects/<Projektnummer>/locations/global/workloadIdentityPools/<Pool>/subject/<Name>`: Rolle **Vertex AI User** im Projekt.
   - Ungeprüft: ob Vertex den Principal direkt annimmt.
   - Wenn nicht, bekommt er stattdessen das Recht, ein Dienstkonto zu nutzen (*Workload Identity User*). Dieses Dienstkonto gibst du dann mit `--service-account` an.
4. **Konfiguration schreiben, `api` neu starten, prüfen:**

   ```bash
   docker compose run --rm aws-identity configure-google --provider projects/<Projektnummer>/locations/global/workloadIdentityPools/<Pool>/providers/<Provider>
   docker compose up -d --wait --no-build --force-recreate api
   docker compose exec api python -m app.agent.cli vertex-check
   ```

   Die Dateien in `vertex_secrets` enthalten keinen Schlüssel, nur Pfade und Namen. `aws-identity renew` erneuert das Zertifikat für AWS und Google zugleich.

## 5. Fehlerbilder

| Meldung | Ursache und Abhilfe |
| --- | --- |
| `invalid settings: vertex_project must be set …` | `VERTEX_PROJECT` fehlt, obwohl ein Vertex-Modell erlaubt ist. |
| `invalid settings: … must stay in the EU` | Ein Vertex-Modell mit anderem Ort als `eu` oder ohne die Form `vertex:eu:claude-…`. |
| `no Vertex credentials` | Lokal fehlen die Zugangsdaten: Abschnitt 2a oder 2b. |
| `key: belongs to another project than VERTEX_PROJECT` | Schlüssel und `VERTEX_PROJECT` passen nicht zusammen. |
| `token: RefreshError` | Google lehnt die Anmeldung ab: Zugriff deines Kontos widerrufen oder abgelaufen (dann `vertex-login` erneut), Schlüssel gelöscht oder Dienstkonto deaktiviert, auf dem Server Zertifikat abgelaufen oder Pool falsch eingerichtet. |
| Vorgang mit `model_authentication` | Modell im Model Garden nicht aktiviert oder Rolle fehlt. |
| Vorgang mit `model_not_found` | Modell-ID falsch oder am Ort `eu` nicht verfügbar. |
| Vorgang mit `model_rate_limit` | Kontingent erschöpft; die App versucht es nicht erneut, ein Mensch übernimmt. |
