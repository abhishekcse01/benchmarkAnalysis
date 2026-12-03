# Laravel Rust vs Laravel PHP: a containerised benchmark analysis

A reproducible, Docker-only rerun of the official
[Laravel Rust benchmark](https://laravel.com/blog/laravel-rust-benchmark)
(2026-12-01). It also tests one lever the official post leaves out: PHP's
OPcache JIT.

- The apps are the **official benchmark apps**, cloned at a pinned commit
  inside the Docker build. This repo vendors none of their code.
- The load test is the **official k6 2.3.0 script**. The only change is an
  optional ramp duration.
- The analysis is the **official 10-second-window method**
  ([analysis/analyze.py](analysis/analyze.py)).
- Background research, how Laravel Rust works, and independent reruns are in
  [docs/RESEARCH.md](docs/RESEARCH.md). The generated tables are in
  [results/RESULTS.md](results/RESULTS.md).

## TL;DR

| On one pinned CPU core | Laravel Rust | Laravel PHP (Octane/FrankenPHP) | Laravel PHP + JIT |
|---|---:|---:|---:|
| **Peak throughput** (best 10 s window, 0 failures) | **710 RPS** | 60 RPS | 80 RPS |
| **Requests that succeeded while overloaded** (ramp to 2,000 RPS) | **99.3%** | 1.7% | 2.5% |
| Steady 50 RPS, p50 / p95 latency | **3.8 / 6.4 ms** | 34 / 764 ms | 26 / 179 ms |
| Steady 50 RPS, mean CPU | **9%** | 76% | 69% |
| Steady 50 RPS, peak RAM | **13 MiB** | 166 MiB | 140 MiB |

- **Throughput:** Laravel Rust served **11.8×** the throughput of Laravel PHP.
  That is in line with independent reruns (11–13×), not the blog's 18×. JIT
  gives PHP a real but modest **1.33×**, so Rust still leads by 8.8×.
- **Overload behaviour:** Rust degrades gracefully. When saturated it keeps
  serving about 700 RPS with rising latency. PHP **collapses**: requests queue
  behind 4 workers and nearly everything times out after 5 s.
- **Efficiency:** at a normal load of 50 RPS, Rust uses about **8× less CPU
  and 13× less memory** for the same traffic.

![Successful requests per second during the ramp](results/charts/ramp-throughput.png)

![App CPU at a steady 50 RPS](results/charts/steady-cpu.png)

## What was tested

Both apps implement the same tiny JSON API, "Chirper":
`GET /api/v1/chirps` (50 per page, with author eager-loaded) and
`GET /api/v1/chirps/{id}`. MySQL holds 200 chirps and 10 authors. The traffic
mix is 50% latest page, 20% next page, 10% previous page and 20% detail reads.

```
 k6 2.3.0 (4 cores) ──▶ Caddy edge, gzip (1 core) ──▶ app (1 pinned core, 2 GiB) ──▶ MySQL 8.4 (2 cores)
```

| | Laravel Rust | Laravel PHP |
|---|---|---|
| Framework | `laravel-rust` 0.1.0, Axum + Tokio + sqlx | Laravel 13 + Eloquent |
| Runtime | one native binary, async | Octane on FrankenPHP, PHP 8.5, 4 workers, OPcache |
| DB pool | 20 connections | one connection per worker |

The upstream settings are reproduced as-is: worker count, pool size, and the
env from the upstream README.

**Profiles:**

- **steady:** 50 RPS for 5 minutes, exactly as in the blog.
- **ramp:** 1 → 2,000 RPS. The blog uses 20 minutes. The results here use a
  **compressed 5-minute ramp** (`RAMP_DURATION=5m`) to keep the run short.
  Peak throughput is a CPU ceiling, so it is not sensitive to ramp length;
  [Rapira](https://rapira.rs/blog/laravel-rust-benchmark/) used 3-minute
  ramps. Run the full 20 minutes with `./bench.sh rust ramp`.

## Results in detail

### Ramp (1 → 2,000 RPS)

| Framework | Peak RPS | CPU ≥ 95% from | Successful / failed requests | Peak RAM |
|---|---:|---:|---:|---:|
| Laravel Rust | **710** | 1.9 min (~750 RPS offered) | 161,592 / 1,059 | 175 MiB |
| Laravel PHP | 60 | 0.1 min | 1,420 / 80,665 | 250 MiB |
| Laravel PHP + JIT | 80 | 0.2 min | 2,057 / 80,040 | 259 MiB |

- All failures were k6 timeouts (5 s). There were **zero HTTP 5xx** from any
  app.
- Laravel Rust's one dip, at about 2 minutes, is when it first saturated. A
  queue built up, a few requests timed out, and it then held a stable
  plateau.
- Laravel PHP is CPU-bound from the first seconds. With 4 workers on 1 core,
  each request waits behind the queue. Once queueing passes 5 s, almost every
  request fails, so *successful* throughput falls to near zero.

![p95 latency during the ramp](results/charts/ramp-p95-latency.png)
![CPU during the ramp](results/charts/ramp-cpu.png)

### Steady 50 RPS (whole-run latency of successful requests)

| Framework | p50 | p95 | p99 | Mean / peak CPU | Peak RAM |
|---|---:|---:|---:|---:|---:|
| Laravel Rust | 3.8 ms | 6.4 ms | 14.7 ms | 9% / 20% | 13 MiB |
| Laravel PHP | 34.2 ms | 764 ms | 1,324 ms | 76% / 101% | 166 MiB |
| Laravel PHP + JIT | 25.5 ms | 179 ms | 529 ms | 69% / 102% | 140 MiB |

On this core, 50 RPS is close to Laravel PHP's limit, so its tail latency is
already high. That matches the
[Hafiz rerun](https://dev.to/hafiz619/laravel-rust-vs-laravel-php-i-repeated-the-official-benchmark-on-hetzner-3ghe),
where Octane on a small single vCPU failed the steady test. The
upstream "busiest window" rule picks PHP's catch-up bursts, which is why
[results/RESULTS.md](results/RESULTS.md) shows a PHP p50 of 983 ms for that
window. The whole-run figures above are more representative.

### Compared with the blog

| | Blog (Laravel Cloud) | This repo (laptop, Docker) |
|---|---:|---:|
| Laravel Rust peak | 1,774 RPS | 710 RPS |
| Laravel PHP peak | 97 RPS | 60 RPS |
| **Ratio** | **18.3×** | **11.8×** |

Absolute numbers are lower because one Docker Desktop/WSL2 laptop core is
slower than a Cloud vCPU. Local latencies are lower because there is no TLS or
WAN hop. **Only the ratios carry over.** Our ratio agrees with every
independent rerun so far: 11–13×.

## Conclusions

1. **The speed-up is real, but 18× is a best case.** On equal hardware,
   expect about **10–13× more throughput** per core on read-heavy JSON
   endpoints, and roughly **8× less CPU and 13× less RAM** at the same
   traffic.
2. **Overload behaviour is the biggest benefit.** Rust keeps serving at its
   ceiling. A small Octane deployment falls over once traffic exceeds
   capacity. For spiky traffic this matters more than peak RPS.
3. **Much of the gap is the framework, not just the language.** JIT gives
   PHP only 1.33×. Independent work shows Symfony + Swoole + JIT matching
   Laravel Rust on this workload
   ([Rapira](https://rapira.rs/blog/laravel-rust-benchmark/)). Eloquent
   hydration and serialisation dominate Laravel PHP's cost.
4. **The gains shrink as the database does more work.** With 200 rows nothing
   is DB-bound. One unverified report puts Rust's lead at about 2× for
   write-heavy inserts.
5. **The costs are real too.** Cold builds take minutes instead of seconds
   (3m01s vs 27s on Cloud). The framework is a 0.x beta with six releases in
   four days and agent-written code, and it lacks the PHP ecosystem's
   packages (Nova, Filament, Cashier and so on).

## Where Laravel Rust pays off

| Use it for | Why |
|---|---|
| **Hot read APIs**: feeds, catalogues, search, public APIs | About 10× throughput per core means fewer servers |
| **Spiky or unpredictable traffic**: launches, sales, notifications | It degrades gracefully instead of collapsing |
| **Scale-to-zero and serverless**: preview envs, low-traffic microservices | Wakes in about 154 ms vs 712 ms (Laravel's figure), and RAM is 13 MiB at 50 RPS (measured here) |
| **Memory-tight hosting**: cheap VPS, edge, many small tenants | Far more apps fit per GB |
| **High-concurrency I/O**: webhooks, fan-out, long-polling, realtime | The async runtime handles thousands of in-flight requests on one core |
| **CPU-heavy workers**: queues for transforms, exports, image or data processing | Native code, no garbage-collection pauses |

**Keep PHP for** admin and CRUD back-offices, low-traffic apps, and
anything that leans on the PHP package ecosystem. Also keep it where
iteration speed matters more than server cost.

**Recommended path:** strangler pattern. Both apps can share the same MySQL.
Route one or two hot endpoints to a Laravel Rust service at the proxy and
leave everything else in PHP. Before rewriting, try the cheap levers first:
OPcache JIT (+33% here), response caching, and leaner Eloquent queries and
serialisation.

## Run it yourself

Requirements: Docker with Compose v2, at least 12 logical CPUs (or edit the
`cpuset` values in [docker-compose.yml](docker-compose.yml)) and about 6 GB of
RAM.

```bash
git clone https://github.com/abhishekcse01/benchmarkAnalysis && cd benchmarkAnalysis
docker compose --profile rust --profile php --profile tools build

./bench.sh rust steady                     # one run: <rust|php|phpjit> <steady|ramp>
RAMP_DURATION=5m ./bench.sh php ramp       # compressed ramp; the default is the blog's 20m
./bench.sh all                             # everything, then the report
./bench.sh report                          # rebuild results/RESULTS.md and the charts
```

Each run writes `results/<framework>-<profile>-<utc>/`. That directory holds
`summary.json`, `windows.csv` (10 s time series), `stats.csv` (docker stats),
`summary.txt` (k6) and `report.html` and `samples.json.gz` (raw data,
git-ignored).

## Caveats

- This is one laptop: Docker Desktop on WSL2, x86_64. The blog used arm64
  Cloud VMs. Logical cores may be hyper-thread siblings. Every plateau
  coincides with 100% app CPU, so the ceilings are app-bound. The generator
  was not sampled continuously; a spot check showed k6 at about 56% of one
  core.
- These are local results from one run per configuration, not repeated
  trials.
- The app is deliberately tiny. Real apps do more database, cache and I/O
  work, which narrows the gap.
- A finding from setting this up: in production, Laravel Rust **rejects
  requests whose `Host` header doesn't match `APP_URL`** (HTTP 400). Health
  checks behind a proxy must send the public host name.

## Credits

Benchmark apps and k6 workload:
[laravel/laravel-framework-benchmarking-2026](https://github.com/laravel/laravel-framework-benchmarking-2026)
by the Laravel team. This repo adds the containerised harness, the JIT
variant and the analysis.
