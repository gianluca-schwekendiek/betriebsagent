#!/bin/sh
# First part of a restore (decision 0043), in the restic image: the volumes and the database dumps
# of one snapshot, by default the newest. Only into a fresh environment: nothing else may run.
set -eu
. /ops/common.sh

snapshot=${RESTORE_SNAPSHOT:-latest}
repo snapshots --host "$HOST"
# The snapshot holds /backup/...; restored to /, every file lands in its mounted volume.
repo restore "$snapshot" --host "$HOST" --target /
echo "files of snapshot $snapshot restored"
