#!/usr/bin/env bash
# Sets up and starts the backend. Safe to run again: it keeps the settings it already has.
set -euo pipefail
cd "$(dirname "$0")"
umask 077 # .env holds secrets
touch .env

save() { # name, value
  local rest
  rest=$(grep -v "^$1=" .env || true)
  printf '%s\n%s=%s\n' "$rest" "$1" "$2" | sed '/^$/d' > .env.new
  mv .env.new .env
}
has() { grep -q "^$1=." .env; }
ask() { # name, question
  has "$1" && return
  local value=
  while [ -z "$value" ]; do
    read -rsp "$2 (it won't show as you paste): " value < /dev/tty
    echo
    value=${value##* } # the whole install command also works: the token is its last word
  done
  save "$1" "$value"
}

docker compose version > /dev/null
has DB_PASSWORD || save DB_PASSWORD "$(openssl rand -hex 24)"
has CLOUDFLARE_ACCOUNT_ID || { read -rp "Cloudflare account ID: " id < /dev/tty; save CLOUDFLARE_ACCOUNT_ID "$id"; }
ask CLOUDFLARE_API_TOKEN "Workers AI token"
ask TUNNEL_TOKEN "Tunnel token"

docker compose up -d --build
echo "Waiting for the website to reach this server..."
for _ in $(seq 30); do
  if curl -fsS -m 10 https://orders.joaovitor-herzog.com/api/health 2> /dev/null; then
    echo; echo "Done: https://orders.joaovitor-herzog.com"
    exit 0
  fi
  sleep 3
done
echo "It didn't answer. The last messages (no secrets in them):"
docker compose ps
docker compose logs --tail 15 tunnel api
exit 1
