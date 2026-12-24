FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
WORKDIR /workspace
COPY packs/it_ops/v0.5-350-1224-grading-review1/practice/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY backend/src/slotagent/common/hashing.py /workspace/backend/src/slotagent/common/hashing.py
COPY packs/it_ops/v0.5-350-1224-grading-review1/practice/server.py /workspace/packs/it_ops/v0.5-350-1224-grading-review1/practice/server.py
COPY packs/it_ops/v0.5-350-1224-grading-review1/practice/legacy_server.py /workspace/packs/it_ops/v0.5-350-1224-grading-review1/practice/legacy_server.py
COPY packs/it_ops/v0.5-350-1224-grading-review1/practice/servers.json /workspace/packs/it_ops/v0.5-350-1224-grading-review1/practice/servers.json
COPY packs/it_ops/v0.5-350-1224-grading-review1/data/business_materials.json /workspace/packs/it_ops/v0.5-350-1224-grading-review1/data/business_materials.json
COPY packs/it_ops/v0.5-350-1224-grading-review1/data/operating_policies.json /workspace/packs/it_ops/v0.5-350-1224-grading-review1/data/operating_policies.json
COPY packs/it_ops/v0.5-350-1224-grading-review1/practice/base_server.py /workspace/packs/it_ops/v0.5-350-1224-grading-review1/practice/base_server.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
USER 65534:65534
ENTRYPOINT ["python", "/workspace/packs/it_ops/v0.5-350-1224-grading-review1/practice/server.py"]
