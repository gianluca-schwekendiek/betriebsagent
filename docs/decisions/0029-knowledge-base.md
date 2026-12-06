# 0029 Wissensdatenbank

Datum: 02.12.2026 · Status: angenommen · Meilenstein 4 · ergänzt 0023 und 0028 · erweitert durch 0047 (Artikel als dritte Quelle)

**Kontext:** M4 liest die Beispieldaten und die Ticket-Historie ein, gleicht sie regelmäßig ab und sucht mit Rechtefilter. Antworten nennen ihre Quellen. Das Embedding-Modell sollte ein Benchmark gegen ein lokales Modell prüfen.

**Entscheidung:**
- **Modulgrenzen:**
  - `knowledge` besitzt `documents`, `chunks`, `chunk_embeddings` und `sync_state`. Es ruft kein Modell auf; den Embedder übergibt `api`.
  - `agent` darf `knowledge` importieren (Such-Tool). `knowledge` darf `connectors` nur zum Lesen importieren (Ticket-Quelle).
- **Quellen:** Jede Quelle implementiert `KnowledgeSource` mit „Änderungen seit Cursor“, „Dokument abrufen“ und „Löschungen seit Cursor“.
  - Dateien (`data/knowledge`, Markdown, PDF, DOCX) und Tickets haben keinen Änderungsverlauf. Beide vergleichen bei jedem Lauf einen Hash des Inhalts, der Cursor bleibt leer.
  - Dateien werden nur eingelesen, wenn sie in `zugriff.json` stehen (Standard: gesperrt).
- **Rechte:** Ein Abschnitt ist sichtbar, wenn er öffentlich ist oder sich Rollen und Bereiche des Lesers überschneiden. Externe Leser sehen nur Öffentliches.
  - Der Filter steht in beiden Teilabfragen der Suche und noch einmal am Ende.
  - Die Rechte der fragenden Person liest der Workflow bei jedem Lauf neu; das Modell kann sie nicht ändern.
- **Sync:**
  - Ein Hintergrundlauf in `api` prüft jede Quelle, Standard alle 5 Minuten, einstellbar je Quelle.
  - Eine Advisory-Sperre je Quelle verhindert parallele Läufe, auch mit der CLI.
  - Je Dokument werden Dokument und Abschnitte in einer Transaktion ersetzt. Fehlende Embeddings ergänzt ein eigener Schritt, auch nach einem Modellwechsel.
- **Suche:** Volltext (`german`, Wörter mit ODER verknüpft) und Vektorsuche werden per Reciprocal Rank Fusion kombiniert.
  - Es gibt keinen Vektorindex. pgvector sucht dann exakt, und Filter verlieren keine Treffer.
  - Vektortreffer zählen bis zur Kosinus-Distanz 0,6 (Entwurfswert).
- **Antworten:** Das Tool `search_knowledge` vergibt Kennzeichen (Q1, Q2 …). Eine Antwort darf nur Kennzeichen aus demselben Lauf zitieren, sonst übernimmt ein Mensch. Die Quellen stehen am Vorgang.
- **Embeddings:** Titan Text Embeddings V2 (`amazon.titan-embed-text-v2:0`) direkt in Frankfurt, 1.024 Dimensionen, normalisiert.
  - Neben `eu.`-Profilen sind für Embeddings Modelle ohne Geo-Präfix der Anbieter Amazon und Cohere erlaubt; sie laufen in der Region des Aufrufs.
  - Die Liste erlaubter Modelle steht in `BEDROCK_ALLOWED_EMBEDDING_MODELS`.
- **Benchmark (Variante A):** 20 deutsche Fragen mit erwarteter Quelle (`data/benchmark/wissen.json`).
  - Gemessen werden Treffer auf Platz 1 und unter den ersten 3 nach Vektor und hybrid, dazu Latenz und Kosten.
  - Das lokale Vergleichsmodell `jinaai/jina-embeddings-v2-base-de` (Apache-2.0, Revision `3f9eede`) läuft über fastembed nur im Image `benchmark`, das den Bedrock-Schlüssel nie bekommt. Bedrock-Modelle misst der Benchmark in `api`.
  - Gespeicherte Läufe und das Dashboard folgen in M8.

**Alternativen:**
- Cohere Multilingual v3 oder v4: Marketplace, Abo und Kontingent.
- HNSW-Index: Mit Filter liefert er laut pgvector weniger Treffer.
- Volltext mit UND: In einem ersten Lauf fand die hybride Suche damit nur 3 von 20 Fragen.
- Splitter-Bibliotheken.
- DBOS-Zeitplan für den Sync.
- Ein Änderungsdatum im kanonischen Ticket.

**Folgen:**
- Ohne Embeddings (Modus `disabled`) sucht die Datenbank nur im Volltext.
- Komposita trennt die deutsche Volltextsuche nicht; das soll die Vektorsuche ausgleichen.
- Export und Löschung je Person betreffen den Index nicht, weil er die Quellen nur spiegelt. Die Ticket-Historie enthält fiktive Kontaktnamen. Für echte Daten ist das vor dem Echtbetrieb zu klären.
- Ob Titan V2 Deutsch gut genug kann, klärt der Benchmark-Lauf mit Bedrock.
