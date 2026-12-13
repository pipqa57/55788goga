# syntax=docker/dockerfile:1.7
# ---------------------------------------------------------------------------
#  Avito iPhone monitor bot — production image
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=UTC \
    LANG=C.UTF-8

# curl_cffi ставит собственную сборку libcurl в wheel — системный libcurl4 НЕ нужен
# (он может конфликтовать). Оставляем только то, что действительно требуется:
# libxml2/libxslt для lxml и ca-certificates для TLS.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libxml2 \
        libxslt1.1 \
        ca-certificates \
        tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --upgrade pip \
    && pip install -r requirements.txt

COPY app ./app
COPY .env.example ./.env.example

RUN mkdir -p /app/data /app/logs \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin botuser \
    && chown -R botuser:botuser /app

USER botuser

HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD python -c "import os,sys; sys.exit(0 if os.path.isdir('/app/data') else 1)"

STOPSIGNAL SIGTERM

CMD ["python", "-m", "app.main"]
