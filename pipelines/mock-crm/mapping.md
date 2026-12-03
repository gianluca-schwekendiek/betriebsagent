# Feldzuordnung mock-crm

| Kanonisch (`contact`) | Mock-CRM |
| --- | --- |
| `external_id` | `contact_no` |
| `name` | `company_name` |
| `type` | `record_type` (gleiche Werte) |
| `address.street`, `.postal_code`, `.city` | `street`, `postal_code`, `city` |
| `address.country` | `country_code` |
| `vat_id` | `tax_id` |
| `default_account` | `default_account` (Aufwandskonto für Eingangsrechnungen, nur Lieferanten) |

Nicht übernommen (Datensparsamkeit): `email`, `phone`.
