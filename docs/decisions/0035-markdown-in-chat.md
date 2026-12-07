# 0035 Markdown im Web-Chat

Datum: 02.12.2026 · Status: angenommen · nach Meilenstein 5 · ergänzt 0031

**Kontext:** Im Bedrock-Test am 02.12.2026 antwortete das Modell mit Markdown (`**bis 50 Euro netto**`). Der Web-Chat zeigte es als reinen Text, die Sternchen waren sichtbar. Du willst es wie in Claude Desktop: Antworten erscheinen formatiert. Kopieren lässt sich nur, was die KI bewusst zum Kopieren schickt.

**Entscheidung (Variante A, von dir am 02.12.2026 gewählt):**
- Antworten der KI (Art `answer`) erscheinen im Web-Chat formatiert, über `react-markdown` mit `remark-gfm`: fett, kursiv, Listen, Überschriften, Zitate, Code, Tabellen.
- Eigene Nachrichten und die festen Texte (Hinweis, Vorschlag, Ergebnis, Übergabe) bleiben reiner Text.
- **Kopieren nur für Codeblöcke.** Ein Codeblock erscheint unverändert als Quelltext, mit Sprache und dem Button **Kopieren**. Kopiert wird genau der Inhalt, auch unsichtbare Zeichen; dann steht ein Hinweis daneben.
- **Sicherheit:** Modelltext kann über Tickets oder Dokumente manipuliert sein.
  - Rohes HTML bleibt sichtbarer Text. Das ist die Grundeinstellung von `react-markdown`; `skipHtml` und `rehype-raw` sind verboten, ein Test prüft das.
  - Bilder werden nie geladen; stattdessen stehen Alt-Text und Adresse da.
  - Links sind nicht klickbar und zeigen ihre Adresse. Gefährliche Adressen wie `javascript:` entfernt `react-markdown`.
  - Unsichtbare Zeichen erscheinen wie überall als `[U+XXXX]`.
- **Pakete:** `react-markdown` 10.1.0 und `remark-gfm` 4.0.1, beide MIT. Mit ihnen kommen 95 Pakete ins Lockfile, alle mit Hash: 94 MIT und 1 ISC (`@ungap/structured-clone`). Die Versionen der vorhandenen Pakete bleiben gleich.

**Alternativen:** B, `markdown-it` mit `DOMPurify` (HTML über `dangerouslySetInnerHTML`, mehr Risiko); C, ein eigener kleiner Parser (keine Abhängigkeit, aber eigene Fehlerquellen, keine Tabellen); ein Kopier-Button an jeder Antwort (von dir verworfen).

**Folgen:**
- Slack zeigt Antworten weiter als reinen Text (Entscheidung 0033); Sternchen bleiben dort sichtbar.
- Die Antwort auf der Vorgangsseite (Testformular) bleibt reiner Text.
- Der Prompt sagt der KI nicht, wann sie einen Codeblock nutzen soll. Das wäre eine eigene Änderung.

**Nachtrag (07.12.2026, dein Wunsch zu den Chatseiten, PR B `chat-pages`):** Jede Nachricht im Web-Chat lässt sich jetzt kopieren, auch die eigene und die festen Texte. Das Icon unter der Nachricht kopiert ihren Text genau so, wie er gespeichert ist: bei Antworten der KI also die Markdown-Quelle, unsichtbare Zeichen eingeschlossen. Kopieren von Codeblöcken bleibt wie oben. Die frühere Variante „Kopier-Button an jeder Antwort“ ist damit auf deinen Wunsch umgesetzt.
