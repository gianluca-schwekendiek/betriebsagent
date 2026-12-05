#!/bin/sh
# Daily backup on the server (decision 0043), started by business-agent-backup.timer as deploy.
# Reports start and exit status to healthchecks.io: a missing or failed run sends an e-mail. Only
# times and the status leave the server, no content. The ping URL lies in
# /etc/business-agent/healthcheck-url (root writes it, deploy reads it).
set -u
cd /opt/business-agent

url=""
if [ -r /etc/business-agent/healthcheck-url ]; then
  url=$(cat /etc/business-agent/healthcheck-url)
fi
ping() {
  # A failed ping must never stop the backup.
  if [ -n "$url" ]; then
    curl -fsS -m 10 --retry 5 -o /dev/null "$url$1" || true
  fi
}

ping /start
docker compose --profile ops run --rm backup
status=$?
ping "/$status"
exit "$status"
