#!/usr/bin/env bash
# One-time VM setup (Ubuntu 24.04, run as the default user with sudo): Docker from Ubuntu's
# own packages, and ports 80/443 opened in the host firewall (Oracle's Ubuntu images reject
# everything but SSH in iptables, on top of the cloud security list).
set -euo pipefail
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q docker.io docker-compose-v2 \
  iptables-persistent unattended-upgrades
sudo usermod -aG docker "$USER"
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 5 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
done
sudo netfilter-persistent save
echo "setup: done (log out and back in once for the docker group)"
