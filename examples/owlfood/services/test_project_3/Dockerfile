# The service image — the slug-only domain still gets its version label
# the same way; it just selects by branch name alone (D2, no triggers).
FROM python:3.12-slim
WORKDIR /app
COPY app.py ./
CMD ["python", "app.py"]
