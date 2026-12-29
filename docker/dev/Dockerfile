FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --upgrade pip && \
    pip install -r requirements.txt

COPY . .

RUN useradd -m -u 1000 appuser && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8000
#
#CMD ["gunicorn", "app.main:app", \
#     "-k", "uvicorn.workers.UvicornWorker", \
#     "--workers", "1", \
#     "--bind", "0.0.0.0:8000", \
#     "--timeout", "120", \
#     "--graceful-timeout", "30", \
#     "--keep-alive", "30", \
#     "--worker-tmp-dir", "/dev/shm", \
#     "--max-requests", "1000", \
#     "--max-requests-jitter", "100"]