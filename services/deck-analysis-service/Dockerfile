# deck-analysis-service. Built from the repo root so libs/ is in reach.
# Layout in the image (and in the dev bind mounts):
#   /app/analysis/      the service package (services/deck-analysis-service/analysis/), tests in /app/analysis/tests
#   /app/common/     shared package mtg_common (libs/python-common/mtg_common)
#   /app/rules/      the rules files (config/rules)
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/app/common
WORKDIR /app
COPY services/deck-analysis-service/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY libs/python-common /app/common
COPY services/deck-analysis-service/analysis /app/analysis
COPY config/rules /app/rules
CMD ["sh", "-c", "exec uvicorn analysis.app:app --host 0.0.0.0 --port ${PORT}"]
