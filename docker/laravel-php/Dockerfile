# syntax=docker/dockerfile:1.7
# Laravel PHP (Laravel 13 + Eloquent) served by Octane on FrankenPHP, PHP 8.5.
# Source is the official benchmark repo, cloned at a pinned commit.
ARG UPSTREAM_REPO=https://github.com/laravel/laravel-framework-benchmarking-2026.git
ARG UPSTREAM_REF=c506879610e97635bfc5c197125fce49c95023a2

FROM alpine/git:latest AS src
ARG UPSTREAM_REPO
ARG UPSTREAM_REF
RUN git clone --filter=blob:none "$UPSTREAM_REPO" /src && git -C /src checkout "$UPSTREAM_REF"

FROM dunglas/frankenphp:php8.5-bookworm
RUN install-php-extensions pdo_mysql pcntl intl zip \
    && cp "$PHP_INI_DIR/php.ini-production" "$PHP_INI_DIR/php.ini"
COPY docker/laravel-php/opcache.ini $PHP_INI_DIR/conf.d/zz-opcache.ini
COPY --from=composer:2 /usr/bin/composer /usr/bin/composer
WORKDIR /app
COPY --from=src /src/laravel-php/ ./
# Same composer step as the Laravel Cloud build in the upstream README.
# config:cache / route:cache run in the entrypoint so they see runtime env.
RUN composer install --no-dev --prefer-dist --optimize-autoloader --no-interaction
COPY docker/laravel-php/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
