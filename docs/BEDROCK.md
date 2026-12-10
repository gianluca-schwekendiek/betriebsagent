# AWS Bedrock für den Test in Meilenstein 3 vorbereiten

Stand: 30.11.2026. „Du“ meint den Projektinhaber. Quelle ist die AWS-Doku, die Menünamen stehen wie in deren englischer Fassung.

Seit dem 10.12.2026 gibt es Claude auch über Google Vertex AI (Entscheidung 0062, [`VERTEX.md`](VERTEX.md)). Die Einstellungen heißen jetzt `AGENT_MODEL`, `AGENT_MODEL_<AUFGABE>` und `AGENT_ALLOWED_MODELS`, der Modus `live`. Die alten Namen in diesem Dokument gelten weiter.

- Am 02.12.2026 getestet: Anmeldung, kurzlebiger Schlüssel, `bedrock-check`, die Policy in Abschnitt 2 und ein vollständiger Lauf mit Claude Haiku 4.5 (Abschnitt 6). Haiku 5.5 scheiterte am Kontingent, siehe „Bekannte Hürden“. Am selben Tag mit einem langfristigen Schlüssel (Abschnitt 4) für die Aufgabe `triage` getestet.
- **Nie in den Chat, ins Repo oder in `.env`:** Passwörter, Schlüssel und MFA-Codes. Auch die Konto-ID wird dort nicht gebraucht.
- **Jetzt erledigen:** Abschnitte 1 bis 3. **Erst am Testtag:** Abschnitte 4 und 5, sonst ist der Schlüssel schon abgelaufen.

| Angabe für die App | Wert | Geheim? |
| --- | --- | --- |
| Region | `eu-central-1` (Frankfurt) | nein |
| Modell | `eu.anthropic.claude-haiku-5-5` (vorläufig) | nein |
| Kurzlebiger Bedrock-API-Schlüssel | entsteht erst am Testtag | **ja** |

## 1. Konto und Zahlungsart

