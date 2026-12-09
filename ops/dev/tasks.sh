#!/bin/sh
# Tasks inside the dev container. Usage: docker compose run --rm dev <task>
set -eu
cd /srv

py_sync() { uv sync --locked --quiet; }

web_sync() {
  # node_modules lives in a named volume (Linux binaries, fast); reinstall when the lockfile changes.
  want=$(sha256sum web/package-lock.json | cut -d ' ' -f 1)
  marker=web/node_modules/.lock-sha256
  if [ "$(cat "$marker" 2>/dev/null || true)" != "$want" ]; then
    (cd web && npm install --no-save --ignore-scripts --no-audit --no-fund)
    printf '%s\n' "$want" > "$marker"
  fi
}

lint() {
  py_sync
  ruff check .
  ruff format --check .
  lint-imports
  sh ops/git/test-check-commit-message.sh
  sh ops/git/test-docs-only.sh
  web_sync
  (cd web && npm run lint)
}

typecheck() {
  py_sync
  mypy
  web_sync
  (cd web && npm run typecheck)
}

tests() {
  py_sync
  pytest
  web_sync
  (cd web && npm test)
}

# Known vulnerabilities in the locked packages (decision 0057); needs the network. Any finding fails.
audit() {
  # uv audit asks OSV about every package in uv.lock, all groups; in uv 0.13 a preview feature.
  uv audit --locked --preview-features audit-command
  # npm audit asks the npm registry about every package in package-lock.json, dev packages too.
  (cd web && npm audit --package-lock-only)
}

task=${1:-help}
[ "$#" -gt 0 ] && shift
case "$task" in
  lint) lint ;;
  format) py_sync; ruff format .; ruff check --fix . ;;
  typecheck) typecheck ;;
  test) tests ;;
  # Only the tests of the web UI, for example after a change in web/ alone.
  web-test) web_sync; (cd web && npm test) ;;
  check) lint; typecheck; tests ;;
  audit) audit ;;
  migrate) py_sync; alembic -c pyproject.toml upgrade head; python -m app.workflows.cli migrate ;;
  revision) py_sync; alembic -c pyproject.toml revision --autogenerate -m "$*" ;;
  e2e) py_sync; pytest backend/tests/e2e ;;
  # Phases of the restart test (CLAUDE.md), only in the e2e service and with --no-deps.
  restart-*) py_sync; python -m tests.restart.phases "${task#restart-}" ;;
  # Phases of the knowledge acceptance test (CLAUDE.md), only in the e2e service.
  knowledge-prepare|knowledge-change|knowledge-verify)
    py_sync; python -m tests.knowledge_acceptance.phases "${task#knowledge-}" ;;
  # Phases of the restore test (decision 0043, CLAUDE.md), only in the e2e service.
  backup-prepare|backup-approve|backup-verify)
    py_sync; python -m tests.backup_acceptance.phases "${task#backup-}" ;;
  knowledge-files) py_sync; python ops/dev/knowledge_files.py ;;
  invoice-files) py_sync; python ops/dev/invoice_files.py ;;
  lock) uv lock; (cd web && npm install --package-lock-only --ignore-scripts --no-audit --no-fund) ;;
  test-logins) py_sync; python -m app.auth.cli test-logins ;;
  shell) exec sh ;;
  help)
    echo "tasks: lint | format | typecheck | test | web-test | check | audit | migrate | revision <title> | e2e | restart-prepare | restart-pending | restart-approve | restart-verify | knowledge-prepare | knowledge-change | knowledge-verify | backup-prepare | backup-approve | backup-verify | lock | knowledge-files | invoice-files | test-logins | shell"
    ;;
  *)
    echo "unknown task: $task" >&2
    exit 2
    ;;
esac
