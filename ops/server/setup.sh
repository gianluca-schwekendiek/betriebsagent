#!/bin/bash
# One-time setup of the server (decision 0042), as root on a fresh Ubuntu 24.04 or 26.04 LTS (amd64 or arm64):
#   bash setup.sh
# Installs Docker from Docker's apt repository, gVisor from its checked release, automatic
# security updates and SSH with keys only, and creates the user deploy, who runs everything
# else. The firewall is the Hetzner Cloud Firewall in the console: Docker's published ports would
# bypass ufw (docs/OPERATIONS.md). Running it twice changes nothing more.
set -euo pipefail

GVISOR_RELEASE=release-20261123.2
# From the release's SHA512SUMS, read on 04.12.2026; the aarch64 value is the one in the CI.
declare -A GVISOR_SHA512=(
  [x86_64]=bd0c27a0ad9489d5df82bce740512311db01755e2bc5be66564bbdf8febddf8eec46881a1d02fc79f7b2d167b6a320dc7596259df4d20f2e8dcf36db2273e967
  [aarch64]=d2dc0e7456f80d47e52fdc6f84b820fb50f3c44c137e9e48b37ed692680b6dddc3335e8cbf65b5bc5851aa75e9da410b7b1cd21a5be402714456a23d070bd757
)
APP_DIR=/opt/business-agent

if [ "$(id -u)" -ne 0 ]; then
  echo "run as root" >&2
  exit 1
fi
. /etc/os-release
if [ "$ID" != ubuntu ] || { [ "$VERSION_ID" != 24.04 ] && [ "$VERSION_ID" != 26.04 ]; }; then
  echo "expected Ubuntu 24.04 or 26.04 LTS, found $PRETTY_NAME" >&2
  exit 1
fi
export DEBIAN_FRONTEND=noninteractive

echo "== packages and automatic security updates"
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl git unattended-upgrades bzip2
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
# Security updates may need a restart; the containers come back (restart: unless-stopped).
cat > /etc/apt/apt.conf.d/52business-agent-reboot <<'EOF'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
EOF
# Also the packages from Docker's repository: origin and suite as in its Release file. It has one
# channel for all new versions; the containers restart with the engine (docs/OPERATIONS.md).
cat > /etc/apt/apt.conf.d/52business-agent-docker <<'EOF'
Unattended-Upgrade::Allowed-Origins {
  "Docker:${distro_codename}";
};
EOF

echo "== Docker from Docker's apt repository (docs.docker.com/engine/install/ubuntu)"
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
apt-get update -q
apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

echo "== gVisor $GVISOR_RELEASE, checked with SHA-512"
arch=$(uname -m)
expected=${GVISOR_SHA512[$arch]:?no gVisor checksum for $arch}
tarball=$(mktemp)
curl -fsSL --retry 3 -o "$tarball" \
  "https://github.com/google/gvisor/releases/download/$GVISOR_RELEASE/gvisor-$arch.tar.bz2"
echo "$expected  $tarball" | sha512sum -c -
tar -xjf "$tarball" -C /usr/local/bin
rm -f "$tarball"
/usr/local/bin/runsc install
systemctl restart docker
docker info --format '{{json .Runtimes}}' | grep -q '"runsc"'

echo "== SSH only with keys"
cat > /etc/ssh/sshd_config.d/50-business-agent.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
EOF
sshd -t
systemctl reload ssh

echo "== user deploy (Docker, the application, the backup timer)"
if ! id deploy >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" deploy
fi
usermod -aG docker deploy
install -d -m 0700 -o deploy -g deploy /home/deploy/.ssh
install -m 0600 -o deploy -g deploy /root/.ssh/authorized_keys /home/deploy/.ssh/authorized_keys
install -d -o deploy -g deploy "$APP_DIR"
if [ ! -f /home/deploy/.ssh/id_ed25519 ]; then
  # Deploy key for the private repository: read-only, added in GitHub by a person.
  sudo -u deploy ssh-keygen -q -t ed25519 -N "" -C "business-agent-deploy" -f /home/deploy/.ssh/id_ed25519
fi
# GitHub's published host key (api.github.com/meta, read on 04.12.2026), not trusted on first use.
echo "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl" \
  > /home/deploy/.ssh/known_hosts
chown deploy:deploy /home/deploy/.ssh/known_hosts

echo
echo "done. Next (docs/OPERATIONS.md):"
echo "1. add this key as a read-only deploy key of the repository in GitHub:"
cat /home/deploy/.ssh/id_ed25519.pub
echo "2. as deploy: clone the repository to $APP_DIR, create .env, log in to ghcr.io"
echo "3. install the backup timer: bash $APP_DIR/ops/server/install-timer.sh (as root)"
