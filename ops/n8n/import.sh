#!/bin/sh
# One-shot on every start: import the credentials, then import and publish the workflows from the
# repo that differ from n8n. n8n may already be running, and importing deactivates a workflow
# until it is published again, so unchanged workflows are left alone. Fixed IDs: a run overwrites
# the same rows.
# Secret values exist only in a temporary file inside this container.
set -eu
umask 077

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

token=$(cat /run/secrets/n8n_webhook_token)
mock_token=$(cat /run/secrets/mocks_api_token)
cat >"$tmp/credentials.json" <<JSON
[
  {"id":"PipelineToken001","name":"pipeline-token","type":"httpHeaderAuth","data":{"name":"X-Pipeline-Token","value":"$token"}},
  {"id":"MockToken0000001","name":"mock-token","type":"httpHeaderAuth","data":{"name":"X-Mock-Token","value":"$mock_token","allowedHttpRequestDomains":"domains","allowedDomains":"mocks"}}
]
JSON
n8n import:credentials --input="$tmp/credentials.json"

if [ -n "${JIRA_SITE_URL:-}" ]; then
  # Encrypted export (no --decrypted): only the IDs are used.
  n8n export:credentials --all --output="$tmp/existing.json"
  node /ops/jira-placeholder.js "$tmp/existing.json" "$tmp/jira.json"
  if [ -f "$tmp/jira.json" ]; then
    n8n import:credentials --input="$tmp/jira.json"
    echo "jira credential placeholder created"
  fi
fi

mkdir "$tmp/current" "$tmp/changed"
# Without an export (for example on the first start) every workflow counts as changed.
n8n export:workflow --all --separate --output="$tmp/current/" || echo "no workflow export"
ids=$(node /ops/changed-workflows.js /pipelines "$tmp/current" "$tmp/changed")
jira=$(node /ops/jira-published.js /pipelines "$tmp/current")
if [ -z "$ids" ]; then
  echo "workflows unchanged"
else
  n8n import:workflow --separate --input="$tmp/changed"
  for id in $ids; do
    n8n publish:workflow --id="$id"
  done
fi
if [ -n "$jira" ]; then
  # JIRA_SITE_URL is not set any more: take the Jira workflows offline and verify it.
  for id in $jira; do
    n8n unpublish:workflow --id="$id"
  done
  mkdir "$tmp/after"
  n8n export:workflow --all --separate --output="$tmp/after/"
  left=$(node /ops/jira-published.js /pipelines "$tmp/after")
  if [ -n "$left" ]; then
    echo "jira workflows are still published" >&2
    exit 1
  fi
  echo "jira workflows unpublished"
fi
# A running n8n applies published changes every 15 seconds (default): wait until it has.
if [ -n "$ids$jira" ] && node -e 'fetch("http://n8n:5678/healthz").then((r) => process.exit(r.ok ? 0 : 1), () => process.exit(1))'; then
  sleep 20
fi
echo "n8n import done"
