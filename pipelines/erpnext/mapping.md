# Feldzuordnung erpnext

| Kanonisch (`article`) | ERPNext |
| --- | --- |
| `external_id`, `number` | Item `name`, `item_code` |
| `name`, `unit` | Item `item_name`, `stock_uom` |
| `price`, `currency` | erster Item Price mit `selling` = 1: `price_list_rate` als String, `currency`; ohne Verkaufspreis antwortet die Pipeline mit `upstream_error` |
| `stock` | Summe von `actual_qty` über die Bins des Items (höchstens 20 Lager, die Standardseite der API), als String |

| Kanonisch (`document`) | ERPNext (Purchase Order) |
| --- | --- |
| `external_id`, `number` | `name` |
| `type` | fest `purchase_order` |
| `status` | `status`: To Receive and Bill und To Receive → `open`, To Bill und Delivered → `received`, Completed und Closed → `closed`, Cancelled → `cancelled`, Draft → `draft`, On Hold → `on_hold`; sonst der Wert in Kleinbuchstaben |
| `partner_id` | `supplier` (der Name des Lieferanten in ERPNext) |
| `partner_vat_id` | `tax_id` des Suppliers, leer → `null` (Entscheidung 0055) |
| `date`, `currency` | `transaction_date`, `currency` |
| `lines[].position` | Reihenfolge in `items`, ab 1 |
| `lines[].article_number`, `.description` | `item_code`, `item_name` |
| `lines[].quantity`, `.unit_price` | `qty`, `rate` als String |
| `reference`, `due_date`, Summen, `account`, `file`, `lines[].tax_rate` | `null` |

Die Rechnungsprüfung vergleicht den Lieferanten über `partner_vat_id`, weil ERPNext eigene Namen vergibt.
