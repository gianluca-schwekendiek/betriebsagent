#!/bin/sh
# Install the daily backup timer and the healthchecks.io ping URL, as root, after the first
# deploy (docs/OPERATIONS.md):
#   sh /opt/business-agent/ops/server/install-timer.sh <ping URL of healthchecks.io>
set -eu
url=${1:?usage: install-timer.sh https://hc-ping.com/<uuid>}
case "$url" in
  https://hc-ping.com/*) ;;
  *) echo "expected https://hc-ping.com/<uuid>" >&2; exit 2 ;;
esac

install -d -m 0750 -o root -g deploy /etc/business-agent
printf '%s\n' "$url" > /etc/business-agent/healthcheck-url
chown root:deploy /etc/business-agent/healthcheck-url
chmod 0640 /etc/business-agent/healthcheck-url

install -m 0644 /opt/business-agent/ops/server/business-agent-backup.service /etc/systemd/system/
install -m 0644 /opt/business-agent/ops/server/business-agent-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now business-agent-backup.timer
systemctl list-timers business-agent-backup.timer --no-pager
