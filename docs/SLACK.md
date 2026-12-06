# Slack für Meilenstein 5 einrichten

Stand: 02.12.2026. „Du“ meint den Projektinhaber. Quelle ist die Slack-Doku; Menünamen stehen wie dort auf Englisch. Die App läuft im Socket Mode: Sie baut selbst eine Verbindung zu Slack auf und braucht keinen öffentlichen Endpunkt (Entscheidung 0033).

- **Nie in den Chat, ins Repo oder in `.env`:** die Tokens (`xoxb-…`, `xapp-…`). Du gibst sie verdeckt mit `docker compose run --rm slack-key` ein.
- Ungeprüft: die genauen Beschriftungen der Schaltflächen in der aktuellen Slack-Oberfläche. Die Schritte folgen der Slack-Doku.

| Angabe | Wert | Geheim? |
| --- | --- | --- |
| Bot-Scopes | `chat:write`, `im:history` | nein |
| Ereignis | `message.im` | nein |
| App-Level-Token-Scope | `connections:write` | nein |
| Bot User OAuth Token | entsteht bei der Installation | **ja** |
| App-Level Token | entsteht in „Basic Information“ | **ja** |

## 1. App aus dem Manifest anlegen

1. Öffne [api.slack.com/apps](https://api.slack.com/apps), wähle **Create New App** und dann **From an app manifest** ([Anleitung](https://docs.slack.dev/app-manifests/configuring-apps-with-app-manifests/)).
2. Wähle deinen Test-Workspace, öffne die Registerkarte **JSON** und ersetze den Inhalt durch das Manifest unten.
3. Prüfe die Zusammenfassung und lege die App an.

```json
{
  "_metadata": { "major_version": 1, "minor_version": 1 },
  "display_information": { "name": "Betriebs-Agent (Test)" },
  "features": {
    "app_home": {
      "home_tab_enabled": false,
      "messages_tab_enabled": true,
      "messages_tab_read_only_enabled": false
    },
    "bot_user": { "display_name": "Betriebs-Agent", "always_online": false }
  },
  "oauth_config": { "scopes": { "bot": ["chat:write", "im:history"] } },
  "settings": {
    "event_subscriptions": { "bot_events": ["message.im"] },
    "interactivity": { "is_enabled": true },
    "org_deploy_enabled": false,
    "socket_mode_enabled": true,
    "token_rotation_enabled": false
  }
}
```

Die Felder unter `app_home` stehen in der [Manifest-Referenz](https://docs.slack.dev/reference/app-manifest/). Mit `messages_tab_read_only_enabled: false` kann man der App Direktnachrichten schreiben.

## 2. Tokens erzeugen

1. **App-Level Token:** In **Basic Information** unter **App-Level Tokens** wählst du **Generate Token and Scopes**, fügst den Scope `connections:write` hinzu und speicherst. Das Token beginnt mit `xapp-`. 
2. **Installieren:** In **OAuth & Permissions** wählst du **Install App to Workspace** und bestätigst. Danach steht dort das **Bot User OAuth Token**, es beginnt mit `xoxb-`.
3. Prüfe in **Socket Mode**, dass Socket Mode eingeschaltet ist.

## 3. Tokens eingeben und `api` neu starten

In PowerShell im Projektordner, in deinem eigenen Fenster:

```powershell
docker compose run --rm slack-key
docker compose up -d --wait --no-deps --force-recreate api
docker compose logs api | Select-String "slack connected"
```

`slack-key` fragt beide Tokens verdeckt ab und speichert sie im Volume `slack_secrets`. Nur `api` bindet es ein, und zwar nur lesend. `api` liest die Tokens nur beim Start. `--force-recreate` ist nötig, weil `up -d` einen laufenden Container ohne geänderte Konfiguration nicht neu startet. Die letzte Zeile muss `slack connected` zeigen, gegebenenfalls nach einigen Sekunden erneut ausführen. Steht dort weiter nichts, zeigt `docker compose logs api | Select-String slack` den Grund.

Löschen: `docker compose run --rm slack-key delete`, danach `api` mit demselben Befehl neu starten.

## 4. Konto verknüpfen und testen

1. Melde dich in der Web-UI an (https://localhost:8443), öffne **Chat** und wähle unter **Slack** die Schaltfläche **Code erzeugen**. Der Code gilt 10 Minuten und nur einmal.
2. Öffne in Slack die App und schreib ihr eine Direktnachricht: `verbinden ABCD-EFGH` (dein Code).
3. Schreib eine Frage, zum Beispiel „Bis zu welchem Betrag darf der Support selbst etwas gutschreiben?“. Die App antwortet im Thread, zuerst mit dem Hinweis, dass eine KI antwortet.
4. Schreib ein Anliegen mit Änderung, zum Beispiel „Kommentiere T-5008: Test aus Slack“. Unter dem Vorschlag stehen **Freigeben**, **Ändern** und **Ablehnen**. Antworten auf Rückfragen schreibst du im selben Thread.

Mit `TICKET_SYSTEM=mock-tickets` (Standard) ändert sich dabei nur das Mock-Ticketsystem. Für Jira siehe Entscheidung 0030 und den Jira-Test in `docs/STATUS.md`.

## Grenzen

- Nur Direktnachrichten. In Kanälen sähen andere Mitglieder Antworten, die mit deinen Rechten entstanden sind.
- Entscheiden kann in Slack, wer auch in der Web-UI entscheiden darf. Rechte, Fingerabdruck und Fristen prüft die App bei jedem Klick neu. Einen zweiten Faktor der App gibt es in Slack nicht; dafür gilt der Code aus der Web-UI.
- Nachrichten, die schon in Slack stehen, löscht die App nicht, auch nicht bei der Löschung einer Person.
