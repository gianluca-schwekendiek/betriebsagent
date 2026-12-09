# 0058 CI: Testjobs auf arm64

Datum: 09.12.2026 · Status: angenommen · nach Meilenstein 9 · ergänzt 0036, 0042 und 0056

**Kontext:** Das Guthaben für Actions (12 USD im Monat, für alle Repos des Kontos) war am 09.12.2026 brutto aufgebraucht: 12,68 USD, davon 10,21 USD für dieses Repo. Ein PR kostet etwa 39 Minuten, davon 34 in `unit` und `stack`. Eine Minute auf Linux x64 kostet 0,006 USD, auf Linux arm64 0,005 USD. Der Server läuft auf arm64, der Job `images` baut schon auf `ubuntu-26.04-arm`.

**Entscheidung (09.12.2026, per Dialog, Variante B1):**
- `unit` und `stack` laufen auf `ubuntu-26.04-arm`.
- `stack` installiert gVisor aus demselben Release (`release-20261123.2`) als `gvisor-aarch64.tar.bz2`. Der SHA-512 stimmt mit `SHA512SUMS` des Releases überein und mit dem Wert in `ops/server/setup.sh`.
- Geprüft vor der Umstellung: Alle 105 Pakete in `uv.lock` haben Wheels für Linux aarch64 oder sind reines Python; die nativen npm-Pakete in `web/package-lock.json` gibt es auch für `linux-arm64`.

**Alternativen:**
- B2: nur `unit` auf arm64, etwa 5 % billiger statt etwa 15 %; gVisor bliebe auf x64.
- Alles auf x64 lassen.

**Folgen:**
- Getestet wird auf der Architektur des Servers. Auf amd64 laufen die Tests nur noch lokal (Docker Desktop).
- Ist arm64 langsamer, schrumpft die Ersparnis. Dauer und Minuten zeigt der Push-Lauf.
- Scheitert gVisor auf dem arm64-Runner, fällt der Selbsttest der Sandbox rot aus; dann wird B2 neu vorgelegt.
