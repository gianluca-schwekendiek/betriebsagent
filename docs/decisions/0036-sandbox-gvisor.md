# 0036 Sandbox mit gVisor als Docker-Runtime

Datum: 03.12.2026 · Status: angenommen · vor Meilenstein 6 · ersetzt in 0027 „Produktwahl offen“

**Kontext:** 0027 verlangt die Wahl des Produkts nach Tests, auch unter Windows mit Docker Desktop. In M6 läuft in der Sandbox unser eigener Parser auf fremden Rechnungsdateien (XML, PDF), kein Code der KI. Du hast am 03.12.2026 entschieden, nur gVisor zu testen. Getestet wurde `release-20261123.2` (Apache-2.0, Tarball mit SHA-256 und SHA-512 geprüft) mit der Plattform Systrap, die laut [gVisor-Doku](https://gvisor.dev/docs/architecture_guide/platforms) kein KVM braucht:
- lokal unter Docker Desktop 29.9.3 mit WSL2-Kernel 6.18 (registrierte Runtimes: `runc`, `nvidia`);
- unter Linux in GitHub Actions: Ubuntu 26.04, Kernel 7.0, Docker 29.4.2, AppArmor aktiv, `kernel.apparmor_restrict_unprivileged_userns = 1` (Lauf 47008476515 auf einem Wegwerf-Branch, danach gelöscht).

| | Docker Desktop | Linux |
| --- | --- | --- |
| A2: runsc im Runner-Container, je Auftrag `runsc --rootless do` | läuft mit eigenem seccomp-Profil (Docker-Standard plus 15 Aufrufe für Namespaces und Mounts; mit dem Standardprofil `operation not permitted`). Kein Netz, Token des Runners unsichtbar, Schreiben bleibt im Sandkasten, `ulimit -v`, `-t` und `-f` greifen, 4 Formate gleich gelesen, Start 0,049 s | scheitert: mit dem AppArmor-Standardprofil beim Netz-Setup, mit `apparmor=unconfined` an der Sperre für User-Namespaces |
| A1: Runner-Container mit `runtime: runsc` | nicht möglich ohne Eingriff in die Engine-Konfiguration (`unknown or invalid runtime name: runsc`) | läuft: 4 Formate gleich gelesen, `ulimit -v` und `-t` greifen, Start eines Prozesses 0,024 s. Der Auftrag teilt Netz und Dateien mit dem Runner, `unshare -rn` ist nicht erlaubt, eine Fork-Bombe beendet den ganzen Runner |

Weitere Befunde: `ulimit -u` setzt gVisor nicht durch; die Prozessgrenze setzt erst der Container. Laut Hilfe von `runsc do` ist dieser Befehl „to be used for testing only“. `runsc install` lädt Zusatzbinaries selbst nach und warnt, dass das „in a few weeks“ aufhört ([gVisor-Issue 13718](https://gvisor.dev/issue/13718)).

**Entscheidung (Variante A1 mit Ergänzungen, von dir am 03.12.2026 gewählt):**
- Produkt ist gVisor mit der Plattform Systrap. Die Version ist fest, der Tarball wird mit SHA-512 geprüft.
- Ein eigener Dienst `sandbox` läuft unter `runtime: runsc`. `api` bekommt weiter keinen Zugriff auf Docker.
- Der Runner hat kein Netz (`network_mode: none`) und keine Secrets. Datei und Ergebnis tauscht er mit `api` über ein eigenes Volume aus.
- Ein Auftrag je Start: Der Runner beendet sich nach jedem Auftrag, Docker startet ihn neu. So läuft jeder Auftrag in einem frischen Sandkasten.
- Grenzen: Speicher, CPU und Prozesszahl am Container; je Auftrag `ulimit -v`, `-t` und `-f`, ein Zeitlimit und eine Größengrenze für das Ergebnis. `api` behandelt das Ergebnis als fremde Daten.
- Lokal unter Docker Desktop läuft derselbe Runner mit `runc`, also ohne gVisor, sichtbar gekennzeichnet und nur mit Testdaten. CI und VPS nutzen `runsc`. Im Produktivbetrieb startet der Runner ohne gVisor nicht.
- Auf Linux-Hosts wird gVisor aus dem geprüften Tarball installiert, nicht über den automatischen Download von `runsc install`.
- Runner und `api` teilen das Volume und dieselbe Nutzer-ID (ergänzt nach dem Review vom 03.12.2026): `api` übergibt einen Auftrag nach dem anderen, damit ein kompromittierter Parser keinen fremden Auftrag sieht. Beide Seiten schreiben ohne Links zu folgen (`O_NOFOLLOW`, `O_EXCL`, über den Ordner-Deskriptor). Der Runner beendet als PID 1 alle übrigen Prozesse, bevor er das Ergebnis schreibt.

**Alternativen:** A2, runsc im Runner je Auftrag (läuft unter Ubuntu nicht ohne eigenes AppArmor-Profil auf dem Host; laut gVisor nur zum Testen); microVM wie Firecracker oder Kata (braucht `/dev/kvm`, für Docker Desktop und Hetzner Cloud gibt es nur inoffizielle Hinweise, dass es fehlt); WebAssembly (kein offizielles `python.wasm`, zlib fehlt laut Stand März 2026 im offiziellen WASI-Build); gehostete Sandboxen (Daten verlassen den eigenen Server); Bubblewrap (0027).

**Folgen:**
- Die Isolation durch gVisor wird nur in der CI und auf dem VPS geprüft. Lokal prüfen die Tests die Funktion und die Grenzen, die `runc` durchsetzt.
- Die CI und der VPS brauchen eine einmalige Einrichtung des Hosts: gVisor installieren und als Runtime eintragen. Für den VPS steht das in `ops/` (M9).
- Der Neustart je Auftrag kostet Zeit. Gemessen am 03.12.2026 lokal (ohne gVisor): ein einzelner Auftrag dauert 0,4 bis 0,8 s. Folgen Aufträge direkt aufeinander, wartet Docker vor jedem Neustart länger; 9 Aufträge hintereinander dauerten 0,4, 0,8, 0,6, 1,0, 1,4, 2,2, 3,8, 6,8 und 13,4 s. Bei vielen Rechnungen auf einmal staut sich das; `api` wartet höchstens `SANDBOX_TIMEOUT_SECONDS` (120 s) auf ein Ergebnis.
- Geprüft seit Meilenstein 9: Der Selbsttest des Runners besteht in der CI auf arm64 und auf dem Server.
