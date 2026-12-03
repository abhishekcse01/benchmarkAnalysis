"""Benchmark analysis, run inside the `analyze` container.

  python analyze.py run <results/run-dir>   -> summary.json + windows.csv for one run
  python analyze.py report                  -> results/RESULTS.md + charts from all runs

Window maths follows the upstream README ("5. Read the results"):
  * points are bucketed into non-overlapping 10 s windows from the k6 start time;
  * ramp: among full windows with zero HTTP failures, take the one with the most
    successful requests; RPS = successes / 10; percentiles from that window;
  * steady: the full window with the most successes (earliest on ties);
    percentiles from that window's http_req_duration points, failures included;
  * percentiles interpolate at zero-based position (n - 1) * p / 100.
CPU/RAM come from `docker stats` samples taken during the run (peak values),
the local equivalent of Laravel Cloud's Resources chart.
"""
from __future__ import annotations

import calendar
import csv
import glob
import gzip
import json
import math
import os
import sys
import time
from collections import defaultdict

WINDOW = 10
RESULTS = "/results"
LABEL = {"rust": "Laravel Rust", "php": "Laravel PHP", "phpjit": "Laravel PHP + JIT"}
COLOR = {"php": "#257de0", "rust": "#f47230", "phpjit": "#00b894"}  # reference palette slots 1-3 (fixed order), validated; aqua is direct-labelled
TEXT, TEXT2, GRID = "#191919", "#666666", "#e7e7e7"
RAMP = dict(start=1, end=2000, seconds=1200)

_sec_cache: dict[str, int] = {}


def ts(value: str) -> float:
    """'2026-11-18T15:22:03.620287232Z' -> epoch seconds (float)."""
    base = value[:19]
    sec = _sec_cache.get(base)
    if sec is None:
        sec = calendar.timegm(time.strptime(base, "%Y-%m-%dT%H:%M:%S"))
        _sec_cache[base] = sec
    frac = value[20:].rstrip("Z")
    # tolerate a timezone offset instead of Z
    for sep in "+-":
        if sep in frac:
            frac = frac.split(sep)[0]
    return sec + (float("0." + frac) if frac else 0.0)


def pct(sorted_vals: list[float], p: float) -> float | None:
    if not sorted_vals:
        return None
    pos = (len(sorted_vals) - 1) * p / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def read_int(path: str) -> int | None:
    try:
        with open(path) as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def mib(text: str) -> float:
    text = text.strip()
    units = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "kB": 1 / 1024 / 1.024,
             "MB": 1 / 1.048576, "GB": 1000 / 1.048576, "B": 1 / 1024 / 1024}
    for unit in sorted(units, key=len, reverse=True):
        if text.endswith(unit):
            return float(text[: -len(unit)]) * units[unit]
    return float(text)


def load_stats(path: str, container: str):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path) as fh:
        for row in csv.DictReader(fh):
            if row["name"] != container:
                continue
            try:
                cpu = float(row["cpu_pct"].rstrip("%"))
                mem = mib(row["mem"].split("/")[0])
            except (ValueError, KeyError):
                continue
            rows.append((int(row["epoch"]), cpu, mem))
    return rows


