#!/bin/sh
# Reads changed paths, one per line (git diff --no-renames --name-only), and succeeds only if
# every path is documentation that no test reads: files under docs/ and Markdown files in the
# root folder (decision 0059). Other Markdown files count as code: unit tests check
# pipelines/*/README.md. An empty list fails, so a run without a visible change still tests.
set -eu
count=0
while IFS= read -r path || [ -n "$path" ]; do
  [ -n "$path" ] || continue
  count=$((count + 1))
  case $path in
    docs/*) ;;
    */*) exit 1 ;;
    *.md) ;;
    *) exit 1 ;;
  esac
done
[ "$count" -gt 0 ]
