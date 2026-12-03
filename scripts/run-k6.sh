#!/bin/sh
# Runs inside the k6 container. Mirrors upstream k6/run.sh, minus the
# HTTPS-only check (the local edge proxy speaks plain HTTP).
# Usage: run-k6.sh <origin> <ramp|steady> <results-dir>
set -eu
base_url=$1
profile=$2
out=$3

case "$profile" in ramp|steady) ;; *) echo "Unknown profile: $profile" >&2; exit 2 ;; esac
mkdir -p "$out"
ulimit -n 65536 2>/dev/null || echo "Could not raise open-file limit; using $(ulimit -n)" >&2

cp /bench/benchmark.js "$out/benchmark.js"
printf '{}\n' > "$out/k6-config.json"
k6 version > "$out/k6-version.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$out/start-utc.txt"
date -u +%s > "$out/start-epoch.txt"
printf '%s\n' "${RAMP_DURATION:-20m}" > "$out/ramp-duration.txt"

status=0
K6_WEB_DASHBOARD=true K6_WEB_DASHBOARD_PORT=-1 K6_WEB_DASHBOARD_PERIOD=1s \
K6_WEB_DASHBOARD_EXPORT="$out/report.html" \
  k6 run --config "$out/k6-config.json" --include-system-env-vars=false \
  --quiet --no-color --log-output none --summary-mode full \
  --summary-trend-stats 'avg,min,med,max,p(50),p(90),p(95),p(99),p(99.9)' \
  --out "json=$out/samples.json.gz" \
  --env "BASE_URL=$base_url" --env "PROFILE=$profile" \
  ${RAMP_DURATION:+--env "RAMP_DURATION=$RAMP_DURATION"} \
  /bench/benchmark.js > "$out/summary.txt" || status=$?

date -u +%Y-%m-%dT%H:%M:%SZ > "$out/end-utc.txt"
date -u +%s > "$out/end-epoch.txt"
echo "Results: $out (k6 exit $status)"
exit "$status"
