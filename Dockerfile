# Multi-stage Dockerfile for CallSentry API & Worker (plus standalone bundled SPA)
FROM node:20-alpine AS frontend-builder
WORKDIR /ui
COPY src/dashboard/package*.json ./
RUN npm ci --no-audit --no-fund
COPY src/dashboard/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

COPY requirements.lock ./
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.lock

COPY pyproject.toml ./
COPY src/ ./src/
COPY benchmarks/ ./benchmarks/
COPY scripts/ ./scripts/
COPY --from=frontend-builder /ui/dist ./src/dashboard/dist

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "callsentry.main:app", "--host", "0.0.0.0", "--port", "8000"]
