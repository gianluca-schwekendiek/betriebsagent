# Feldzuordnung jira

Gelesen wird über die REST-API v2 (Text), geschrieben über v3 (ADF, je Zeile ein Absatz).

| Kanonisch (`ticket`) | Jira |
| --- | --- |
| `external_id` | `key` |
| `subject`, `description` | `summary`, `description` (fehlt sie: leerer Text) |
| `category`, `contact_id` | Labels `category-<Wert>` und `contact-<Wert>`, sonst `null` |
| `urgency` lesen | `Highest`, `High` → `high`; `Medium` → `normal`; `Low`, `Lowest` → `low`; ohne Priorität → `normal` |
| `urgency` schreiben | `high` → `High`; `normal` → `Medium`; `low` → `Low` |
| `status` | Statuskategorie: `new` → `open`, `indeterminate` → `in_progress`, `done` → `closed`; `waiting` gibt es nicht |
| `assignee`, `comments[].author` | Account-ID statt Name oder E-Mail (Datensparsamkeit) |
| `comments[].text`, `.created_at` | `body`, `created` (in UTC) |

Unbekannte Prioritäten und Statuskategorien werden nicht geraten: Das Feld fehlt dann, und der Connector lehnt die Antwort ab.
