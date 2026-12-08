# Feldzuordnung mock-erp

| Kanonisch (`article`) | Mock-ERP |
| --- | --- |
| `external_id`, `number` | `sku` |
| `name`, `unit` | `title`, `unit` |
| `price` | `sales_price` |
| `currency` | fest `EUR` (das Mock-ERP führt Artikelpreise nur in Euro) |
| `stock` | `stock_qty` als String |

| Kanonisch (`document`) | Mock-ERP (Bestellung) |
| --- | --- |
| `external_id`, `number` | `po_number` |
| `type` | fest `purchase_order` |
| `status` | `order_state` |
| `partner_id` | `supplier_no` |
| `partner_vat_id` | `null` (das Mock-ERP führt keine USt-IdNr.; die Prüfung vergleicht dann die Nummern, Entscheidung 0055) |
| `date`, `currency` | `order_date`, `currency` |
| `lines[].position`, `.article_number` | `line_no`, `sku` |
| `lines[].quantity`, `.unit_price` | `quantity` als String, `purchase_price` |
| `reference`, `due_date`, Summen, `account`, `file`, `lines[].description`, `lines[].tax_rate` | `null` (nicht vorhanden) |
