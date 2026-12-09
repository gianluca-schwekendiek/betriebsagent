# 0055 CRM, ERP, Buchhaltung und Postfach frei wechseln

Datum: 08.12.2026 · Status: angenommen · ergänzt 0030, 0037 und 0053

**Kontext:** Ticketsysteme lassen sich seit dem 08.12.2026 frei wechseln (Nachträge in 0030). CRM, ERP, Buchhaltung und Postfach waren dagegen fest an die Mocks gebunden. Die Rechnungsprüfung erwartete außerdem in allen drei Systemen dieselbe Lieferanten-ID. Du willst auch diese Arten frei wechseln (Lücke 5) und hast echte Zielsysteme gewählt.

**Entscheidung (Dialoge vom 08.12.2026):**
- **Zielsysteme:**
  - CRM: HubSpot
  - ERP: ERPNext
  - Buchhaltung: Lexware Office
  - Postfach: Gmail mit Google Workspace

  Jedes System bekommt eine Vorlage für die Seite Pipelines und ein Mock seiner API, wie Zammad (0053).
- **Phase:** Der Plan sieht diese Programme erst für Phase 2 vor. Sie kommen vorher, aber wie Jira nur mit Testkonten und Testdaten.
- **Einstellungen je Art:**
  - `crm_system`, `erp_system`, `accounting_system` und `mail_system`; Standard ist jeweils das Mock.
  - Wählbar ist nur ein angeschlossenes System, sonst 422; die Seite Einstellungen graut die übrigen aus.
- **Freigaben:** Buchungen gehen an die eingestellte Buchhaltung, Entwürfe an das eingestellte Postfach, wie Ticket-Aktionen an das Ticketsystem. Offene Freigaben behalten ihr System, solange es angeschlossen ist.
- **Lieferant über Systemgrenzen per USt-IdNr. (deine Wahl):**
  - Das kanonische Feld `partner_vat_id` am Beleg nennt die USt-IdNr. des Partners, wenn das System sie kennt.
  - Die Prüfung vergleicht die Bestellung damit; fehlt das Feld, vergleicht sie wie bisher die IDs.
  - Für die Buchung sucht der Workflow den Lieferanten per USt-IdNr. in der Buchhaltung (`contact.search`) und bucht auf dessen ID. Das Mock bietet die Suche mit den Daten des Mock-CRM.
  - Gibt es den Lieferanten dort nicht, übernimmt ein Mensch (`supplier_not_in_accounting`). Wurde die Buchhaltung zwischen Prüfung und Vorschlag gewechselt, ebenso (`accounting_system_changed`).
- **Konten je System (deine Wahl):**
  - Lexware Office kennt keine Kontonummern, nur Buchungskategorien. Dafür gibt es die Einstellung `invoice_accounts_lexware` mit Paaren Kontonummer=Kategorie-ID.
  - Freigabe und Prüfung zeigen die Kontonummer. Erst die freigegebene Aktion trägt die Kategorie, und die Ausführung sendet sie.
  - Ohne zugeordnetes Konto übernimmt ein Mensch (`account_not_mapped`).
- **Postfach:**
  - Jedes Postfach hat seine eigene Leseposition.
  - Die Anfrage-ID einer Mail enthält das System. Nur das Mock-Postfach behält seine bisherigen IDs, damit nach dem Deploy keine Mail doppelt angelegt wird.
- **Anschließen:**
  - Eine Vorlage nennt ihre Art. Der Test liest ein Objekt dieser Art; „nicht gefunden“ gilt weiter als Erfolg.
  - Header-Zugangsdaten haben ein Format je Vorlage (`Token token=…` bei Zammad).
- **Gmail-Anmeldung (deine Wahl):** Die App leitet zu Google und gibt den Code an `n8n-connect`. `n8n-connect` tauscht ihn gegen das Token und legt die Zugangsdaten in n8n an; die App sieht kein Token. Vorher prüft ein Spike, ob n8n importierte `oauthTokenData` annimmt und selbst erneuert.

**Alternativen:**
- USt-IdNr. mit Sammelkontakt in Lexware: Die Buchung hinge an keinem Lexware-Lieferanten.
- Eigene Zuordnungstabelle der IDs: genauer, aber Pflege von Hand und deutlich mehr Code.
- Kategorie-IDs direkt als Konten: Konten bedeuteten je System etwas anderes.
- Gmail-Anmeldung im n8n-Editor über den SSH-Tunnel; Service Account mit domänenweiter Delegation.

**Folgen:**
- Neue Einstellungen ohne Migration; Systemnamen sind in der Datenbank nicht begrenzt.
- Für ERPNext, HubSpot, Lexware Office und Gmail folgt je ein PR mit Mock, Vorlage und Tests. Gmail startet nach dem Spike mit einer eigenen, kurzen Stufe A.
- Mit gemischten Systemen ohne USt-IdNr. an der Bestellung (etwa HubSpot mit dem Mock-ERP) passen die IDs nicht. Die Rechnung geht dann mit „Bestellung von einem anderen Lieferanten“ an einen Menschen.
- Ungeprüft:
  - ob Lexware einen Kontakt nur mit der Rolle Lieferant für Einkaufsbelege annimmt (die Doku nennt Customer);
  - ob HubSpot-Service-Keys im kostenlosen Konto gehen;
  - der Import von `oauthTokenData` in n8n.

