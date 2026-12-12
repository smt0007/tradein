# syntax=docker/dockerfile:1
# =============================================================================
# PTM — single image used by both the runner and the dashboard.
# =============================================================================
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=UTC

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl tzdata \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/logs /app/database /app/state

EXPOSE 8501

# Overridden by docker-compose for the dashboard.
CMD ["python", "-m", "live.runner", "--execute"]
