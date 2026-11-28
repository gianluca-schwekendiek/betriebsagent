#!/bin/sh
# Checks a commit message for AI attribution.
# Usage: check-commit-message.sh <file|-> [raw]
#   default: hook mode, only the diff below the scissors line of "git commit -v" is ignored
#   raw:     check the text verbatim (CI: final commit messages, pull request title and body)
# Comment lines (#) are never dropped: with "git commit -m" they stay in the final message.
# Exit 0: clean. Exit 1: attribution found. POSIX sh + grep -E only (works with Git for Windows).
set -euf

src=${1:--}
mode=${2:-hook}

if [ "$mode" = "raw" ]; then
  if [ "$src" = "-" ]; then content=$(cat); else content=$(cat -- "$src"); fi
elif [ "$src" = "-" ]; then
  content=$(sed -e '/^# -\{24\} >8 -\{24\}$/,$d')
else
  content=$(sed -e '/^# -\{24\} >8 -\{24\}$/,$d' -- "$src")
fi

# Case-insensitive POSIX ERE, one per line. Deliberately not the bare word "Claude":
# the project uses Claude models via Bedrock and may name them in messages.
# Trailer patterns also match after leading "#" (comment lines, Markdown headings).
patterns='^[[:space:]#]*co-authored-by:.*(noreply@anthropic\.com|copilot@github\.com|cursoragent@cursor\.com|aider@aider\.chat|noreply@openai\.com)
^[[:space:]#]*co-authored-by:[[:space:]]*(claude|copilot|cursor|aider|codex|devin|gemini)([[:space:](<]|$)
^[[:space:]#]*claude-session:
^[[:space:]#]*agent-logs-url:
generated (with|by) \[?(claude( code)?|codex|copilot|cursor|aider|gemini)
claude\.(ai|com)/(claude-code|code)
made with cursor
^aider: '

status=0
old_ifs=$IFS
IFS='
'
for pattern in $patterns; do
  if printf '%s\n' "$content" | grep -i -E -q -e "$pattern"; then
    printf 'Commit rejected: AI attribution found (pattern: %s)\n' "$pattern" >&2
    status=1
  fi
done
IFS=$old_ifs
exit "$status"
