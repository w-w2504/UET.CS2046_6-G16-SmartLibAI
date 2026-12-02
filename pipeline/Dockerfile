# ==============================================================================
# Dockerfile - Pipeline Service (CLI ai-library)
# Theo đặc tả Mục 14.6
# ==============================================================================

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/api

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    pkg-config \
    libicu-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY pipeline/requirements.txt pipeline/requirements-embedding.txt ./
RUN pip install -r requirements.txt && pip check

COPY pipeline/ ./pipeline/
# Offline validation and Reader builds share the API's catalog rules.
COPY api/src/ ./api/src/
RUN pip install -e ./pipeline

ENTRYPOINT ["ai-library"]
CMD ["--help"]

