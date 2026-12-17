# 0045 Anmeldung bei AWS im Betrieb

Datum: 04.12.2026 · Status: angenommen · Meilenstein 9 · ergänzt 0023

**Kontext:** Die API meldet sich bisher mit einem langfristigen Bedrock-API-Key an (0023). AWS empfiehlt solche Keys nur zum Ausprobieren. Für Server außerhalb von AWS nennt AWS in den Best Practices IAM Roles Anywhere: kurzlebige Credentials gegen ein Zertifikat, mit eigener CA ohne Zusatzkosten.

**Entscheidung (Variante A1 der Stufe A, Abhängigkeit am 04.12.2026 freigegeben):**
- `BEDROCK_AUTH` legt den Weg fest: `api_key` (Standard, lokal) oder `roles_anywhere` (Server, gesetzt in `compose.prod.yml`). Modelle, Embeddings und `bedrock-check` nutzen dafür denselben Zugang in `app/agent/aws.py`.
- **`roles_anywhere`:**
  - boto3 liest das Profil `bedrock` aus `AWS_CONFIG_FILE`. Dessen `credential_process` ist `aws_signing_helper`.
  - Eine Session je Prozess: boto3 ruft den Helfer erst kurz vor Ablauf der Credentials wieder auf. Jeder Aufruf hat einen Versuch, wie mit dem Key.
- **Helfer:**
  - `aws_signing_helper` 1.8.6, Apache-2.0, im Image von `api` für amd64 und arm64.
  - Der Build lädt ihn von `rolesanywhere.amazonaws.com` und prüft ihn mit der SHA-256 aus der Doku von AWS (`ops/aws/fetch_signing_helper.py`).
  - Signiert sind laut AWS nur die Builds für Darwin und Windows.
- **Identität des Servers:**
  - Das Werkzeug `aws-identity` (`ops/aws/identity.py`) läuft ohne Netz. Es erzeugt eine eigene CA (EC P-256, 10 Jahre) und das Zertifikat des Servers (1 Jahr, Annahme). Es erneuert das Zertifikat und schreibt das Profil.
  - Den Schlüssel der CA bindet nur dieses Werkzeug ein (Volume `aws_ca`). `api` liest nur Zertifikat, Schlüssel und Profil des Servers, und zwar nur lesend (`aws_secrets`).
  - ARNs nimmt das Werkzeug nur aus EU-Regionen an.
- **Auf der Seite von AWS:**
  - ein Trust Anchor mit dem Zertifikat der CA
  - eine Rolle mit den Rechten für Bedrock, die nur dieser Trust Anchor und der Name des Servers im Zertifikat annehmen dürfen
  - ein Profil
  - Die Schritte stehen in `docs/OPERATIONS.md`.

**Alternativen:**
- A2: IAM-Nutzer mit Access Key und Rotation. Einfacher, aber ein langfristiger Schlüssel; laut AWS nur für Workloads, die keine Rolle nutzen können.
- A3: den Bedrock-API-Key wie bisher, laut AWS nur zum Ausprobieren.
- AWS Private CA statt eigener CA: kostet monatlich.
- Der Modus `serve` des Helfers als lokaler Endpunkt: ein zusätzlicher Prozess im Container.

**Folgen:**
- **Erneuerung:** Das Zertifikat des Servers läuft nach einem Jahr ab. Dann `aws-identity renew` und `api` neu starten; `aws-identity status` zeigt das Ablaufdatum. Ohne Erneuerung schlagen die Modellaufrufe fehl, und ein Mensch übernimmt.
- **Nach einem Einbruch in den Server:** eine neue CA mit `init --force` erzeugen, den Trust Anchor in AWS ersetzen und den alten löschen.
- **Lokal** bleibt der Key, damit Entwicklung und Benchmark ohne Server gehen.
- **Ungeprüft:** der Weg über AWS bis zum ersten echten Aufruf auf dem Server (Stopp 9). Lokal geprüft sind der Helfer im Image und die Kette `credential_process` mit einem Ersatz-Skript.

**Nachtrag (10.12.2026, Entscheidung 0062):** Dasselbe Server-Zertifikat meldet die API auch bei Google an (Workload Identity Federation mit X.509). `aws-identity configure-google` schreibt die Konfiguration nach `vertex_secrets`. `renew` erneuert das Zertifikat für beide Anbieter.

**Nachtrag (17.12.2026, per Dialog): Helfer aus dem Quelltext**
- Der Bau von `api` übersetzt `aws_signing_helper` 1.8.7 aus dem Quelltext seines Releases, für die Architektur des Baus und mit den Flags aus dem Makefile von AWS. Werkzeug ist `golang:1.27.5-trixie` (BSD-3-Clause), per Digest fixiert und nur in der Build-Stufe.
- Die Quellen prüft die Prüfsummendatenbank von Go statt der SHA-256 aus der Doku von AWS. `ops/aws/fetch_signing_helper.py` und sein Test entfallen; die Build-Stufe ruft `aws_signing_helper version` auf.
- So halten wir Go und die Go-Module des Helfers selbst aktuell, ohne auf ein Release von AWS zu warten. `golang.org/x/net` steht deshalb über dem Stand des Releases, mit ihm `x/crypto`, `x/sys` und `x/term`.
- **Alternative:** das fertige Programm von AWS wie bisher. Jede Aktualisierung wartet dann auf ein Release.
- **Ungeprüft:** die Anmeldung auf dem Server mit dem neu gebauten Helfer; sie folgt nach dem Deploy mit `bedrock-check`.
