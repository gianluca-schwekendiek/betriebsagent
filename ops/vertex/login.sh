#!/bin/sh
# Signs your Google account in for Vertex AI with Application Default Credentials (decision 0062),
# for people only: docker compose run --rm vertex-login
#
# gcloud runs only in this container. It prints a link; you sign in with your browser and paste
# the code back. The credentials go straight into the volume vertex_secrets, readable only by the
# API user, and never onto your disk. Nothing is printed of them.
set -eu

TARGET=/run/vertex-secrets/credentials.json
config=$(mktemp -d)
trap 'rm -rf "$config"' EXIT
export CLOUDSDK_CONFIG="$config"

# The quota project would be the one in the gcloud configuration; there is none here. The app
# names its project in every call instead (VERTEX_PROJECT).
gcloud auth application-default login --no-launch-browser --disable-quota-project

file="$config/application_default_credentials.json"
if [ ! -s "$file" ]; then
  echo "no credentials written; nothing stored" >&2
  exit 1
fi
install -m 0400 -o 10001 -g 10001 "$file" /run/vertex-secrets/.credentials.json.tmp
mv -f /run/vertex-secrets/.credentials.json.tmp "$TARGET"
echo "Google account stored for Vertex AI; delete it with: docker compose run --rm vertex-key delete"
