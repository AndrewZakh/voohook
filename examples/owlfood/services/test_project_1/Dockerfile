# The service image. The version label is stamped by the pipeline from
# `voohook version --json` (domains[].next) — data, not policy (D8).
FROM python:3.12-slim
WORKDIR /app
COPY app.py requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# LABEL org.opencontainers.image.version is passed via --build-arg by CI
CMD ["python", "app.py"]