**Nachtrag ERPNext (PR 2, 08.12.2026):**
- **Vorlage:** `pipelines/erpnext/templates/erpnext-read.json`, nur lesend.
  - `article.get` liest Item, Verkaufspreis (Item Price mit `selling` = 1) und Bestand (Summe der Bins).
  - `document.get` liest die Purchase Order und danach den Supplier für dessen `tax_id`.
- **Status:** ERPNext-Status werden auf die kanonischen abgebildet, etwa To Receive and Bill → `open`, To Bill → `received`.
- **Zugang:** API Key und Secret als `Authorization: token <Key>:<Secret>`. Erlaubte Adressen: ein öffentlicher Hostname über `https`, etwa bei Frappe Cloud, oder genau `http://mocks:8100/erpnext`.
- **Mock:** Das Mock spricht die Frappe-REST-API und liefert die Daten von Mock-ERP und Mock-CRM, ohne eigenes Schema. Lieferanten heißen dort wie in ERPNext üblich nach ihrem Namen, die Prüfung verknüpft sie also nur über die USt-IdNr.
- **Ungeprüft gegen ein echtes ERPNext:** die Antwort auf ein unbekanntes Dokument (das Mock antwortet mit 404), `currency` am Item Price und der Filter `selling`.

**Nachtrag HubSpot (PR 3, 08.12.2026):**
- **Vorlage:** `pipelines/hubspot/templates/hubspot-read.json`, nur lesend, API-Version 2026-09.
  - `contact.get` liest eine Firma per ID.
  - `contact.search` sucht genau nach der USt-IdNr. oder nach einem Teil des Namens (zwei Filtergruppen, ODER). Die Suche ist ein lesender POST; die Vorlagenregeln erlauben ihn nur für genau diese Adresse.
  - Eine Suche nach der Nummer gibt es nicht, weil das Filtern nach der ID nicht dokumentiert ist.
- **Eigene Felder in HubSpot:** `ust_idnr` und `aufwandskonto`. Lieferant ist eine Firma mit Typ `VENDOR`.
- **Zugang:** Service Key als Bearer, nur an `https://api.hubapi.com` (oder genau an das Mock).
- **Mock:** Es liefert die Firmen des Mock-CRM; ihre ID ist die Nummer des Kontakts.
- **Ungeprüft gegen ein echtes HubSpot:**
  - die internen Namen `address`, `zip`, `country` und `type`, der Wert `VENDOR`;
  - die Antwort auf eine unbekannte ID;
  - ob Service Keys im kostenlosen Konto gehen.

  Ist `type` anders benannt, findet die Prüfung keinen Lieferanten, und ein Mensch übernimmt.

**Nachtrag Lexware Office (PR 4, 08.12.2026):**
- **Vorlagen:** `pipelines/lexware/templates`, lesen und schreiben.
  - Lesen: Beleg, Belegliste nach Nummer (für Dubletten) und Lieferanten. Lexware filtert Kontakte nicht nach USt-IdNr.; die Pipeline liest die ersten 250 Lieferanten und gibt die passenden weiter, den genauen Abgleich macht die App.
  - Buchen: Beleg anlegen (`purchaseinvoice`, netto), dann das Original hochladen, dann den Beleg lesen.
- **Nur was sich genau so buchen lässt, wie es freigegeben ist:** eine Position mit Netto, Steuer, Steuersatz und Kategorie. Rechnungen mit mehreren Steuersätzen oder in anderer Währung als EUR lehnt die Pipeline ab, bevor sie etwas sendet.
- **Ausgang:**

  | Lexware antwortet | Ausgang |
  | --- | --- |
  | 400 oder 406 | sicher nicht ausgeführt |
  | 429, 500, 504 | unklar (Lexware meldet mit 500 auch eine überschrittene Grenze) |
  | Fehler beim Upload, nachdem der Beleg angelegt ist | unklar; die Antwort nennt die Beleg-ID, ein Mensch prüft |

- **Längere IDs:** Kontakte und Kategorien sind UUIDs. Lieferanten-ID und Konto im Buchungsentwurf erlauben deshalb 64 statt 20 bzw. 10 Zeichen, die Lieferanten-ID der Buchungsaktion ebenso. Gespeicherte Aktionen bleiben gültig, eine neue Version der Aktion ist nicht nötig.
- **Neuer n8n-Node** `convertToFile` (Base64 → Datei), in `NODES_INCLUDE` und in den Tests erlaubt; deine Freigabe in der Stufe A.
- **Mock:** Lexware-API mit eigenem Schema `lexware`, angelegt wie bei Zammad auch auf dem Server.
  - Es prüft die Summen je Steuersatz und erkennt Dubletten von Dateien an der Prüfsumme.
  - Multipart zerlegt es mit der Standardbibliothek, ohne neue Abhängigkeit.
- **Ungeprüft gegen ein echtes Lexware:** die Statuscodes von Anlegen und Upload und ob ein Kontakt nur mit der Rolle Lieferant angenommen wird.

**Nachtrag (09.12.2026):** Für das Postfach gilt seit 0060 eine Ausnahme von „nur Testkonten“: das echte Gmail-Postfach des Agenten. Gmail nutzt den Gmail-Node mit `gmailOAuth2` statt eigener Aufrufe; Senden kommt als eigene Freigabe `send_mail` dazu.
