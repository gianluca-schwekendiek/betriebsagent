# 0027 Sandbox

Datum: 30.11.2026 · Status: angenommen, Produktwahl in 0036 (03.12.2026) · Meilenstein 3

**Kontext:** Laut Plan entscheidet M3 zwischen Docker und Bubblewrap. Gebraucht wird die Sandbox erstmals in M6, zum Beispiel für Belege unbekannter Herkunft. Stand der Dokumentation: 30.11.2026.

- Pydantic AI hat in 2.69.0 beide Bausteine umbenannt. `DockerSandbox` heißt jetzt `DockerContainer`, weil „Sandbox“ eine Sicherheitsgrenze nahelegte, die ein normaler Container nicht bietet. `BubblewrapSandbox` heißt jetzt `BubblewrappedWorkspace` ([Release](https://github.com/pydantic/pydantic-ai/releases/tag/v2.69.0)).
- Laut [Doku](https://pydantic.dev/docs/ai/harness/bubblewrap-sandbox/) ist der Bubblewrap-Workspace keine Sandbox für nicht vertrauenswürdigen Code: Befehle teilen sich den Kernel mit dem Host und laufen als dessen Nutzer. Für nicht vertrauenswürdige Agents empfiehlt die Doku eine VM oder microVM.
- Laut [Docker-Doku](https://docs.docker.com/engine/install/linux-postinstall/) gibt die Gruppe `docker`, also der Zugriff auf den Docker-Socket, Rechte auf Root-Ebene. Für stärkere Isolation nennt sie den Rootless-Modus oder eine virtuelle Maschine.

**Entscheidung:**
- Bubblewrap wird nicht als Sandbox verwendet.
- `api` bekommt keinen Zugriff auf Docker und keinen Docker-Socket.
- Die Sandbox läuft in einem getrennten Runner. Welches Produkt dafür geeignet ist, wird nach Tests vor M6 entschieden.

**Alternativen:** Docker-Socket in `api`; Bubblewrap in `api`; schon in M3 ein Produkt festlegen, ohne es zu testen.

**Folgen:** M3 baut keine Sandbox und installiert `pydantic-ai-harness` nicht. Vor M6 braucht die Produktwahl einen eigenen Vorschlag mit Tests, auch unter Windows mit Docker Desktop.
