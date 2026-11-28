#!/bin/sh
# Self-test for check-commit-message.sh. Runs in CI and in "tasks.sh lint".
set -eu
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
check="$script_dir/check-commit-message.sh"
fail=0

expect() { # expect <ok|reject> <message> [mode]
  if printf '%s\n' "$2" | sh "$check" - "${3:-hook}" >/dev/null 2>&1; then result=ok; else result=reject; fi
  if [ "$result" != "$1" ]; then
    printf 'FAIL: expected %s, got %s (%s) for: %s\n' "$1" "$result" "${3:-hook}" "$2" >&2
    fail=1
  fi
}

expect ok 'feat(auth): add session login'
expect ok 'docs: describe Claude models available via Bedrock'
expect ok 'docs: forbid Co-Authored-By and Claude-Session trailers'
expect ok '## Summary' raw
expect reject 'feat: x

# Co-Authored-By: Claude <noreply@anthropic.com>'
expect reject 'feat: x

# Generated with [Claude Code](https://claude.com/claude-code)'
expect reject '## Generated with [Claude Code](https://claude.com/claude-code)' raw
expect ok 'feat: x

# ------------------------ >8 ------------------------
+Co-Authored-By: Claude <noreply@anthropic.com>'
expect reject 'feat: x

# ------------------------ >8 ------------------------
Co-Authored-By: Claude <noreply@anthropic.com>' raw
expect reject 'feat: x

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>'
expect reject 'feat: x

co-authored-by: Claude <noreply@anthropic.com>'
expect reject 'feat: x

🤖 Generated with [Claude Code](https://claude.com/claude-code)'
expect reject 'feat: x

Claude-Session: https://claude.ai/code/session_0123'
expect reject 'feat: x

Co-authored-by: Copilot <copilot@github.com>'
expect reject 'feat: x

Agent-Logs-Url: https://github.com/o/r/agents/1'
expect reject 'feat: x

Made with Cursor'
expect reject 'aider: fix bug'
expect reject 'feat: x

Co-authored-by: aider (some-model) <aider@aider.chat>'
expect reject 'feat: x

Generated with [Codex](https://openai.com/codex/).'

if [ "$fail" -eq 0 ]; then echo "check-commit-message: all cases passed"; fi
exit "$fail"
