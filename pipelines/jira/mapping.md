# Feldzuordnung jira

Gelesen wird über die REST-API v2 (Text), geschrieben über v3 (ADF, je Zeile ein Absatz).

| Kanonisch (`ticket`) | Jira |
| --- | --- |
| `external_id` | `key` |
| `subject`, `description` | `summary`, `description` (fehlt sie: leerer Text) |
| `category`, `contact_id` | Labels `category-<Wert>` und `contact-<Wert>`, sonst `null` |
| `urgency` lesen | Prioritäts-ID: `1` (Highest), `2` (High) → `high`; `3` (Medium) → `normal`; `4` (Low), `5` (Lowest) → `low`; ohne Priorität → `normal` |
| `urgency` schreiben | `high` → ID `2` (High); `normal` → `3` (Medium); `low` → `4` (Low) |
| `status` lesen | Statuskategorie: `new` → `open`, `indeterminate` → `in_progress`, `done` → `closed`; `waiting` gibt es nicht |
| `status` schreiben | `open` → Status-ID `10000` (Zu erledigen); `in_progress` → `10001` (In Bearbeitung); `closed` → `10003` (Erledigt) |
| `assignee`, `comments[].author` | Account-ID statt Name oder E-Mail (Datensparsamkeit) |
| `comments[].text`, `.created_at` | `body`, `created` (in UTC) |

Unbekannte Prioritäten und Statuskategorien werden nicht geraten: Das Feld fehlt dann, und der Connector lehnt die Antwort ab.
