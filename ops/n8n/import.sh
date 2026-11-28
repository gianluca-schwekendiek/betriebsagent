#!/bin/sh
# One-shot before n8n main starts: import credentials and workflows from the repo, then publish
# the workflows. Credentials and workflows carry fixed IDs, so every run overwrites the same rows.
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

for dir in /pipelines/*/workflows; do
  [ -d "$dir" ] || continue
  n8n import:workflow --separate --input="$dir"
  for file in "$dir"/*.json; do
    id=$(node -e 'process.stdout.write(require(process.argv[1]).id)' "$file")
    n8n publish:workflow --id="$id"
  done
done
echo "n8n import done"
