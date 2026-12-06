# 0026 Freigaberegeln, API und Oberfläche

Datum: 30.11.2026 · Status: angenommen · Meilenstein 3 · ergänzt 0008 · Inhalte von Vorgängen aus dem Testformular sieht seit 0048 nur die fragende Person

**Kontext:** M3 braucht eine Freigabe-Queue, einen Verlauf und eine Möglichkeit, Anfragen zu stellen. Chat und Slack kommen in M5, das Dashboard mit Live-Daten in M8.

**Entscheidung:**
- Einzige Aktion ist `create_ticket` in `mock-tickets`. Das Aktionsformat hat eine Version, keine Standardwerte und lässt keine unbekannten Felder zu.
- Entscheiden und klären darf, wer zum Bereich Support gehört und die Rolle Mitarbeiter oder Leitung hat, auch bei eigenen Anfragen. Nur diese Personen dürfen Testanfragen stellen.
- Möglich sind freigeben, geänderte Werte freigeben und ablehnen. Aktion und Zielsystem lassen sich nicht ändern. Dieselbe Entscheidung noch einmal zu senden, ändert nichts. Eine veraltete Seite oder eine widersprüchliche Entscheidung ergibt 409. Ungültige Werte ergeben 422, die Anfrage bleibt dann offen.
- Jede schreibende Anfrage prüft Herkunft, CSRF-Token, vollständige Anmeldung und ein aktives Konto. Rollen und Bereiche werden jedes Mal neu gelesen. Der Bereichsfilter ist Teil jeder Abfrage.
- Die Seiten zeigen Text von Nutzern, Modell und Zielsystemen nur als reinen Text und machen unsichtbare Zeichen sichtbar (`[U+XXXX]`). Die Begründung der KI ist als ungeprüft gekennzeichnet. Das Testformular weist auf die KI hin.
- Nach 401, 403 oder 404 zeigen die Seiten keine alten Daten mehr, und beim Verlassen einer Seite werden ihre Daten verworfen. Endet die Sitzung, führt die Seite zur Anmeldung.
- Die Seiten laden ihre Daten alle 5 Sekunden neu. Jede Anfrage verlängert die Sitzung, die sonst nach 30 Minuten ohne Aktivität endet. Deshalb pausiert das Nachladen 5 Minuten nach der letzten Eingabe und läuft bei der nächsten sofort weiter (Entwurfswerte). Auf einer offenen Seite endet die Sitzung damit spätestens etwa 35 Minuten nach der letzten Eingabe. Als Eingabe zählen Tastatur, Klick, Tippen und Mausrad, nicht die reine Mausbewegung: Ob Browser sie auch ohne echte Bewegung melden, ist nicht geklärt.
- Es bleibt bei eigenen, schlanken Komponenten. Für diese Seiten ist kein UI-Baukasten (0008) nötig.

**Alternativen:** Freigabe nur durch eine zweite Person; WebSocket schon in M3; Anfragen ohne vorherige Eingabe kennzeichnen, sodass der Server die Sitzung dafür nicht verlängert (hätte bestehende Anmeldefunktionen geändert); keine Pause (der Timeout bliebe wirkungslos).

**Folgen:**
- Während der Pause zeigt die Seite einen alten Stand. Der Fingerabdruck verhindert, dass dann versehentlich etwas anderes freigegeben wird.
- Dass ein Mensch einen Trick im Text übersieht, lässt sich nicht ausschließen.
- Live-Daten per WebSocket folgen in M8, die Autonomie-Regeln später.
