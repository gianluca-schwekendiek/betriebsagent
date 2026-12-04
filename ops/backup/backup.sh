#!/bin/sh
# Encrypted backup to the second location (decision 0043), in the restic image: the database dumps
# from backup-dump and the volumes with secrets and state. Kept: 7 daily, 4 weekly and 3 monthly
# snapshots. The first run creates the repository. Afterwards, the plain dumps leave the server.
set -eu
. /ops/common.sh

if ! repo cat config >/dev/null 2>&1; then
  repo init
fi
repo backup --host "$HOST" --tag daily /backup
repo forget --host "$HOST" --keep-daily 7 --keep-weekly 4 --keep-monthly 3 --prune
repo check
rm -rf /backup/staging/databases
echo "backup done"
