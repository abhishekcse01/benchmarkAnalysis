Laravel says its new Rust framework delivers "18× the throughput of Laravel PHP." I reran their benchmark myself, entirely in Docker. 🦀🐘

My setup:
• The official benchmark apps and the official k6 load script
• Each app pinned to 1 CPU core, MySQL 8.4, a gzip edge proxy
• Laravel Rust 0.1.0 vs Laravel 13 on Octane + FrankenPHP (PHP 8.5)
• Extra test the official post skipped: PHP with OPcache JIT turned on

What I found:

📈 Peak throughput: 710 vs 60 requests/sec, so 11.8×, not 18×. That matches other independent reruns (11–13×). Turning on JIT gave PHP +33% (80 RPS), and Rust was still 8.8× ahead.

🧯 The bigger difference is what happens under overload. When I pushed both to 2,000 req/s, Rust kept serving about 700 req/s and 99.3% of requests succeeded. PHP queued behind its 4 workers and only 1.7% succeeded.

🪶 Efficiency at a normal 50 req/s:
• Latency (p50): 3.8 ms vs 34 ms
• CPU: 9% vs 76%
• Memory: 13 MiB vs 166 MiB

⚖️ The trade-offs:
• Much of the gap comes from the framework and the ORM, not only from PHP itself. Others have shown Symfony + Swoole matching Rust on this test.
• It's a 0.x beta. Builds take minutes instead of seconds, and the PHP package ecosystem isn't there yet.
• The more work the database does, the smaller the gap.

Where I'd use it:
✅ Busy read APIs: feeds, product catalogues, search
✅ Spiky traffic: launches, sales, notification bursts
✅ Scale-to-zero services and cheap, low-memory hosting
✅ Webhooks, realtime connections and heavy queue workers

Where I'd keep PHP: admin panels, CRUD back-offices, and apps that depend on the package ecosystem.

My advice: don't rewrite the whole app. Move one hot endpoint to Rust, keep the same database, and try the cheap levers like JIT and caching first.

Everything is reproducible with one command. Repo, charts and full method:
👉 https://github.com/abhishekcse01/benchmarkAnalysis

Have you tried Laravel Rust yet? Would you move a production endpoint to it?

#Laravel #Rust #PHP #Performance #Benchmarking #BackendEngineering #Docker #WebDevelopment
