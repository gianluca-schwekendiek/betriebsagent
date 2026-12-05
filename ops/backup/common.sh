# Shared by backup.sh and restore-files.sh in the restic image (decision 0043). Sourced, not run.
# RESTIC_REPOSITORY: the Storage Box over SFTP on the server, a local folder in CI.
: "${RESTIC_REPOSITORY:?set BACKUP_REPOSITORY in .env}"
SECRETS=/run/backup-secrets
export RESTIC_PASSWORD_FILE="$SECRETS/restic_password"
# One host name for all snapshots, so that a new server finds the old ones.
HOST=business-agent
# Only the key and host key from the backup volume; keep the connection open during long scans.
SSH_ARGS="-i $SECRETS/id_ed25519 -o UserKnownHostsFile=$SECRETS/known_hosts"
SSH_ARGS="$SSH_ARGS -o StrictHostKeyChecking=yes -o ServerAliveInterval=60 -o ServerAliveCountMax=240"

repo() {
  case "$RESTIC_REPOSITORY" in
    sftp:*) restic -o "sftp.args=$SSH_ARGS" "$@" ;;
    *) restic "$@" ;;
  esac
}
