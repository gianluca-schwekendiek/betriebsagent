# Feldzuordnung hubspot

| Kanonisch (`contact`) | HubSpot (Firma) |
| --- | --- |
| `external_id` | `id` |
| `name` | `properties.name`, fehlt → leer |
| `type` | `properties.type` = `VENDOR` → `supplier`, sonst `customer` |
| `address.street`, `.postal_code`, `.city`, `.country` | `properties.address`, `.zip`, `.city`, `.country` (leer → `null`) |
| `vat_id` | eigene Eigenschaft `ust_idnr` (leer → `null`) |
| `default_account` | eigene Eigenschaft `aufwandskonto` (leer → `null`) |

Die ID unterscheidet sich von den Nummern in ERP und Buchhaltung. Die Rechnungsprüfung verknüpft den Lieferanten deshalb über die USt-IdNr. (Entscheidung 0055). Mit dem Mock-ERP, das keine USt-IdNr. liefert, passt keine Bestellung; dann übernimmt ein Mensch.
