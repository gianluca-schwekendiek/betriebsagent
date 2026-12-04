#!/bin/sh
# Deploy one commit of main (decision 0042), only started by a person:
#   ssh deploy@<server> ./deploy <commit>
# Pulls the images that the CI built for exactly that commit from GHCR, checks the commit out,
# keeps its tag in .env for every later compose command, and starts the stack; the migrations
# run before api. If the images are missing, nothing changes.
set -eu
commit=${1:?usage: deploy <commit>}
cd /opt/business-agent

git fetch --quiet origin
full=$(git rev-parse --verify --quiet "$commit^{commit}") || {
  echo "unknown commit: $commit" >&2
  exit 2
}
if ! git merge-base --is-ancestor "$full" origin/main; then
  echo "only commits on main have images: $full" >&2
  exit 2
fi

# First the images, then the code: a failed pull leaves everything as it was.
IMAGE_TAG=$full docker compose pull --quiet
git checkout --quiet --detach "$full"
if grep -q '^IMAGE_TAG=' .env; then
  sed -i "s/^IMAGE_TAG=.*/IMAGE_TAG=$full/" .env
else
  printf 'IMAGE_TAG=%s\n' "$full" >> .env
fi
docker compose up -d --wait --wait-timeout 300 --no-build --remove-orphans
docker compose ps --format '{{.Service}}\t{{.Status}}'
echo "deployed $full"
