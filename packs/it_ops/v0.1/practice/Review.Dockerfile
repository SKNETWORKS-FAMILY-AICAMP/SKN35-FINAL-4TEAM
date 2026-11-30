FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
WORKDIR /app
COPY practice/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY runtime/slotagent/common/hashing.py /app/slotagent/common/hashing.py
COPY practice/server.py practice/pilot_server.py practice/review_server.py /app/
COPY practice/servers.json practice/pilot_manifest.json practice/pilot_fixture.json /app/
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65534:65534
ENTRYPOINT ["python", "/app/review_server.py", "--manifest", "/app/pilot_manifest.json", "--data-dir", "/data"]