1. **Konto anlegen (falls noch keins da ist):** Öffne [Sign up for AWS (advanced)](https://signin.aws.amazon.com/signup?request_type=register) und folge der [Anleitung](https://docs.aws.amazon.com/accounts/latest/reference/getting-started.html).
   - Nimm nicht „Sign up for AWS (new)“. Laut [Vergleich](https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html) fehlen dort AWS Marketplace und die freie Regionswahl.
   - Hast du schon ein „new“-Konto, frag nach, bevor du etwas umstellst.
2. **Tarif wählen:** Der [Free plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) schließt bestimmte Marketplace-Angebote aus. Im Paid plan sind alle Dienste verfügbar. Er kostet Geld, sobald das Guthaben verbraucht ist oder für einen Dienst nicht gilt. Nicht bekannt ist, ob Claude im Free plan läuft und ob das Guthaben für Claude gilt. Die Wahl triffst du.
3. **Root-Nutzer absichern:** Melde dich als Root-Nutzer an. Klicke oben rechts auf den Kontonamen, dann auf **Security credentials** und unter **Multi-Factor Authentication (MFA)** auf **Assign MFA device** ([Anleitung](https://docs.aws.amazon.com/IAM/latest/UserGuide/enable-virt-mfa-for-root.html)). Lege keine Access Keys an.
4. **Konto-ID notieren:** Auf derselben Seite steht unter **Account details** die **AWS account ID**. Du brauchst sie in Abschnitt 2.
5. **Zahlungsart prüfen:** Das geht unter [Payment preferences](https://console.aws.amazon.com/billing/home#/paymentpreferences). Sie muss für AWS Marketplace gültig sein.
6. **Kostenwarnung einrichten:** Öffne [Billing and Cost Management](https://console.aws.amazon.com/cost-management/). Weiter mit **Budgets** → **Create budget** → **Use a template (simplified)** → **Monthly cost budget** ([Anleitung](https://docs.aws.amazon.com/cost-management/latest/userguide/budget-templates.html)). Den Betrag legst du fest, zum Schluss **Create budget**.
   - Filtere nicht nur nach „Amazon Bedrock“, denn Claude wird über AWS Marketplace abgerechnet.
   - Das Budget warnt nur. Verlass dich nicht darauf, dass es weitere Kosten verhindert.

## 2. IAM-Nutzer mit wenigen Rechten

AWS empfiehlt für Menschen befristete Zugangsdaten. Für diesen einen Test genügt als einfachere Lösung ein IAM-Nutzer mit MFA und **ohne Access Keys**. Richte ihn mit einer Admin-Identität ein. Gibt es noch keine, geht es einmalig als Root-Nutzer. Für alltägliche Aufgaben soll Root laut AWS nicht verwendet werden.

### Policy anlegen

1. Öffne die [IAM-Konsole](https://console.aws.amazon.com/iam/) und wähle **Policies** → **Create policy** → **JSON** ([Anleitung](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_create-console.html)).
2. Ersetze den vorhandenen Text durch die Policy unten. Ersetze darin `KONTO_ID` an **drei** Stellen durch deine Konto-ID.
3. Behebe angezeigte Fehler und wähle **Next**. Gib als Namen `bedrock-haiku-eu-test` ein und wähle **Create policy**.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InvokeEuProfile",
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:eu-central-1:KONTO_ID:project/*"
      ]
    },
    {
      "Sid": "InvokeModelOnlyThroughEuProfile",
      "Effect": "Allow",
      "Action": "bedrock:InvokeModel",
      "Resource": [
        "arn:aws:bedrock:eu-central-1::foundation-model/anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:eu-north-1::foundation-model/anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:eu-south-1::foundation-model/anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:eu-south-2::foundation-model/anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:eu-west-1::foundation-model/anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:eu-west-3::foundation-model/anthropic.claude-haiku-5-5"
      ],
      "Condition": {
        "StringEquals": {
          "bedrock:InferenceProfileArn": "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.anthropic.claude-haiku-5-5"
        }
      }
    },
    {
      "Sid": "UseShortTermApiKeys",
      "Effect": "Allow",
      "Action": "bedrock:CallWithBearerToken",
      "Resource": "*",
      "Condition": { "StringEquals": { "bedrock:bearerTokenType": "SHORT_TERM" } }
    },
    {
      "Sid": "SubscribeOnlyThroughBedrock",
      "Effect": "Allow",
      "Action": "aws-marketplace:Subscribe",
      "Resource": "*",
      "Condition": { "StringEquals": { "aws:CalledViaLast": "bedrock.amazonaws.com" } }
    },
    {
      "Sid": "ManageSubscriptionOnce",
      "Effect": "Allow",
      "Action": ["aws-marketplace:Unsubscribe", "aws-marketplace:ViewSubscriptions"],
      "Resource": "*"
    },
    {
      "Sid": "CreateAgreementOnce",
      "Effect": "Allow",
      "Action": "bedrock:CreateFoundationModelAgreement",
      "Resource": "*"
    }
  ]
}
```

- Die sechs Regionen sind laut [Modellkarte](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-5-5.html) die Ziele des EU-Profils, wenn es von Frankfurt aus aufgerufen wird.
- Keine Bedingung `aws-marketplace:ProductId` bei `Subscribe`: Laut [Service Authorization Reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsmarketplace.html) gilt sie für diese Aktion nicht. Im Test hat sie das Abo verhindert. `aws:CalledViaLast` erlaubt das Abo nur, wenn Bedrock es auslöst.
- `project/*` ist enthalten, weil AWS auch Rechte am Standardprojekt verlangt und dessen ARN nicht bekannt ist.
- Streaming ist nicht erlaubt, weil die App ein festes Token-Limit setzen soll.
- Die letzten drei Blöcke (`SubscribeOnlyThroughBedrock`, `ManageSubscriptionOnce`, `CreateAgreementOnce`) entfernst du, sobald das Abo besteht (siehe „Bekannte Hürden“).
- Meldet der Test `AccessDeniedException`, erweitere die Rechte nicht auf Verdacht. Zuerst wird die Ursache geklärt.

### Nutzer anlegen

Die Schritte folgen der [AWS-Anleitung für einen Notfallnutzer](https://docs.aws.amazon.com/IAM/latest/UserGuide/getting-started-emergency-iam-user.html). **Zwei Dinge übernimmst du daraus nicht:** die Rechte `AdministratorAccess` und das Entfernen des Passwort-Häkchens.

1. Wähle in der IAM-Konsole **Users** → **Create user** und gib als Namen `bedrock-test` ein.
2. Wähle **Provide user access to the AWS Management Console** und danach **I want to create an IAM user**.
3. Wähle **Autogenerated password**. Das Häkchen bei **User must create a new password at next sign-in (recommended)** bleibt gesetzt. Geh dann weiter zu **Set permissions**.
4. Wähle **Add user to group** → **Create group** und gib als Gruppennamen `bedrock-test` ein.
5. Wähle unter **Permissions policies** nur diese beiden Einträge aus:
   - `bedrock-haiku-eu-test`
   - `AmazonBedrockReadOnly` (für die Bedrock-Konsole)
6. Wähle **Create user group**, dann die neue Gruppe, danach **Next** und **Create user**.
7. Bewahre Anmeldeadresse, Nutzername und Passwort sicher auf, zum Beispiel in einem Passwortmanager. Wenn du die CSV-Datei herunterlädst, lösche sie danach.

### MFA einrichten

Wähle **Users** → `bedrock-test` → **Security Credentials** → **Assign MFA device**. Für eine Authenticator-App wählst du **Authenticator app** ([Anleitung](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_mfa_enable_virtual.html)). AWS empfiehlt Passkeys oder Sicherheitsschlüssel, wenn du sie nutzen kannst.

## 3. Lizenzbedingungen

1. Lies auf der Seite [Bedingungen für Drittanbieter-Modelle](https://aws.amazon.com/legal/bedrock/third-party-models/) den Abschnitt **Anthropic** (am 30.11.2026 in der Fassung vom 18.08.2025) und dazu die [AWS Service Terms](https://aws.amazon.com/service-terms/).
2. Laut Anthropic sind die Dienste nicht für Verbraucher gedacht. Für Kunden im EWR ist Anthropic Ireland, Limited der Vertragspartner. Ob das zu deiner Nutzung passt, musst du selbst prüfen, im Zweifel mit rechtlichem Rat.
3. **Rufe das Modell noch nicht auf, auch nicht im Playground.** Mit dem ersten Aufruf stimmst du den Bedingungen zu. Dieser Aufruf folgt erst im Test, nach deiner Freigabe. Die Freischaltung kann danach bis zu 15 Minuten dauern.
4. Das Anthropic-Formular zum Verwendungszweck verlangt AWS [nur für Modelle vor Claude Opus 4.7](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html). Annahme: Für Haiku 5.5 ist es nicht nötig.

## 4. Erst am Testtag: Schlüssel erzeugen

1. Melde dich als Nutzer `bedrock-test` an und öffne die [Bedrock-Konsole](https://console.aws.amazon.com/bedrock).
2. Stelle zuerst die Region `eu-central-1` (Frankfurt) ein. Der Schlüssel gilt nur in der Region, in der er erzeugt wurde.
3. Wähle **API keys** → **Short-term API keys** → **Generate short-term API keys** ([Anleitung](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-generate.html)). Der Schlüssel gilt höchstens 12 Stunden und nur bis zum Ende der Konsolensitzung.
4. Öffne ein **eigenes PowerShell-Fenster** im Projektordner, nicht Claude Code. Starte dort die verdeckte Eingabe, füge den Schlüssel ein und drücke Enter. Beim Einfügen ist nichts zu sehen:

   ```powershell
   docker compose run --rm bedrock-key
   ```

   Der Schlüssel liegt danach im Docker-Volume `bedrock_secrets`. Von den laufenden Diensten bindet nur `api` es ein, und zwar nur lesend.
5. Prüfe den Zugang. Der Befehl ruft kein Modell auf. Er zeigt Region, Zielregionen des Profils und, falls lesbar, die Datenaufbewahrung, aber nie den Schlüssel:

   ```powershell
   docker compose exec api python -m app.agent.cli bedrock-check
   ```

   Nur bei `result: all destinations are in the EU` geht es weiter, und auch dann erst nach deiner Freigabe für den ersten Modellaufruf. Bei jedem anderen Ergebnis: anhalten und die Ursache klären.

### Langfristiger Schlüssel für eine Testphase (seit 02.12.2026)

Ein kurzlebiger Schlüssel gilt höchstens 12 Stunden. Wer mehrere Tage testen will, kann einen langfristigen Schlüssel mit Ablaufdatum nutzen. AWS empfiehlt ihn nur zum Ausprobieren ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys.html)); für den Echtbetrieb ist er nicht gedacht.

Laut AWS legt ein langfristiger Schlüssel einen **eigenen IAM-Nutzer** an. Daran hängt zunächst `AmazonBedrockLimitedAccess`, das weiter reicht als `bedrock-haiku-eu-test` ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-generate.html)). Deshalb tauschst du die Rechte sofort aus:

1. Bedrock-Konsole, Region `eu-central-1`: **API keys** → **Long-term API keys** → **Generate long-term API keys**. Unter **API key expiration** die kürzeste passende Frist wählen, zum Beispiel 7 Tage.
2. Beim neuen Schlüssel **Manage in IAM Console** wählen. Am Nutzer:
   - `AmazonBedrockLimitedAccess` entfernen.
   - **Add permissions** → **Attach policies directly**: `bedrock-haiku-eu-test` und `AmazonBedrockReadOnly`. Das sind dieselben Rechte wie bei `bedrock-test`; die zweite Richtlinie braucht `bedrock-check`.
   - **Add permissions** → **Create inline policy** → **JSON**, Name `bedrock-long-term-key`. `bedrock-haiku-eu-test` erlaubt Schlüssel nur mit `bearerTokenType` `SHORT_TERM`; ohne diesen Block lehnt AWS jeden Aufruf mit dem langfristigen Schlüssel ab (`AccessDeniedException`, im Test am 02.12.2026). Werte laut [AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-permissions.html):

     ```json
     {
       "Version": "2012-10-17",
       "Statement": [
         {
           "Sid": "UseLongTermApiKey",
           "Effect": "Allow",
           "Action": "bedrock:CallWithBearerToken",
           "Resource": "*",
           "Condition": { "StringEquals": { "bedrock:bearerTokenType": "LONG_TERM" } }
         }
       ]
     }
     ```

3. Schlüssel eingeben und prüfen wie oben in Schritt 4 und 5 (`bedrock-key`, dann `bedrock-check`).
4. Der Schlüssel bleibt im Volume. Für jeden Test stellst du nur `api` um (Abschnitt 5 oder 6) und danach zurück auf `scripted`. So bleiben E2E- und Neustart-Tests dazwischen möglich.
5. Am Ende der Testphase oder bei Verdacht auf ein Leck: in der Bedrock-Konsole beim Schlüssel **Actions** → **Delete**, dazu `docker compose run --rm bedrock-key delete`. Den IAM-Nutzer des Schlüssels löschst du in der IAM-Konsole.

## 5. Testlauf (erst nach deiner Freigabe)

Seit M5 braucht der Modus `bedrock` eine Tagesgrenze für die geschätzten Modellkosten in USD (`AGENT_DAILY_COST_LIMIT_USD`, Entscheidung 0032). Ohne sie startet `api` nicht. Festgelegt sind 2 USD (02.12.2026). Ist die Grenze erreicht, ruft die App an diesem Tag (UTC) kein Modell mehr auf.

Solange `api` im Modus `bedrock` läuft, wird **jede** neue Anfrage an das echte Modell gesendet. **Starte in dieser Zeit keine E2E- und Neustart-Tests** (`docker compose run … e2e …`). Sie prüfen den Modus nicht, bevor sie Anfragen senden, und würden das echte Modell aufrufen.

1. Starte `api` im Modus `bedrock`. Die Variablen gelten nur im PowerShell-Fenster und werden danach wieder entfernt. Der letzte Befehl muss `bedrock` und `2` ausgeben:

   ```powershell
   $env:AGENT_MODEL_MODE = "bedrock"
   $env:AGENT_DAILY_COST_LIMIT_USD = "2"
   docker compose up -d --wait --no-deps api
   Remove-Item Env:AGENT_MODEL_MODE, Env:AGENT_DAILY_COST_LIMIT_USD
   docker compose exec api printenv AGENT_MODEL_MODE AGENT_DAILY_COST_LIMIT_USD
   ```

2. Öffne https://localhost:8443 und stelle unter **Vorgänge** genau eine Anfrage mit Testdaten. **Damit rufst du das Modell zum ersten Mal auf und stimmst den Bedingungen zu.** Beispiel:

   ```text
   Bitte lies das Ticket T-5001 und lege dazu ein neues Ticket für einen Rückruf an.
   ```

3. Im Verlauf muss ein lesender Tool-Aufruf stehen und unter **Freigaben** ein Vorschlag. Prüfe alle Werte und gib ihn frei. Danach muss im Mock genau ein neues Ticket liegen.
4. Schalte zurück auf das Testmodell. Der zweite Befehl muss `scripted` ausgeben. Lösche dann den Schlüssel und melde dich in der AWS-Konsole ab:

   ```powershell
   docker compose up -d --wait --no-deps api
   docker compose exec api printenv AGENT_MODEL_MODE
   docker compose run --rm bedrock-key delete
   ```

Meldet der Verlauf einen Fehler, stelle keine weiteren Anfragen. Zuerst wird die Ursache geklärt.

Für den Dauerbetrieb ist dieser Weg nicht gedacht. Wie sich die App dort anmeldet, wird später entschieden.

## 6. Modell wechseln

Jede Aufgabe des Agenten kann ein eigenes Modell nutzen (Entscheidung 0028). Es gibt die Aufgaben `support` (Testanfragen), seit M5 `triage` (Chat und Slack) und seit M6 `invoice` (Felder aus Rechnungs-PDFs ohne XML).

| Variable | Bedeutung | Leer |
| --- | --- | --- |
| `BEDROCK_MODEL` | Modell für alle Aufgaben ohne eigenen Eintrag | `eu.anthropic.claude-haiku-5-5` |
| `BEDROCK_MODEL_SUPPORT` | Modell nur für die Aufgabe `support` | `BEDROCK_MODEL` |
| `BEDROCK_MODEL_TRIAGE` | Modell nur für die Aufgabe `triage` | `BEDROCK_MODEL` |
| `BEDROCK_MODEL_INVOICE` | Modell nur für die Aufgabe `invoice` | `BEDROCK_MODEL` |
| `BEDROCK_MODEL_PHONE` | Modell nur für die Aufgabe `phone` (Anrufe, Entscheidung 0038) | `BEDROCK_MODEL` |
| `BEDROCK_MODEL_MAIL` | Modell nur für die Aufgabe `mail` (Antworten auf neue Mails, Entscheidung 0060) | `BEDROCK_MODEL` |
| `AGENT_DAILY_COST_LIMIT_USD` | Tagesgrenze der geschätzten Kosten in USD, im Modus `bedrock` Pflicht | keine Grenze; `api` startet im Modus `bedrock` nicht |
| `BEDROCK_ALLOWED_MODELS` | erlaubte Modelle, durch Kommas getrennt | getestete Liste im Code: Haiku 5.5 und Haiku 4.5 |

`api` startet nicht, wenn das Modell einer Aufgabe nicht in der Liste steht oder kein EU-Inferenzprofil ist. Ein neues Modell kommt erst nach einem Test in die Liste, ab M8 nach einem Benchmark-Lauf. Der M3-Test lief mit `eu.anthropic.claude-haiku-4-5-20251001-v1:0`.

Für ein Modell, das bei AWS noch nicht eingerichtet ist:

1. **Kontingent:** In [Service Quotas](https://console.aws.amazon.com/servicequotas/) → **Amazon Bedrock** (Frankfurt) muss „Cross-region model inference tokens per minute“ für das Modell über 0 liegen.
2. **Formular:** Anthropic-Modelle vor Claude Opus 4.7 brauchen einmal je Konto das Formular zum Verwendungszweck ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html)). Als Root: Bedrock-Konsole → **Model catalog** → Modell → Playground öffnen und das Formular ausfüllen. **Im Playground keine Nachricht senden.**
3. **Prüfen ohne Modellaufruf:** Der Befehl zeigt für das Modell jeder Aufgabe die Ziele und den Abo-Status (`agreement`):

   ```powershell
   docker compose exec -e BEDROCK_MODEL_SUPPORT=<Profil-ID> api python -m app.agent.cli bedrock-check
   ```

4. **Policy:** Für das Modell zwei Blöcke wie in Abschnitt 2 ergänzen: das Profil und das Modell in jeder Zielregion, mit der Bedingung `bedrock:InferenceProfileArn`. Für das Abo zeitweise die drei Abo-Blöcke.
5. **Abo:** wie unter „Bekannte Hürden“, nur nach deiner Freigabe.
6. **Liste:** Steht das Modell nicht in der getesteten Liste, setze für den Test zusätzlich `BEDROCK_ALLOWED_MODELS` mit allen Modellen, die erlaubt sein sollen.
7. **Starten:** Die Variablen gelten nur in diesem PowerShell-Fenster. Die letzten beiden Ausgaben müssen `bedrock` und die Profil-ID sein:

   ```powershell
   $env:AGENT_MODEL_MODE = "bedrock"
   $env:BEDROCK_MODEL_SUPPORT = "<Profil-ID>"
   $env:AGENT_DAILY_COST_LIMIT_USD = "2"
   docker compose up -d --wait --no-deps api
   Remove-Item Env:AGENT_MODEL_MODE, Env:BEDROCK_MODEL_SUPPORT, Env:AGENT_DAILY_COST_LIMIT_USD
   docker compose exec api printenv AGENT_MODEL_MODE BEDROCK_MODEL_SUPPORT
   ```

8. **Zurück:** `docker compose up -d --wait --no-deps api`, danach muss `printenv` wieder `scripted` und eine leere Zeile zeigen.

Soll ein Modell dauerhaft gelten, trägst du die Variable in `.env` ein (nur Modellnamen, nie Schlüssel).

Eine Anfrage muss alle Angaben enthalten, sonst stellt der Agent eine Rückfrage statt eines Vorschlags. Beispiel aus dem Test:

```text
Bitte lies das Ticket T-5001 und lege dazu ein neues Ticket an: Rückruf beim Kontakt wegen der unvollständigen Lieferung (18 statt 20 Packungen), Dringlichkeit normal.
```

## 7. Wissensdatenbank mit Titan (Meilenstein 4, erst nach deiner Freigabe)

Embeddings kommen von Titan Text Embeddings V2 (`amazon.titan-embed-text-v2:0`) direkt in Frankfurt (Entscheidung 0029). Titan ist ein Modell von Amazon: kein Marketplace, kein Abo, kein Formular. Laut [AWS](https://docs.aws.amazon.com/general/latest/gr/bedrock.html) liegt das Standardkontingent bei 6.000 Anfragen pro Minute; prüfe den angewendeten Wert trotzdem in Service Quotas.

1. **Policy:** Diesen Block in `bedrock-haiku-eu-test` ergänzen (`KONTO_ID` braucht er nicht, das Modell gehört AWS):

   ```json
   {
     "Sid": "InvokeTitanEmbeddingsInFrankfurt",
     "Effect": "Allow",
     "Action": "bedrock:InvokeModel",
     "Resource": "arn:aws:bedrock:eu-central-1::foundation-model/amazon.titan-embed-text-v2:0"
   }
   ```

2. **Schlüssel** wie in Abschnitt 4, danach `bedrock-check`.
3. **Starten:** `api` im Modus `bedrock`. Solange Haiku 5.5 kein Kontingent hat, mit Haiku 4.5 für die Aufgabe `support` (Abschnitt 6). Beim Start ergänzt der Hintergrundlauf die Titan-Embeddings aller Abschnitte, je Abschnitt ein kurzer Aufruf (derzeit rund 50):

   ```powershell
   $env:AGENT_MODEL_MODE = "bedrock"
   $env:BEDROCK_MODEL_SUPPORT = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
   $env:AGENT_DAILY_COST_LIMIT_USD = "2"
   docker compose up -d --wait --no-deps api
   Remove-Item Env:AGENT_MODEL_MODE, Env:BEDROCK_MODEL_SUPPORT, Env:AGENT_DAILY_COST_LIMIT_USD
   docker compose exec api printenv AGENT_MODEL_MODE BEDROCK_MODEL_SUPPORT
   ```

4. **Benchmark** mit Titan (20 Abfragen) und zum Vergleich mit dem lokalen Modell:

   ```powershell
   docker compose exec api python -m app.benchmark.cli embeddings --embedder bedrock
   docker compose run --rm benchmark embeddings --embedder local
   ```

5. **Eine Frage im Browser** als `mitarbeiter@beispiel.test`, zum Beispiel: *„Bis zu welchem Betrag darf der Support selbst etwas gutschreiben?“* Die Antwort muss eine Quelle aus `support/kulanzregeln.pdf` nennen. Dass andere Rollen sie nicht finden, prüft der Wissens-Test ohne Modell (`CLAUDE.md`).
6. **Zurück** wie in Abschnitt 5, Schritt 4. Die Titan-Embeddings bleiben im Index; im Modus `scripted` nutzt die Suche wieder die Testvektoren.

## 8. Benchmark der Modelle (Meilenstein 8, erst nach deiner Freigabe)

Der Benchmark (Entscheidung 0041) ruft Modelle auf, die nicht in `BEDROCK_ALLOWED_MODELS` stehen müssen. Am 04.12.2026 eingerichtet und getestet:

1. **Abo** für jedes Modell eines Drittanbieters (Anthropic, Cohere). Amazon-Modelle wie Nova und Titan brauchen keines. Den Status zeigt `GetFoundationModelAvailability` ohne Modellaufruf. Abgeschlossen am 04.12.2026 mit deiner Freigabe: Claude Sonnet 5.5, Claude Opus 5.5, Cohere Embed v4. Alle werden nur nach Verbrauch abgerechnet; nach etwa 60 s standen sie auf `AVAILABLE`.
2. **Rechte:** Die Richtlinie `bedrock-haiku-eu-test` erlaubt nur ausdrücklich genannte Modelle. Für den Benchmark hat sie zwei Blöcke nach demselben Muster wie für Haiku:
   - `InvokeBenchmarkEuProfiles` erlaubt die EU-Profile.
   - `InvokeBenchmarkModelsOnlyThroughEuProfiles` erlaubt die Modelle dahinter in den sechs EU-Regionen, nur über diese Profile.
   - Enthalten sind Sonnet 5.5, Opus 5.5, Nova 2 Lite, Nova Pro und Cohere Embed v4.
   - Die Richtlinie liegt damit bei 6.021 von 6.144 Zeichen. Weitere Modelle brauchen eine zweite Richtlinie.
   - Eine Änderung wirkte erst nach einigen Minuten; bis dahin kam weiter `no identity-based policy allows`.
   - **Zweite Richtlinie** `bedrock-benchmark-eu-2` (06.12.2026), für die Rolle des Servers:
     - Nova Micro, Nova Lite und Pixtral Large über ihre EU-Profile. Deren Ziele sind eu-central-1, eu-north-1, eu-west-1 und eu-west-3, am 06.12.2026 ohne Modellaufruf gelesen.
     - gpt-oss-120b und gpt-oss-20b nur als Foundation Model in Frankfurt, ohne Profil (Entscheidung 0052).
     - Das Abo stand bei allen fünf schon auf `AVAILABLE`.
     - `KONTO_ID` an sechs Stellen ersetzen und die Richtlinie an die Rolle hängen:

     ```json
     {
       "Version": "2012-10-17",
       "Statement": [
         {
           "Sid": "InvokeBenchmarkEuProfiles2",
           "Effect": "Allow",
           "Action": "bedrock:InvokeModel",
           "Resource": [
             "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.amazon.nova-micro-v1:0",
             "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.amazon.nova-lite-v1:0",
             "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.mistral.pixtral-large-2502-v1:0"
           ]
         },
         {
           "Sid": "InvokeBenchmarkModelsOnlyThroughEuProfiles2",
           "Effect": "Allow",
           "Action": "bedrock:InvokeModel",
           "Resource": [
             "arn:aws:bedrock:eu-central-1::foundation-model/amazon.nova-micro-v1:0",
             "arn:aws:bedrock:eu-north-1::foundation-model/amazon.nova-micro-v1:0",
             "arn:aws:bedrock:eu-west-1::foundation-model/amazon.nova-micro-v1:0",
             "arn:aws:bedrock:eu-west-3::foundation-model/amazon.nova-micro-v1:0",
             "arn:aws:bedrock:eu-central-1::foundation-model/amazon.nova-lite-v1:0",
             "arn:aws:bedrock:eu-north-1::foundation-model/amazon.nova-lite-v1:0",
             "arn:aws:bedrock:eu-west-1::foundation-model/amazon.nova-lite-v1:0",
             "arn:aws:bedrock:eu-west-3::foundation-model/amazon.nova-lite-v1:0",
             "arn:aws:bedrock:eu-central-1::foundation-model/mistral.pixtral-large-2502-v1:0",
             "arn:aws:bedrock:eu-north-1::foundation-model/mistral.pixtral-large-2502-v1:0",
             "arn:aws:bedrock:eu-west-1::foundation-model/mistral.pixtral-large-2502-v1:0",
             "arn:aws:bedrock:eu-west-3::foundation-model/mistral.pixtral-large-2502-v1:0"
           ],
           "Condition": {
             "StringEquals": {
               "bedrock:InferenceProfileArn": [
                 "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.amazon.nova-micro-v1:0",
                 "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.amazon.nova-lite-v1:0",
                 "arn:aws:bedrock:eu-central-1:KONTO_ID:inference-profile/eu.mistral.pixtral-large-2502-v1:0"
               ]
             }
           }
         },
         {
           "Sid": "InvokeOpenAiOnlyInFrankfurt",
           "Effect": "Allow",
           "Action": "bedrock:InvokeModel",
           "Resource": [
             "arn:aws:bedrock:eu-central-1::foundation-model/openai.gpt-oss-120b-1:0",
             "arn:aws:bedrock:eu-central-1::foundation-model/openai.gpt-oss-20b-1:0"
           ]
         }
       ]
     }
     ```
3. **Kontingent:** Meldet AWS `… is not available for this account`, steht das Kontingent auf 0 (siehe „Bekannte Hürden“). Am 04.12.2026 betraf das Sonnet 5.5, Opus 5.5 und weiter Haiku 5.5.
4. **Lauf**, in PowerShell im Projektordner. Ohne `--yes` zeigt der Befehl nur die Schätzung. Die Modell-Liste und der Modus gelten nur für diesen einen Befehl, `api` läuft weiter mit dem Testmodell:

   ```powershell
   docker compose exec -e AGENT_MODEL_MODE=bedrock -e BENCHMARK_MODELS=<Modelle> api python -m app.benchmark.cli run --set all --models <Modelle> --judge <Modell> --max-usd 1.50 --eur-per-usd <Kurs>
   ```

   Vor Läufen mit Wissenssuche erzeugt der Befehl die fehlenden Titan-Embeddings. Das Prüfmodell muss ebenfalls in `BENCHMARK_MODELS` stehen. Auf dem Server läuft `api` schon im Modus `bedrock`; dort genügt `-e BENCHMARK_MODELS=…` (Lauf vom 06.12.2026 in `docs/STATUS.md`). Liegt das Kontingent eines Modells unter etwa 130.000 Tokens je Minute (in Service Quotas, Frankfurt), wird es sonst gedrosselt. Dann `--max-tokens-per-minute <N>` anhängen, etwas unter dem Kontingent, zum Beispiel `60000` bei 66.000. Der Lauf zählt wie AWS je Aufruf die Eingabe plus die Grenze der Ausgabe (Entscheidung 0041). Bei Modellen, deren Ausgabe-Tokens AWS mehrfach anrechnet, etwa Opus 5.5, entsprechend weniger angeben.

## Bekannte Hürden

Aus dem Test am 02.12.2026. Jeder Modellaufruf braucht eine eigene Freigabe; bei einem Fehler zuerst die Ursache klären.

- **Kontingent auf 0:** Ein neues Konto im Free plan hatte für Haiku 5.5 bei „Cross-region model inference tokens per minute“ den Wert 0 (AWS-Standard: 10.000.000). AWS lehnt dann jeden Aufruf ab mit `AccessDeniedException: … is not available for this account`. Prüfe deshalb **vor dem Test** in [Service Quotas](https://console.aws.amazon.com/servicequotas/) → **Amazon Bedrock** (Region Frankfurt) den angewendeten Wert. Steht er auf 0: **Erhöhung auf Kontoebene beantragen** und auf die Antwort von AWS warten.
- **Abo nicht angelegt:** Der Abo-Status lässt sich ohne Modellaufruf lesen (`GetFoundationModelAvailability`, Feld `agreementAvailability`). Bleibt er nach dem ersten Aufruf `NOT_AVAILABLE`, kann das Abo ausdrücklich abgeschlossen werden: `ListFoundationModelAgreementOffers` liefert das Angebot, `CreateFoundationModelAgreement` schließt es ab ([Anleitung](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html)). Damit akzeptierst du das Angebot (Abrechnung pro Token, keine Erstattung), deshalb nur nach deiner Freigabe. Im Test stand der Status nach etwa einer Minute auf `AVAILABLE`.
- **Fehlermeldung:** Der Verlauf speichert nur den Code `model_authentication`, nicht die Meldung von AWS. Abgelehnte Modellaufrufe standen nicht in der CloudTrail-Event-History.

## Checkliste

- [ ] Konto mit „advanced“ angelegt oder vorhandenes Konto geklärt
- [ ] Tarif gewählt, Zahlungsart geprüft, Kostenwarnung eingerichtet
- [ ] MFA für den Root-Nutzer eingerichtet, keine Access Keys angelegt
- [ ] Policy `bedrock-haiku-eu-test` angelegt, `KONTO_ID` dreimal ersetzt
- [ ] Nutzer `bedrock-test` nur mit den beiden genannten Policies angelegt, MFA eingerichtet
- [ ] Lizenzbedingungen gelesen, Modell noch nicht aufgerufen
- [ ] Kontingent für das Modell in Service Quotas über 0
