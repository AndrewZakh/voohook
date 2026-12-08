# The shared root image: packs the whole product. A change HERE matches no
# domain's triggers — it bumps the PRODUCT version only (the shared-file
# rule from the spec).
FROM python:3.12-slim
WORKDIR /app
COPY services/ /app/services/
CMD ["python", "/app/services/test_project_1/app.py"]
