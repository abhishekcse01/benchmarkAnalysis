# Research notes: Laravel Rust and the official benchmark

Compiled 2026-12-03, two days after the announcement. Laravel Rust is a
0.x beta, so everything here can change quickly.

## 1. What Laravel Rust is

- **A new framework, not a PHP accelerator.** Laravel Rust is a full-stack web
  framework written from scratch in Rust. It follows Laravel's conventions:
  routing, models, migrations, queues, Inertia and the `laravel` CLI. It does
  **not** run PHP code, and there is no FFI, PHP extension or Octane bridge.
  An existing Laravel PHP app cannot be "switched on" to Rust. You rewrite the
  endpoints you move.
- **Stack.** It is built on [Axum](https://docs.rs/axum) for HTTP and
  [Tokio](https://tokio.rs) for async I/O. The database layer uses `sqlx`,
  which supports MySQL, PostgreSQL and SQLite as Cargo features
  (`database-mysql`, …). The crate is
  [`laravel-rust`](https://crates.io/crates/laravel-rust), MIT-licensed. The
  benchmark used 0.1.0. 0.1.5 was out by 2026-12-03, and six releases in four
  days shows how fast it is moving.
- **Requirements.** Rust ≥ 1.99. Install with
  `curl -fsSL https://laravel.com/install.sh | sh`, then
  `laravel new app --rust`.
- **Programming model.** Handlers are `async fn`s. Models are `#[model]`
  structs with typed columns (`Chirp::id.desc()`), so a type mismatch in a
  query fails at compile time. Route-model binding and eager loading look like
  Eloquent: `Chirp::query().with(Chirp::author).paginate(50)`. Validation,
  policies, queues (database/Redis/SQS), durable `#[workflow]`s, Jinja views
  and Inertia (React/Vue/Svelte) are built in.
- **AI-first positioning.** New apps ship with `AGENTS.md`, `CLAUDE.md` and
  agent skills. The FAQ says it is "built for a future where coding agents
  write most of the code and the compiler verifies it". Independent commentary
  notes that most of its commits were authored by a coding agent and the
  framework was built in about two months. Treat that as a maturity risk.

### How a request flows (benchmark app)

```
k6 ──HTTP──▶ edge (gzip) ──▶ Tokio/Axum (1 process, async, N tasks)
                                │  route → handler (async fn)
                                │  #[model] query builder → sqlx pool (20 conns)
                                ▼
                             MySQL 8.4
```

Laravel PHP on Octane/FrankenPHP keeps the framework booted in memory.
FrankenPHP is a Go server that embeds PHP. However, each worker is still a PHP
thread that handles **one request at a time**. With 4 workers on 1 vCPU, at
most 4 requests are in flight, and each spends most of its CPU in the
interpreter and in Eloquent hydration and serialisation. Laravel Rust
multiplexes hundreds of in-flight requests over one OS thread pool and runs
native code with no garbage collector.

## 2. The official benchmark (laravel.com/blog/laravel-rust-benchmark, 2026-12-01)

- **Workload:** a tiny "Chirper" JSON API, `GET /api/v1/chirps` (50 per page,
  with author eager-loaded) and `GET /api/v1/chirps/{id}`. The mix is 50%
  latest page, 20% next page, 10% previous page and 20% detail. MySQL holds
  200 chirps and 10 authors.
- **Profiles:** a k6 2.3.0 ramping-arrival-rate test from 1 to 2,000 RPS over
  20 minutes, plus a steady 50 RPS for 5 minutes. Requests time out after 5 s.
- **Infrastructure:** Laravel Cloud, 1 vCPU / 4 GiB per app, its own MySQL
  8.4 Pro 4 GiB, and a separate 2 vCPU k6 generator.
- **Headline (best 10 s window with zero failures):**

| Framework | RPS | p50 | p99 | RAM |
|---|---:|---:|---:|---:|
| Laravel Rust | 1,774 | 65 ms | 137 ms | 179 M |
| Rocket (Rust) | 1,623 | 110 ms | 213 ms | 146 M |
| Beego (Go) | 1,596 | 275 ms | 940 ms | 159 M |
| Rails | 253 | 121 ms | 283 ms | 252 M |
| Django | 183 | 689 ms | 987 ms | 147 M |
| Laravel PHP | 97 | 1,995 ms | 2,707 ms | 481 M |

- **Steady 50 RPS:** every framework copes. Peak CPU is 4.2% for Laravel Rust
  and 52.4% for Laravel PHP. Peak RAM is 16 MB versus 134 MB.
- **Costs the vendor reports:** cold Cloud builds take a median of 3m01s for
  Rust versus 27s for PHP. Wake from scale-to-zero takes 154 ms for Rust
  versus 712 ms for PHP, which favours Rust.

## 3. Independent reruns (as of 2026-12-03)

| Source | Setup | Rust vs Laravel PHP | Notable finding |
|---|---|---|---|
| [Hafiz, dev.to](https://dev.to/hafiz619/laravel-rust-vs-laravel-php-i-repeated-the-official-benchmark-on-hetzner-3ghe) | Hetzner, app pinned to 1 dedicated vCPU, k6 2.3.0 | 1,991 (hit the cap) vs 166.9 for Octane and 92.5 for FPM, **≥ 11.9×** | On a €7 VPS: 1,012 vs 90 RPS (11.2×). Octane performed better than on Cloud. |
| [Rapira](https://rapira.rs/blog/laravel-rust-benchmark/) | Ryzen 9950X3D, `--cpus=1`, 3-min ramps | ~1,944 (cap) vs ~190 | **Symfony + Swoole + JIT reached 3,430 RPS, above Laravel Rust's 2,638 at a 5k cap.** The cost is the Laravel/Eloquent layer, not PHP itself. |
| [Khalid ElGazzar](https://dev.to/khalidelgazzar/laravel-rust-what-the-benchmark-and-the-github-numbers-say-i29) | commentary | n/a | Code provenance: most commits were agent-authored. Advice: try one busy endpoint first. |

Reported elsewhere, unverified: Rust's lead shrinks to about 1.9× on a
write-heavy POST/insert test, where the database dominates.

## 4. This repo's method and how it differs from the blog

| Aspect | Blog (Laravel Cloud) | This repo (Docker, one host) |
|---|---|---|
| App budget | 1 vCPU / 4 GiB | `cpus: 1`, pinned to one core, 2 GiB |
| MySQL | dedicated 4 GiB cluster, network hop | MySQL 8.4 container on its own 2 cores, bridge network |
| Edge | Cloudflare/Cloud edge, TLS, gzip | Caddy reverse proxy with gzip, own core, plain HTTP |
| Load | k6 2.3.0 on a separate 2 vCPU VM | the same k6 2.3.0 and **unmodified** `benchmark.js`, on 4 pinned cores |
| CPU/RAM | Cloud Resources chart | `docker stats`, about 1 sample/s, peak and mean |
| Analysis | upstream README window method | same method, in `analysis/analyze.py` |
| Extra | n/a | **Laravel PHP + OPcache tracing JIT** variant |

Consequences:

- **Absolute latencies are much lower here** because there is no WAN, TLS or
  edge hop. Compare frameworks with each other, not with the blog's
  milliseconds.
- **Hyper-threading:** the pinned app core may share a physical core with
  another container. This affects both frameworks the same way.
- **One host:** if the generator gets close to its own CPU limit at the top of
  the ramp, the result is capped by the host, not by the app. Check generator
  CPU and dropped iterations before quoting peaks.
