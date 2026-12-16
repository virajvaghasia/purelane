#!/usr/bin/env bash
# Write secrets.env and auth.env on the VM. Run it yourself over `ssh -t`: it asks for the Hugging Face
# read token and the demo password without echoing them, so neither passes through anyone
# else's terminal. The password is stored only as a bcrypt hash.
set -euo pipefail
cd "$(dirname "$0")"
read -rp "demo user name: " user
read -rsp "Hugging Face read token: " token; echo
read -rsp "demo password: " pw; echo
caddy_image=$(sed -n 's/^ *image: \(caddy@sha256:[0-9a-f]*\)$/\1/p' compose.yaml)
hash=$(printf '%s\n%s\n' "$pw" "$pw" | docker run --rm -i "$caddy_image" caddy hash-password)
umask 077
# Single quotes: Compose reads them literally (a bcrypt hash is full of '$').
printf "HF_TOKEN='%s'\n" "$token" > secrets.env
printf "DEMO_USER='%s'\nDEMO_HASH='%s'\n" "$user" "$hash" > auth.env
echo "set-secrets: wrote secrets.env and auth.env in $(pwd)"
