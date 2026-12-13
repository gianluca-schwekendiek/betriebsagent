#!/bin/sh
# Self-test for the step "Test selection" of .github/workflows/ci.yml (decisions 0050, 0059). Runs
# the step's own script in a temporary repository, with a stand-in for gh that knows the commits
# with a green push run. Needs git and bash, so it runs only in the CI job `checks`.
set -eu
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/bin" "$work/repo/ops/git"

# The block under "run: |" of the step with "id: select", without its indentation.
awk '
  /^        id: select$/ { found = 1 }
  found && /^        run: \|$/ { block = 1; next }
  block && !/^(          |$)/ { exit }
  block { print substr($0, 11) }
' "$script_dir/../../.github/workflows/ci.yml" > "$work/step.sh"
if ! grep -q GITHUB_OUTPUT "$work/step.sh"; then
  echo 'FAIL: step not found in ci.yml' >&2
  exit 1
fi

# gh api "repos/.../runs?head_sha=<sha>&event=push&status=success" --jq ...: the number of runs.
cat > "$work/bin/gh" <<'GH'
#!/bin/sh
[ ! -e "$GREEN.down" ] || exit 1
case $2 in *"&event=push&status=success"*) ;; *) exit 1 ;; esac
sha=${2#*head_sha=}
grep -c -x "${sha%%&*}" "$GREEN" || true
GH
chmod +x "$work/bin/gh"
cp "$script_dir/docs-only.sh" "$work/repo/ops/git/"

# Every git command reaches only the temporary repository, without the settings of this computer.
export GIT_DIR="$work/repo/.git" GIT_WORK_TREE="$work/repo"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=Person GIT_AUTHOR_EMAIL=person@example.test
export GIT_COMMITTER_NAME=Person GIT_COMMITTER_EMAIL=person@example.test
export PATH="$work/bin:$PATH" GREEN="$work/green"
export GITHUB_OUTPUT="$work/output" GITHUB_REPOSITORY=owner/repo
cd "$work/repo"
git init -q -b main
fail=0

change() { # change <path>: one commit on the current branch
  mkdir -p "$(dirname "$1")"
  echo x >> "$1"
  git add "$1"
  git commit -q -m 'feat: x'
}
merge() { # merge <branch>: into main, with a merge commit as GitHub makes it
  git checkout -q main
  git merge -q --no-ff -m "Merge $1" "$1"
  git update-ref refs/remotes/origin/main main
}
green() { # green <commit>...: only these have a green push run
  : > "$GREEN"
  for commit in "$@"; do git rev-parse "$commit" >> "$GREEN"; done
}
expect() { # expect <reason> <case>; every reason except "changes" skips the tests
  : > "$GITHUB_OUTPUT"
  if [ "$1" = changes ]; then skip=false; else skip=true; fi
  out=$(GITHUB_REF="refs/heads/$(git branch --show-current)" \
    bash --noprofile --norc -eo pipefail "$work/step.sh" 2>/dev/null) || out=failed
  if [ "$out" != "tests skipped: $skip ($1)" ] || ! grep -qx "skip_tests=$skip" "$GITHUB_OUTPUT"; then
    printf 'FAIL: expected %s, got "%s" for: %s\n' "$1" "$out" "$2" >&2
    fail=1
  fi
}

change backend/app.py
git update-ref refs/remotes/origin/main main

git checkout -q -b docs-a
change docs/STATUS.md
green
expect changes 'branch: documentation only, the main commit has no green run'
green main
expect docs-only 'branch: documentation only, the main commit has a green run'
: > "$GREEN.down"
expect changes 'branch: documentation only, the runs cannot be read'
rm "$GREEN.down"
change README.md
expect docs-only 'branch: a second push with documentation only'

git checkout -q -b code main
change backend/app.py
change docs/CODE.md
expect changes 'branch: code in an earlier commit, documentation in the last'

merge code
green
expect changes 'main: merge of a branch without a green run'
green code
expect tested-on-branch 'main: merge with the files of a green branch commit'

git checkout -q -b docs-b main
change docs/OTHER.md
expect changes 'branch: the newest main commit has no green run yet'
green main
expect docs-only 'branch: the newest main commit has a green run'

merge docs-b
green docs-b
expect tested-on-branch 'main: merge of a documentation branch with a green run'
green main^1
expect docs-only 'main: documentation only, the commit before has a green run'
green
expect changes 'main: documentation only, no green run'

# A branch that took main in starts from the newest main commit.
git checkout -q docs-a
git merge -q -m 'Merge main' main
green main^1
expect changes 'branch: took main in, its newest commit has no green run'
green main
expect docs-only 'branch: took main in, its newest commit has a green run'

if [ "$fail" -eq 0 ]; then echo "select-tests: all cases passed"; fi
exit "$fail"
