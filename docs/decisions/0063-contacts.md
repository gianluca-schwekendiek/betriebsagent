# 0063 Kontakte mit Stufen für Antworten auf Mails

Datum: 13.12.2026 · Status: angenommen · ergänzt 0060 und 0061 · neues Modul `contacts`

**Kontext:** Der Agent schlägt Antworten auf Mails an das Postfach vor (0060). Was er dabei aus Tickets, Kundendaten und anderen Mails verwendet, soll zum Absender passen. Du willst je Kontakt festlegen können, was die KI ihm mitteilen darf.

**Entscheidung (Dialoge vom 13.12.2026):**
- **Neues Modul `contacts`** mit eigenem Schema und `interface.py` (Variante K2). Nur `api` und `privacy` importieren es; die Workflows bekommen die Stufe eines Absenders als Funktion aus der API. Die Modulliste in CLAUDE.md nennt es.
- **Drei Stufen:**

  | Stufe | Was die KI beim Antworten nutzen darf |
  | --- | --- |
  | Gesperrt | nichts; ein Mensch übernimmt die Mail, es läuft kein Modell (Code `contact_blocked`) |
  | Nur Öffentliches | öffentliches Wissen, wie am Telefon; gilt auch für jeden Absender ohne Eintrag |
  | Eigene Vorgänge | dazu die Tickets und Stammdaten genau des gewählten Kunden im CRM und die Mails, die dieser Absender geschrieben oder bekommen hat |

- **Erkennung:** ein Eintrag gilt für eine Adresse (`name@kunde.de`) oder eine Domain (`@kunde.de`, ohne Subdomains). Die Adresse gilt vor ihrer Domain. Groß- und Kleinschreibung zählt nicht.
- **Echtheit:** „Eigene Vorgänge“ gilt nur, wenn das Postfach eine bestandene Absenderprüfung meldet (`authenticated` im kanonischen Modell `Nachricht`). Sonst gilt „Nur Öffentliches“. „Gesperrt“ gilt immer.
  - Gmail: der oberste Kopf `Authentication-Results` stammt von `mx.google.com` und meldet `dmarc=pass` mit `header.from` gleich der Domain des Absenders. Kommentare in Klammern und Text in Anführungszeichen zählen nicht. Ungeprüft: an einer echten Mail.
  - IMAP (`mail-bridge`): immer `false`. Der Adapter weiß nicht, welcher Server des Anbieters welches Prüfergebnis geschrieben hat.
  - Mock-Postfach: das Feld setzt nur die Test-Hilfe `/mail/inbox`.
- **Durchsetzung im Code, nicht im Prompt:**
  - Eine Antwort auf eine eingegangene Mail läuft mit den Rechten des Absenders (`AgentAccess` mit `external`, `customer_id`, `correspondent`), nicht mit denen der Person oder des Postfachs.
  - Ohne eigenen Kunden bekommt der Agent nur `search_knowledge` und `send_mail`.
  - Mit eigenem Kunden prüfen `get_ticket`, `get_contact`, `search_contacts` und `get_mail` jedes Ergebnis; Fremdes kommt als `not_allowed` zurück und steht so im Verlauf.
  - Neue Mails, die eine Person in Auftrag gibt, laufen wie bisher mit den Rechten dieser Person.
- **Kunde:** beim Anlegen per Suche im aktuellen CRM gewählt; nur Kontakte vom Typ `customer`. Gespeichert werden Nummer und Name; der Name dient nur der Anzeige.
- **Pflege:** Reiter „Kontakte“ auf der Seite Mail, nur für `management` mit dem Bereich `support`. Jede Änderung braucht die angezeigte Version und steht im Verlauf (`contacts.changes`).
- **Datenschutz:** Auskunft und Löschung je Mail-Adresse nehmen den Eintrag genau dieser Adresse und seinen Verlauf mit; Domains gehören keiner Person. Änderungen einer Person erscheinen in der Auskunft ihres Kontos.

**Alternativen:**
- K1: Tabelle im Modul `workflows`. Keine neue Modulgrenze, aber `workflows` wächst weiter.
- Vier Stufen mit „Vertraut“ (auch internes Wissen des Supports): höchstes Risiko, falls ein Postfach übernommen wird.
- Zuordnung zum Kunden automatisch über die Mail-Adressen im CRM: bequemer, braucht aber Änderungen an allen CRM-Pipelines.

**Folgen:**
- Ein Absender ohne Eintrag bekommt nur noch Antworten aus öffentlichem Wissen.
- Wechselt das CRM, zeigen gespeicherte Kundennummern auf das alte System; die Einträge sind dann neu zu wählen.
- Offen: ein auswertbares Prüfergebnis für IMAP, etwa mit der Kennung des Prüfservers je Anbieter.
