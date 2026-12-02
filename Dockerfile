FROM python:3.11-slim

WORKDIR /app

# Runtime uses the standard library only; nothing to install.
COPY aggregator.py ./
COPY ad_aggregator/ ./ad_aggregator/

ENTRYPOINT ["python", "aggregator.py"]
CMD ["--help"]
