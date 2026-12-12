#!/bin/sh
# Self-test for check-commit-range.sh: who may be author or committer. Needs git, so it runs only
# in the CI job `checks`; the dev image has no git.
set -eu
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git init -q "$work"
cd "$work"
fail=0

commit() { # commit <author name> <author email> <committer name> <committer email>
  GIT_AUTHOR_NAME=$1 GIT_AUTHOR_EMAIL=$2 GIT_COMMITTER_NAME=$3 GIT_COMMITTER_EMAIL=$4 \
    git -c core.hooksPath=/dev/null -c commit.gpgsign=false commit -q --allow-empty -m 'feat: x'
}

expect() { # expect <ok|reject> <author name> <author email> [committer name] [committer email]
  commit "$2" "$3" "${4:-$2}" "${5:-$3}"
  if sh "$script_dir/check-commit-range.sh" "$(git rev-parse HEAD^)" "$(git rev-parse HEAD)" \
    >/dev/null 2>&1; then result=ok; else result=reject; fi
  if [ "$result" != "$1" ]; then
    printf 'FAIL: expected %s, got %s for: %s <%s>\n' "$1" "$result" "$2" "$3" >&2
    fail=1
  fi
}

person=person@example.test
bot='41898282+claude[bot]@users.noreply.github.com'
commit Person "$person" Person "$person"
expect ok Person "$person"
expect ok 'Claudette Person' "$person"
expect ok 'dependabot[bot]' '49699333+dependabot[bot]@users.noreply.github.com'
expect reject Claude noreply@anthropic.com
expect reject claude "$person"
# The GitHub action commits under this name; a changed name does not hide the address.
expect reject 'claude[bot]' "$bot"
expect reject 'Project Bot' "$bot"
expect reject Person "$person" 'claude[bot]' "$bot"

if [ "$fail" -eq 0 ]; then echo "check-commit-range: all cases passed"; fi
exit "$fail"
