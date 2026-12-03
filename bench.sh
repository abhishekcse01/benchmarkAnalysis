#!/usr/bin/env bash
# Orchestrates one benchmark run. Every step executes inside a container;
# this script only calls `docker compose`.
#
#   ./bench.sh <rust|php> <steady|ramp>
#   ./bench.sh all            # steady + ramp for both frameworks, then report
#   ./bench.sh report         # regenerate results/RESULTS.md and charts
#   RAMP_DURATION=5m ./bench.sh rust ramp   # compressed ramp (default 20m, as in the blog)
set -euo pipefail
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1   # Git Bash on Windows: don't rewrite /results paths

run() {
  local fw=$1 profile=$2
  local stamp; stamp=$(date -u +%Y%m%dT%H%M%SZ)
  local name="$fw-$profile-$stamp"
  local dir="/results/$name"
  mkdir -p "results/$name"

  # Guard: only one app may hold the pinned app core at a time.
  docker compose --profile rust --profile php --profile phpjit rm -sf app-rust app-php app-phpjit proxy-rust proxy-php proxy-phpjit >/dev/null 2>&1 || true
  echo "$(date +%H:%M:%S) ==> [$name] starting MySQL + app-$fw + proxy-$fw"
  docker compose --profile "$fw" up -d --wait mysql "app-$fw" "proxy-$fw"
  # Fresh warm-up: a handful of requests so lazy init / OPcache are hot, as on Cloud.
  docker compose --profile tools run --rm --entrypoint sh k6 -c \
    "for i in \$(seq 1 50); do wget -q -O /dev/null --header 'Accept: application/json' http://proxy-$fw:8080/api/v1/chirps; done"

  echo "$(date +%H:%M:%S) ==> [$name] resource sampler"
  docker compose --profile tools run -d --name "bench-sampler-$fw" sampler \
    "$dir/stats.csv" "bench-app-$fw" "bench-mysql" "bench-proxy-$fw" >/dev/null

  echo "$(date +%H:%M:%S) ==> [$name] k6 $profile"
  local status=0
  docker compose --profile tools run --rm -e RAMP_DURATION="${RAMP_DURATION:-20m}" k6 "http://proxy-$fw:8080" "$profile" "$dir" || status=$?
  docker rm -f "bench-sampler-$fw" >/dev/null
  docker compose logs --no-color "app-$fw" > "results/$name/app.log" 2>&1 || true

  echo "$(date +%H:%M:%S) ==> [$name] analyse"
  docker compose --profile tools run --rm analyze run "$dir" > "results/$name/analyze.out" || status=$?
  tail -n 40 "results/$name/analyze.out"

  echo "$(date +%H:%M:%S) ==> [$name] stopping app-$fw"
  docker compose --profile "$fw" stop "app-$fw" "proxy-$fw"
  docker compose --profile "$fw" rm -f "app-$fw" "proxy-$fw" >/dev/null
  return "$status"
}

report() { docker compose --profile tools run --rm analyze report; }

case "${1:-}" in
  rust|php|phpjit) run "$1" "${2:?profile: steady|ramp}" ;;
  report)   report ;;
  all)
    for profile in steady ramp; do
      for fw in rust php phpjit; do run "$fw" "$profile" || echo "run $fw/$profile exited non-zero"; done
    done
    report ;;
  *) sed -n '2,8p' "$0"; exit 2 ;;
esac
