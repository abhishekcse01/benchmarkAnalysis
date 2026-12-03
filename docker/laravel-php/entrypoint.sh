#!/bin/sh
set -eu
if [ -z "${APP_KEY:-}" ]; then
  APP_KEY="base64:$(head -c 32 /dev/urandom | base64)"
  export APP_KEY
fi

# Optional experiment (not in the official benchmark): OPcache tracing JIT.
if [ "${PHP_JIT:-off}" = "on" ]; then
  printf 'opcache.jit=tracing\nopcache.jit_buffer_size=64M\n' > "$PHP_INI_DIR/conf.d/zz-jit.ini"
fi
php -r 'echo "JIT: ", (opcache_get_status(false)["jit"]["enabled"] ?? false) ? "on" : "off", PHP_EOL;' || true

# Build-time caches from the upstream Cloud build command.
php artisan config:cache
php artisan route:cache

# Deploy command from the upstream README (migrate + seed).
php artisan migrate --force

# Laravel Cloud's "Use Octane as runtime" starts Octane on FrankenPHP;
# OCTANE_WORKERS=4 is the upstream's best-tested value for 1 vCPU.
exec php artisan octane:start --server=frankenphp --host=0.0.0.0 --port=8000 \
  --workers="${OCTANE_WORKERS:-4}"
