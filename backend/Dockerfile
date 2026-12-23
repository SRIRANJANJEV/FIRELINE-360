# FIRELINE 360 API image (optional deployment path; the native Windows/Linux paths do not need Docker).
# No secrets are baked into the image: configuration comes from the environment at run time (see deploy/docker).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system --gid 10001 fireline \
 && useradd --system --uid 10001 --gid fireline --home-dir /app --shell /usr/sbin/nologin fireline

WORKDIR /app
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

COPY app ./app
# Persistent and mounted locations. data/ is a volume (database, backups); model and competition directories are
# mounted read-only from the host (they are large, git-ignored artifacts verified by SHA-256 in the model registry).
RUN mkdir -p /app/data /app/ml_models /app/competition_outputs /app/competition_models \
 && chown -R fireline:fireline /app/data

USER fireline
EXPOSE 8000
STOPSIGNAL SIGTERM

# Readiness (not just liveness): unhealthy if the database, schema or disk check fails.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready', timeout=4).status == 200 else 1)"

# One worker: SQLite, in-process rate limiting and alert throttling assume a single process.
# --forwarded-allow-ips '*' is safe only because the API port is not published; only the nginx container can reach it.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "20"]
