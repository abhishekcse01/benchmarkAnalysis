# syntax=docker/dockerfile:1.7
# k6 v2.3.0 (the version used in the blog) + the official, unmodified benchmark.js.
ARG UPSTREAM_REPO=https://github.com/laravel/laravel-framework-benchmarking-2026.git
ARG UPSTREAM_REF=c506879610e97635bfc5c197125fce49c95023a2

FROM alpine/git:latest AS src
ARG UPSTREAM_REPO
ARG UPSTREAM_REF
RUN git clone --filter=blob:none "$UPSTREAM_REPO" /src && git -C /src checkout "$UPSTREAM_REF"

FROM grafana/k6:2.3.0
USER root
COPY --from=src /src/k6/benchmark.js /bench/benchmark.js
# Only change to the official script: the ramp duration can be shortened with
# RAMP_DURATION (default stays the blog's 20m). Fails the build if the line moved.
RUN sed -i "s/ramp: { startRps: 1, endRps: 2000, duration: '20m' }/ramp: { startRps: 1, endRps: 2000, duration: __ENV.RAMP_DURATION || '20m' }/" /bench/benchmark.js \
    && grep -q "__ENV.RAMP_DURATION" /bench/benchmark.js
COPY scripts/run-k6.sh /bench/run-k6.sh
ENTRYPOINT ["/bin/sh", "/bench/run-k6.sh"]
