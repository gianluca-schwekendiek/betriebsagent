# 0001 Git-Hosting und CI

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** CLAUDE.md legt Git-Hosting und CI nicht fest. GitHub Free bietet Branch-Schutz und Rulesets nur für öffentliche Repos.

**Entscheidung:** GitHub, privates Repo im Free-Plan, GitHub Actions. Die Regeln aus CLAUDE.md (kein direkter Commit auf main, kein Force-Push, CI grün) gelten organisatorisch; die CI meldet Verstöße, blockiert aber keinen Merge.

**Alternativen:** GitHub Pro (Kosten), öffentliches Repo, GitLab.com (400 Minuten), Codeberg (nur FOSS), Forgejo auf dem VPS (ab M9).

**Folgen:** Rund 2.000 Linux-Minuten im Monat (12 USD Guthaben). Ein späterer Wechsel auf Pro aktiviert Rulesets ohne Codeänderung.
