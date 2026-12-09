#!/bin/sh
# Self-test for docs-only.sh. Runs in CI and in "tasks.sh lint".
set -eu
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
check="$script_dir/docs-only.sh"
fail=0

expect() { # expect <docs|tests> <paths, one per line>
  if printf '%s\n' "$2" | sh "$check" >/dev/null 2>&1; then result=docs; else result=tests; fi
  if [ "$result" != "$1" ]; then
    printf 'FAIL: expected %s, got %s for: %s\n' "$1" "$result" "$2" >&2
    fail=1
  fi
}

expect docs 'docs/STATUS.md'
expect docs 'docs/decisions/0059-ci-docs-only.md
docs/STATUS.md
CLAUDE.md
README.md'
expect docs 'docs/diagrams/architecture.svg'
expect tests ''
expect tests 'backend/app/main.py'
expect tests 'docs/STATUS.md
backend/app/main.py'
expect tests 'pipelines/lexware/README.md'
expect tests 'web/README.md'
expect tests '.github/workflows/ci.yml'
expect tests 'docker-compose.yml'
expect tests 'docs'
expect tests '"docs/\303\244nderung.md"'
# Without a trailing newline, the last path still counts.
if printf 'docs/STATUS.md\nbackend/app/main.py' | sh "$check" >/dev/null 2>&1; then
  echo 'FAIL: a last path without newline was not read' >&2
  fail=1
fi

if [ "$fail" -eq 0 ]; then echo "docs-only: all cases passed"; fi
exit "$fail"
