# The service image (per-service truth: the version label comes from
# this service's own release.yml via `voohook version --json`).
FROM python:3.12-slim
WORKDIR /app
COPY app.py ./
CMD ["python", "app.py"]
