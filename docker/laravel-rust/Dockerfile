# syntax=docker/dockerfile:1.7
# Laravel Rust (laravel-rust 0.1.0, Axum + Tokio + sqlx) benchmark app.
# Source is the official benchmark repo, cloned at a pinned commit.
ARG UPSTREAM_REPO=https://github.com/laravel/laravel-framework-benchmarking-2026.git
ARG UPSTREAM_REF=c506879610e97635bfc5c197125fce49c95023a2

FROM alpine/git:latest AS src
ARG UPSTREAM_REPO
ARG UPSTREAM_REF
RUN git clone --filter=blob:none "$UPSTREAM_REPO" /src && git -C /src checkout "$UPSTREAM_REF"

FROM rust:1.99.1-slim-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends pkg-config libssl-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=src /src/laravel-rust/ ./
# Same build command as the Laravel Cloud build in the upstream README.
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/app/target \
    cargo build --release --locked \
    && cp target/release/chirper-laravel-rust /usr/local/bin/chirper-laravel-rust

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/bin/chirper-laravel-rust /usr/local/bin/chirper-laravel-rust
COPY docker/laravel-rust/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
WORKDIR /app
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
