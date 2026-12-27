#!/usr/bin/env bash
# Build and (re)start the demo on the VM from one COMMITTED revision.
# Usage: tools/vm/deploy.sh IP [COMMIT]   (SSH key: PL_VM_KEY, default ~/.ssh/id_ed25519_oracle)
# The demo's name is PL_VM_HOST; its DNS record must already point to IP. <ip>.sslip.io forwards.
set -euo pipefail
ip=${1:?usage: deploy.sh IP [COMMIT]}
host=${PL_VM_HOST:-purelane.duckdns.org}
commit=$(git rev-parse --verify "${2:-HEAD}^{commit}")
key=${PL_VM_KEY:-$HOME/.ssh/id_ed25519_oracle}
ssh_vm=(ssh -i "$key" -o IdentitiesOnly=yes "ubuntu@$ip")
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

tools/space/assemble.sh "$work/build" "$commit"
git -C "$root" archive "$commit" infra/vm | tar -x -C "$work"
printf 'PURELANE_HOST=%s\nPURELANE_OLD_HOST=%s.sslip.io\n' "$host" "${ip//./-}" > "$work/infra/vm/host.env"
"${ssh_vm[@]}" mkdir -p purelane-demo
# --delete keeps the VM's copy exact, but never touches the secrets.
rsync -a --delete --exclude secrets.env --exclude auth.env -e "ssh -i $key -o IdentitiesOnly=yes" \
  "$work/infra/vm/" "$work/build" "ubuntu@$ip:purelane-demo/"
"${ssh_vm[@]}" 'cd purelane-demo && test -f secrets.env && test -f auth.env || { echo "deploy: run set-secrets.sh first" >&2; exit 2; }
  docker compose up -d --build && docker image prune -f >/dev/null
  # Caddy mounts the Caddyfile as one file, and rsync replaces the file: a running Caddy keeps
  # the old one, so restart it when they differ.
  docker compose exec -T caddy cat /etc/caddy/Caddyfile | cmp -s - Caddyfile \
    || docker compose restart caddy'
echo "deploy: $commit on https://$host"
