# Builds one Python service. docker compose passes SERVICE (ingest or analysis).
# Code layout in the image (and in the dev bind mounts):
#   /app/<SERVICE>/      the service package (py/<SERVICE>/), tests in /app/<SERVICE>/tests
#   /app/common/         shared package mtg_common (py/common/mtg_common)
FROM python:3.12-slim
ARG SERVICE
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/app/common SERVICE=${SERVICE}
WORKDIR /app
COPY ${SERVICE}/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY common /app/common
COPY ${SERVICE} /app/${SERVICE}
CMD ["sh", "-c", "exec uvicorn ${SERVICE}.app:app --host 0.0.0.0 --port ${PORT}"]
