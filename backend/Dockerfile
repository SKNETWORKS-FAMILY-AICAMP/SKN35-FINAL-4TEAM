# ① 워커·실행 스크립트 이미지. 빌드 문맥은 저장소 루트: docker compose build worker
# 연습 MCP 서버는 이 컨테이너가 호스트 Docker(소켓 마운트)에 옆 컨테이너로 띄움. API 키는 워커에만 있고 연습 서버에는 안 감.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.6 /uv /usr/local/bin/uv
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
# lightgbm 이 libgomp 를 씀
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH PYTHONPATH=/app/backend/src PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-default-groups --no-install-project

# 코드는 이미지에 굳힘 (실행 기록에 이미지 digest 를 남기면 코드까지 고정)
COPY contracts /app/contracts
COPY packs /app/packs
COPY scripts /app/scripts
COPY backend/db /app/backend/db
COPY backend/src /app/backend/src
# Only the user-facing guide is added as a retrieval source.
COPY docs/chatbot/user-guide/slotagent_user_manual.md /app/docs/chatbot/user-guide/slotagent_user_manual.md

CMD ["python", "-m", "slotagent.workers.eng_serve", "--stdio", "/work/pilot_servers_1205.json", "--grade", "--stats"]
