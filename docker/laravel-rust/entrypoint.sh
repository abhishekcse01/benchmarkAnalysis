#!/bin/sh
set -eu
# A fresh key per container, matching the upstream README's
# printf 'base64:%s' "$(openssl rand -base64 32)" recipe.
if [ -z "${APP_KEY:-}" ]; then
  APP_KEY="base64:$(head -c 32 /dev/urandom | base64)"
  export APP_KEY
fi

# Deploy command from the upstream README (migrate + seed 10 authors / 200 chirps).
chirper-laravel-rust migrate --force

# Start command from the upstream README, bound to all interfaces for Docker.
exec chirper-laravel-rust serve --host 0.0.0.0 --port 8000
