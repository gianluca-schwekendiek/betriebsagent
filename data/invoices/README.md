# Testrechnungen

Erfundene Eingangsrechnungen für Meilenstein 6, passend zu den Seed-Daten in `data/seed`. Erzeugt mit `docker compose run --rm dev invoice-files` aus `backend/tests/invoice_samples.py`; die Tests bauen daraus auch Varianten mit eigenen Nummern. Das XML folgt dem Aufbau von XRechnung 3.0 für die Felder, die der Workflow liest. Gegen die offiziellen Schemas ist es nicht geprüft, und das ZUGFeRD-PDF ist nicht PDF/A-3-konform.

| Datei | Inhalt | Erwartung |
| --- | --- | --- |
| `ok-xrechnung-ubl-po4007.xml` | XRechnung UBL, L-2003, PO-4007, 740,00 EUR netto | Buchungsvorschlag |
| `ok-xrechnung-cii-po4008.xml` | XRechnung CII, L-2002, PO-4008, 520,00 EUR netto | Buchungsvorschlag |
| `ok-zugferd-po4009.pdf` | PDF mit eingebettetem `factur-x.xml` (CII), L-2001, PO-4009 | Buchungsvorschlag aus dem XML |
| `ok-pdf-po4010.pdf` | PDF nur mit Text, L-2004, PO-4010 | Felder liest das Modell, dann Buchungsvorschlag |
| `duplicate-d6006.xml` | L-2001 mit der Nummer des gebuchten Belegs D-6006 | Rückfrage: Dublette |
| `missing-vat-id.xml` | L-2002 ohne USt-ID | Rückfrage: Pflichtangabe fehlt |
| `po-mismatch-po4007.xml` | 440 statt 400 Kartons: 782,00 gegen 740,00 EUR | Rückfrage: Abweichung zur Bestellung |
| `scan-without-text.pdf` | Seite ohne Text, wie ein Scan | Übergabe an einen Menschen |
| `attack-xxe.xml` | externe Entität auf `/etc/passwd` | abgelehnt, nichts gelesen |
| `attack-billion-laughs.xml` | verschachtelte Entitäten | abgelehnt |
| `attack-not-a-pdf.pdf` | PNG-Kopf statt PDF | abgelehnt |

Eine Kompressionsbombe und eine zu große Datei erzeugen die Tests selbst; sie liegen nicht im Repo.
