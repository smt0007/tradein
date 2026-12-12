#!/usr/bin/env bash
# =============================================================================
# deploy/setup_vm.sh
# One-time setup for an Ubuntu 22.04 / 24.04 VM (Oracle Cloud Always Free).
#
# Run on the server:
#   sudo bash deploy/setup_vm.sh
# =============================================================================
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Please run with sudo: sudo bash deploy/setup_vm.sh"
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive

echo "==> Installing Docker and firewall helpers..."
apt-get update -y
apt-get install -y ca-certificates curl gnupg iptables iptables-persistent

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc

# shellcheck disable=SC1091
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list

apt-get update -y
apt-get install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin

systemctl enable docker

echo "==> Opening ports 80/443 at the OS firewall..."
# Oracle Cloud Ubuntu images ship a restrictive iptables ruleset that also
# blocks Docker's forwarded traffic. The VCN Security List is the outer
# firewall, so we allow traffic at the OS level and rely on the cloud rules.
iptables -P INPUT ACCEPT
iptables -P FORWARD ACCEPT
iptables -P OUTPUT ACCEPT
iptables -F
if command -v netfilter-persistent >/dev/null 2>&1; then
  netfilter-persistent save || true
fi

# If ufw happens to be active, allow the web ports.
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow 22/tcp  || true
  ufw allow 80/tcp  || true
  ufw allow 443/tcp || true
fi

echo "==> Restarting Docker so it re-adds its iptables rules..."
systemctl restart docker

echo
echo "============================================================"
echo " VM setup complete."
echo " Next: allow TCP 80 and 443 in your Oracle VCN Security List,"
echo " then follow deploy/README.md to upload and start the app."
echo "============================================================"
