FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir \
    "torch>=2.4" --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/data/policies /app/data/faiss_index /app/policy_docs \
    && cp -r /app/data/policies/* /app/policy_docs/

ENV POLICIES_DIR=/app/policy_docs \
    DATABASE_PATH=/app/data/orders.db \
    FAISS_INDEX_PATH=/app/data/faiss_index \
    PORT=5003

EXPOSE 5003

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl --fail http://localhost:5003/api/health || exit 1

CMD ["gunicorn", "--bind", "0.0.0.0:5003", "--workers", "1", "--threads", "4", "--timeout", "120", "main:app"]