def analyze_run(run_dir: str) -> dict:
    meta = os.path.basename(run_dir.rstrip("/")).split("-")
    framework, profile = meta[0], meta[1]
    start = read_int(os.path.join(run_dir, "start-epoch.txt"))
    end = read_int(os.path.join(run_dir, "end-epoch.txt"))

    ok = defaultdict(int)          # window -> successful requests
    fail = defaultdict(int)        # window -> failed requests
    durs = defaultdict(list)       # window -> all load durations (incl failures)
    okdurs = defaultdict(list)     # window -> durations with expected_response=true
    dropped_w = defaultdict(float)
    by_name_tail: dict[str, list[tuple[float, float]]] = defaultdict(list)
    all_ok: list[float] = []
    totals = dict(ok=0, failed=0, timeouts=0, http5xx=0, dropped=0.0,
                  checks_failed=0, checks_total=0)
    first_load = None

    with gzip.open(os.path.join(run_dir, "samples.json.gz"), "rt") as fh:
        for line in fh:
            if '"Point"' not in line:
                continue
            if not ('"http_req_duration"' in line or '"http_req_failed"' in line
                    or '"dropped_iterations"' in line or '"checks"' in line):
                continue
            rec = json.loads(line)
            metric = rec["metric"]
            data = rec["data"]
            tags = data.get("tags") or {}
            t = ts(data["time"])
            w = int((t - start) // WINDOW) if start else 0

            if metric == "dropped_iterations":   # README: sum all, no phase filter
                totals["dropped"] += data["value"]
                dropped_w[w] += data["value"]
                continue
            if tags.get("phase") != "load":
                continue
            if first_load is None or t < first_load:
                first_load = t
            if metric == "http_req_failed":
                if data["value"] == 0:
                    ok[w] += 1
                    totals["ok"] += 1
                else:
                    fail[w] += 1
                    totals["failed"] += 1
                    if tags.get("error_code") == "1050":
                        totals["timeouts"] += 1
                    elif str(tags.get("status", "")).startswith("5"):
                        totals["http5xx"] += 1
            elif metric == "http_req_duration":
                v = data["value"]
                durs[w].append(v)
                if tags.get("expected_response") == "true":
                    okdurs[w].append(v)
                    all_ok.append(v)
                    by_name_tail[tags.get("name", "?")].append((t, v))
            elif metric == "checks":
                totals["checks_total"] += 1
                if data["value"] == 0:
                    totals["checks_failed"] += 1

    if start is None:
        start = int(first_load or 0)
    if end is None:
        end = int(max(max(ok, default=0), max(fail, default=0)) * WINDOW + start + WINDOW)
    n_full = int((end - start) // WINDOW)
    windows = range(0, n_full)

    def pick(require_zero_failures: bool):
        best = None
        for w in windows:
            if require_zero_failures and fail.get(w, 0):
                continue
            if ok.get(w, 0) == 0:
                continue
            if best is None or ok[w] > ok[best]:
                best = w
        return best

    best = pick(require_zero_failures=(profile == "ramp"))
    sel = sorted(durs.get(best, [])) if best is not None else []
    headline = {
        "window_index": best,
        "window_start_s": None if best is None else best * WINDOW,
        "rps": None if best is None else ok[best] / WINDOW,
        "failures_in_window": None if best is None else fail.get(best, 0),
        "dropped_in_window": None if best is None else dropped_w.get(best, 0),
        "p50_ms": pct(sel, 50), "p95_ms": pct(sel, 95), "p99_ms": pct(sel, 99),
    }

    # Resource samples from docker stats, restricted to [start, end] as the README asks.
    container = f"bench-app-{framework}"
    stats = [s for s in load_stats(os.path.join(run_dir, "stats.csv"), container)
             if start <= s[0] <= end]
    peak_cpu = max((s[1] for s in stats), default=None)
    peak_mem = max((s[2] for s in stats), default=None)
    mean_cpu = (sum(s[1] for s in stats) / len(stats)) if stats else None
    load_t0 = first_load or start
    cpu95 = next((max(0.0, s[0] - load_t0) for s in stats if s[1] >= 95), None)

    # Final-minute medians per endpoint (successful requests), as quoted in the blog.
    last_t = max((t for vals in by_name_tail.values() for t, _ in vals), default=0)
    final_minute = {}
    for name, vals in by_name_tail.items():
        tail = sorted(v for t, v in vals if t >= last_t - 60)
        if tail:
            final_minute[name] = pct(tail, 50)

    all_ok.sort()
    ramp_seconds = RAMP["seconds"]
    try:
        with open(os.path.join(run_dir, "ramp-duration.txt")) as fh:
            d = fh.read().strip()
        ramp_seconds = int(d[:-1]) * (60 if d.endswith("m") else 1)
    except (OSError, ValueError):
        pass
    summary = {
        "ramp_seconds": ramp_seconds,
        "framework": framework, "label": LABEL.get(framework, framework),
        "profile": profile, "run_dir": os.path.basename(run_dir.rstrip("/")),
        "start_epoch": start, "end_epoch": end, "load_start_epoch": load_t0,
        "headline": headline,
        "totals": totals,
        "whole_run_success_latency_ms": {
            "p50": pct(all_ok, 50), "p95": pct(all_ok, 95), "p99": pct(all_ok, 99)},
        "resources": {"peak_cpu_pct": peak_cpu, "mean_cpu_pct": mean_cpu, "peak_mem_mib": peak_mem,
                      "first_cpu_ge_95_s": cpu95, "samples": len(stats)},
        "final_minute_median_ms": final_minute,
    }
    with open(os.path.join(run_dir, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=2)

    # Per-window time series for charts.
    cpu_by_w = defaultdict(list)
    mem_by_w = defaultdict(list)
    for epoch, cpu, mem in stats:
        cpu_by_w[int((epoch - start) // WINDOW)].append(cpu)
        mem_by_w[int((epoch - start) // WINDOW)].append(mem)
    with open(os.path.join(run_dir, "windows.csv"), "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["t_s", "ok_rps", "fail_rps", "dropped", "p50_ok_ms", "p95_ok_ms",
                     "p99_ok_ms", "cpu_pct", "mem_mib"])
        for w in windows:
            s = sorted(okdurs.get(w, []))
            cpu = cpu_by_w.get(w)
            mem = mem_by_w.get(w)
            wr.writerow([w * WINDOW, ok.get(w, 0) / WINDOW, fail.get(w, 0) / WINDOW,
                         dropped_w.get(w, 0), pct(s, 50), pct(s, 95), pct(s, 99),
                         max(cpu) if cpu else None, max(mem) if mem else None])
    print(json.dumps(summary, indent=2))
    return summary


# ---------------------------------------------------------------- report

def latest_runs() -> dict[tuple[str, str], str]:
    found = {}
    for d in sorted(glob.glob(os.path.join(RESULTS, "*-*-*"))):
        if not os.path.exists(os.path.join(d, "summary.json")):
            continue
        fw, prof = os.path.basename(d).split("-")[:2]
        found[(fw, prof)] = d       # sorted by timestamp suffix -> last wins
    return found


def read_windows(run_dir: str):
    with open(os.path.join(run_dir, "windows.csv")) as fh:
        rows = list(csv.DictReader(fh))
    f = lambda v: float(v) if v not in ("", "None", None) else None
    return [{k: f(v) for k, v in r.items()} for r in rows]


def style_axes(ax, title, ylabel):
    ax.set_title(title, loc="left", color=TEXT, fontsize=12, pad=12)
    ax.set_ylabel(ylabel, color=TEXT2)
    ax.set_xlabel("minutes into run", color=TEXT2)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT2)


def line_chart(series, key, title, ylabel, path, offered=False, log=False, ymax=None, ramp_seconds=1200):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
    fig.patch.set_facecolor("white")
    if offered:
        mins = ramp_seconds / 60
        xs = [mins * i / 40 for i in range(0, 41)]
        ys = [RAMP["start"] + (RAMP["end"] - RAMP["start"]) * min(x * 60, ramp_seconds) / ramp_seconds for x in xs]
        ax.plot(xs, ys, color=TEXT2, linewidth=1.2, linestyle=(0, (4, 3)), label="Offered load")
        ax.annotate("offered load", (xs[-8], ys[-8]), color=TEXT2, fontsize=9,
                    xytext=(-60, 6), textcoords="offset points")
    ends = []
    for fw, rows in series:
        pts = [(r["t_s"] / 60, r[key]) for r in rows if r[key] is not None]
        if not pts:
            continue
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color=COLOR[fw], linewidth=2, label=LABEL[fw])
        ends.append((ys[-1], xs[-1], fw))
    if log:
        ax.set_yscale("log")
    if ymax:
        ax.set_ylim(0, ymax)
    else:
        ax.set_ylim(bottom=0 if not log else None)
    # Direct end labels, nudged apart (in display space) so they never collide.
    fig.canvas.draw()
    placed = []
    for y, x, fw in sorted(ends):
        _, py = ax.transData.transform((x, y))
        for prev in placed:
            if py - prev < 22:
                py = prev + 22
        placed.append(py)
        _, ly = ax.transData.inverted().transform((0, py))
        dx = (ax.get_xlim()[1] - ax.get_xlim()[0]) * 0.012
        ax.text(x + dx, ly, LABEL[fw], color=TEXT, fontsize=9, va="center", ha="left", clip_on=False)
    style_axes(ax, title, ylabel)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.02, 1, 0.1),
              ncol=4, labelcolor=TEXT, fontsize=9, borderaxespad=0)
    ax.set_title(title, loc="left", color=TEXT, fontsize=12, pad=30)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def fmt(v, digits=0, suffix=""):
    if v is None:
        return "n/a"
    return f"{v:,.{digits}f}{suffix}"


def report():
    runs = latest_runs()
    summaries = {k: json.load(open(os.path.join(d, "summary.json"))) for k, d in runs.items()}
    charts = os.path.join(RESULTS, "charts")
    os.makedirs(charts, exist_ok=True)
    out = ["# Results (generated by `analysis/analyze.py report`)", ""]

    for profile in ("ramp", "steady"):
        rows = [(fw, summaries[(fw, profile)]) for fw in ("rust", "php", "phpjit") if (fw, profile) in summaries]
        if not rows:
            continue
        rs = rows[0][1].get("ramp_seconds", 1200) if rows else 1200
        title = (f"Ramp 1 → 2,000 RPS over {rs // 60} min (best 10 s window with zero failed requests)"
                 if profile == "ramp" else "Steady 50 RPS for 5 min (busiest 10 s window)")
        out += [f"## {title}", "",
                "| Framework | RPS | p50 ms | p95 ms | p99 ms | Peak CPU (1 vCPU = 100%) | Mean CPU | Peak RAM | Window start | First CPU ≥95% | Failed req (run) | Timeouts | Dropped arrivals |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for fw, s in rows:
            h, r, t = s["headline"], s["resources"], s["totals"]
            ws = h["window_start_s"]
            out.append(
                f"| {s['label']} | {fmt(h['rps'], 1)} | {fmt(h['p50_ms'])} | {fmt(h['p95_ms'])} | {fmt(h['p99_ms'])} "
                f"| {fmt(r['peak_cpu_pct'], 1, '%')} | {fmt(r.get('mean_cpu_pct'), 1, '%')} | {fmt(r['peak_mem_mib'], 0, ' MiB')} "
                f"| {'n/a' if ws is None else f'{ws // 60}m{ws % 60:02d}s'} "
                f"| {'never' if r['first_cpu_ge_95_s'] is None else fmt(r['first_cpu_ge_95_s'] / 60, 1, ' min')} "
                f"| {t['failed']:,} | {t['timeouts']:,} | {fmt(t['dropped'])} |")
        byfw = {fw: s for fw, s in rows}
        rps = {fw: s["headline"]["rps"] for fw, s in rows if s["headline"]["rps"]}
        if profile == "ramp" and "rust" in rps and "php" in rps:
            out += ["", f"**Throughput ratio, Rust / PHP: {rps['rust'] / rps['php']:.1f}×**"]
            if "phpjit" in rps:
                out += ["", f"**JIT effect on Laravel PHP: {rps['phpjit'] / rps['php']:.2f}×. "
                            f"Rust / PHP+JIT: {rps['rust'] / rps['phpjit']:.1f}×**"]
        out += ["", "Whole-run latency of successful requests (all windows, not just the selected one):", "",
                "| Framework | p50 ms | p95 ms | p99 ms | Successful | Failed |", "|---|---:|---:|---:|---:|---:|"]
        for fw, s in rows:
            w, t = s["whole_run_success_latency_ms"], s["totals"]
            out.append(f"| {s['label']} | {fmt(w['p50'], 1)} | {fmt(w['p95'], 1)} | {fmt(w['p99'], 1)} "
                       f"| {t['ok']:,} | {t['failed']:,} |")
        out.append("")
        if profile == "ramp":
            fm = [(s["label"], s["final_minute_median_ms"]) for _, s in rows]
            out += ["Final-minute median latency of successful requests, per endpoint:", ""]
            for label, d in fm:
                parts = ", ".join(f"`{k}` {fmt(v)} ms" for k, v in sorted(d.items()))
                out.append(f"- {label}: {parts}")
            out.append("")

        series = [(fw, read_windows(runs[(fw, profile)])) for fw, _ in rows]
        if profile == "ramp":
            line_chart(series, "ok_rps", "Successful requests per second during the ramp",
                       "successful req/s (10 s windows)", os.path.join(charts, "ramp-throughput.png"), offered=True, ramp_seconds=rs)
            line_chart(series, "p95_ok_ms", "p95 latency of successful requests during the ramp (log scale)",
                       "p95 latency, ms", os.path.join(charts, "ramp-p95-latency.png"), log=True)
            line_chart(series, "cpu_pct", "App CPU during the ramp (1 vCPU = 100%)",
                       "CPU %", os.path.join(charts, "ramp-cpu.png"), ymax=110)
            out += ["![throughput](charts/ramp-throughput.png)", "",
                    "![p95](charts/ramp-p95-latency.png)", "", "![cpu](charts/ramp-cpu.png)", ""]
        else:
            line_chart(series, "cpu_pct", "App CPU at a steady 50 RPS (1 vCPU = 100%)",
                       "CPU %", os.path.join(charts, "steady-cpu.png"), ymax=110)
            out += ["![steady cpu](charts/steady-cpu.png)", ""]

    with open(os.path.join(RESULTS, "RESULTS.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "run":
        analyze_run(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "report":
        report()
    else:
        print(__doc__)
        sys.exit(2)
