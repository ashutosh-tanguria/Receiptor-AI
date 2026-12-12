FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.12-slim

COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
WORKDIR /app/apps/api
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core fonts-noto-core fonts-noto-cjk \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra tesseract-ocr-jpn tesseract-ocr-hin \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home --uid 10001 receiptor
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/.python-version ./
RUN uv sync --frozen --no-dev
COPY apps/api/receiptor ./receiptor
COPY fixtures/samples /app/fixtures/samples
USER receiptor
EXPOSE 10000
CMD ["sh", "-c", "exec /opt/venv/bin/uvicorn receiptor.main:app --host 0.0.0.0 --port \"${PORT:-10000}\" --no-access-log --workers 1 --limit-concurrency 24"]
