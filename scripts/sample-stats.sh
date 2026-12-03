#!/bin/sh
# Runs inside the docker:cli sampler container. Appends one CSV row per
# container per sample: epoch,name,cpu%,mem_usage. cpu% is relative to one
# core, so 100% == the app's whole 1-vCPU budget (like Cloud's Resources chart).
# Usage: sample-stats.sh <out.csv> <container>...
set -eu
out=$1
shift
echo "epoch,name,cpu_pct,mem" > "$out"
while :; do
  ts=$(date +%s)
  docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' "$@" \
    | sed "s/^/$ts,/" >> "$out"
done
