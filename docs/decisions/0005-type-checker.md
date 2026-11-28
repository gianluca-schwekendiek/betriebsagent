# 0005 Typprüfer

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** CLAUDE.md verlangt strikte Typprüfung, legt das Werkzeug aber nicht fest. Stand 27.11.2026: basedpyright im Wartungsmodus, pyright seit dem 9.9. ohne Release, ty in Beta.

**Entscheidung:** mypy 2.4.1 mit `strict = true`, `warn_unreachable` und zusätzlichen Fehlercodes, dazu das Pydantic-Plugin. SQLAlchemy 2.1 braucht kein Plugin.

**Alternativen:** pyrefly (jung, SQLAlchemy ungeprüft), pyright (braucht Node), basedpyright (Wartungsmodus), ty (Beta).

**Folgen:** Kein Node für die Python-Typprüfung nötig. Die Web-Typprüfung läuft getrennt mit `tsc -b` (TypeScript 7).
