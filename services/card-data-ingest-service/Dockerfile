# card-data-ingest-service. Built from the repo root so libs/ is in reach.
# Layout in the image (and in the dev bind mounts):
#   /app/ingest/      the service package (services/card-data-ingest-service/ingest/), tests in /app/ingest/tests
#   /app/common/     shared package mtg_common (libs/python-common/mtg_common)
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/app/common
WORKDIR /app
COPY services/card-data-ingest-service/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY libs/python-common /app/common
COPY services/card-data-ingest-service/ingest /app/ingest
CMD ["sh", "-c", "exec uvicorn ingest.app:app --host 0.0.0.0 --port ${PORT}"]
