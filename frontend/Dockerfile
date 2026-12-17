# ① 화면 이미지. 빌드 문맥은 저장소 루트 (화면이 contracts/examples 를 가져다 씀): docker compose build web
FROM node:24-slim AS build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY contracts/examples /app/contracts/examples
COPY frontend ./
# /api 를 넘길 주소는 next build 때 굳음. 바꾸면 이미지를 다시 빌드해야 함
ARG SLOTAGENT_API=http://api:8000
ENV SLOTAGENT_API=$SLOTAGENT_API NEXT_TELEMETRY_DISABLED=1
RUN npm run build && npm prune --omit=dev

FROM node:24-slim
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
WORKDIR /app/frontend
COPY --from=build --chown=node:node /app/frontend ./
USER node
# package.json 의 start 는 127.0.0.1 에만 떠서 컨테이너 밖에서 안 보임
CMD ["node_modules/.bin/next", "start", "--hostname", "0.0.0.0"]
