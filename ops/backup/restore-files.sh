#!/bin/sh
# First part of a restore (decision 0043), in the restic image: the volumes and the database dumps
# of one snapshot, by default the newest. Only into a fresh environment: nothing else may run, and
# the volumes of the application must be empty, otherwise old and restored files would mix.
set -eu
. /ops/common.sh

for volume in /backup/volumes/*; do
  if [ -n "$(ls -A "$volume")" ]; then
    echo "not a fresh environment: $volume is not empty (docs/OPERATIONS.md, section 7)" >&2
    exit 2
  fi
done

snapshot=${RESTORE_SNAPSHOT:-latest}
repo snapshots --host "$HOST"
# The snapshot holds /backup/...; restored to /, every file lands in its mounted volume.
repo restore "$snapshot" --host "$HOST" --target /
echo "files of snapshot $snapshot restored"
