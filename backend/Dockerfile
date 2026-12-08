FROM python:3.12-slim

ARG CLOUDVAULT_RELEASE_SHA
ENV CLOUDVAULT_RELEASE_SHA=${CLOUDVAULT_RELEASE_SHA}

WORKDIR /app

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code and migrations
COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app

# Create storage directory for local filesystem provider
RUN mkdir -p /app/storage_data

EXPOSE 8000

# Health check endpoint
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${PORT:-8000}/health/ready" || exit 1

CMD ["sh", "-c", "python -m app.scripts.migrate && exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --no-access-log"]
