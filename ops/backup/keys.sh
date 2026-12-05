#!/bin/sh
# Keys of the backup (decision 0043), for people only, in the restic image:
#   docker compose --profile tools run --rm backup-key <command>
# init                 new repository password, shown once, and an SSH key for the Storage Box
# password             enter the password of an existing repository (restore on a new server)
# host <host>          trust the Storage Box's host key on port 23 (on first use)
# install <user@host>  put the public key on the Storage Box; asks for its password once
# show                 public key and trusted host keys; never the password
set -eu
dir=/run/backup-secrets
umask 077

key() {
  if [ ! -s "$dir/id_ed25519" ]; then
    ssh-keygen -q -t ed25519 -N "" -C "business-agent-backup" -f "$dir/id_ed25519"
  fi
}

case "${1:-show}" in
  init)
    if [ -s "$dir/restic_password" ]; then
      echo "a repository password exists already: keep it, the backup needs it" >&2
      exit 2
    fi
    head -c 32 /dev/urandom | base64 | tr -d '\n=' > "$dir/restic_password"
    key
    echo "repository password, shown only now; store it outside the server (without it, the"
    echo "backup cannot be read):"
    cat "$dir/restic_password"
    echo
    echo "public key for the Storage Box:"
    cat "$dir/id_ed25519.pub"
    ;;
  password)
    if [ ! -t 0 ]; then
      echo "run this command in your own terminal window" >&2
      exit 2
    fi
    printf "repository password (input is hidden): "
    trap 'stty echo' EXIT INT TERM
    stty -echo
    IFS= read -r password
    stty echo
    echo
    if [ -z "$password" ]; then
      echo "no password entered" >&2
      exit 2
    fi
    printf '%s' "$password" > "$dir/restic_password"
    key
    echo "password stored"
    ;;
  host)
    host=${2:?usage: host <storage box host>}
    ssh-keyscan -p 23 -t ed25519 "$host" 2>/dev/null > "$dir/known_hosts.new"
    if [ ! -s "$dir/known_hosts.new" ]; then
      rm -f "$dir/known_hosts.new"
      echo "no host key from $host on port 23" >&2
      exit 1
    fi
    mv "$dir/known_hosts.new" "$dir/known_hosts"
    # Hetzner's docs list no fingerprints (read 04.12.2026): trusted on first use from here.
    echo "trusted on first use; fingerprint:"
    ssh-keygen -l -f "$dir/known_hosts"
    ;;
  install)
    target=${2:?usage: install <user>@<storage box host>}
    key
    ssh -p 23 -o UserKnownHostsFile="$dir/known_hosts" -o StrictHostKeyChecking=yes \
      "$target" install-ssh-key < "$dir/id_ed25519.pub"
    ;;
  show)
    if [ -s "$dir/id_ed25519.pub" ]; then cat "$dir/id_ed25519.pub"; else echo "no SSH key"; fi
    if [ -s "$dir/known_hosts" ]; then ssh-keygen -l -f "$dir/known_hosts"; else echo "no host key"; fi
    if [ -s "$dir/restic_password" ]; then echo "repository password: stored"; else echo "repository password: missing"; fi
    ;;
  *)
    echo "commands: init | password | host <host> | install <user@host> | show" >&2
    exit 2
    ;;
esac
