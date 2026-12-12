#!/bin/sh
# Checks all commits in BASE..HEAD (message, author, committer) for AI attribution.
# Without a usable BASE (new branch, force push), all commits reachable from HEAD are checked.
set -eu
base=${1:-}
head=$2
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

if [ -n "$base" ] && [ "$base" != "0000000000000000000000000000000000000000" ] \
  && git cat-file -e "${base}^{commit}" 2>/dev/null; then
  range="$base..$head"
else
  range=$head
fi

identity_pattern='(noreply@anthropic\.com|claude\[bot\]|copilot@github\.com|cursoragent@cursor\.com|aider@aider\.chat|noreply@openai\.com|\(aider\)|^(claude|copilot|cursor|cursor agent|aider|codex|devin-ai-integration\[bot\])[[:space:]]*<)'

# An assignment keeps the exit status, so "set -e" aborts if rev-list fails
# (a failing command substitution in a for word list would be ignored).
commits=$(git rev-list "$range")
status=0
count=0
for commit in $commits; do
  count=$((count + 1))
  if ! git log -1 --format=%B "$commit" | sh "$script_dir/check-commit-message.sh" - raw; then
    printf 'Commit %s: message contains AI attribution\n' "$commit" >&2
    status=1
  fi
  if git log -1 --format='%an <%ae>%n%cn <%ce>' "$commit" | grep -i -E -q -e "$identity_pattern"; then
    printf 'Commit %s: author or committer is an AI tool\n' "$commit" >&2
    status=1
  fi
done
if [ "$count" -eq 0 ]; then
  echo "no commits found in range $range" >&2
  exit 1
fi
echo "checked range: $range ($count commits)"
exit "$status"
