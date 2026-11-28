# 0002 Commit-Nachrichten

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Code und Bezeichner sind englisch, die Doku ist deutsch. Die Form der Commit-Nachrichten war offen.

**Entscheidung:** Englisch nach Conventional Commits, z. B. `feat(auth): add session login`. Keine KI-Attribution; das prüfen der commit-msg-Hook (`.githooks/commit-msg`) und die CI (`ops/git/check-commit-range.sh`).

**Alternativen:** Englisch in freier Form; Deutsch mit oder ohne Conventional Commits.

**Folgen:** Typ und Modul sind maschinenlesbar. Der Hook greift nur nach `git config core.hooksPath .githooks`; die CI prüft unabhängig davon.
