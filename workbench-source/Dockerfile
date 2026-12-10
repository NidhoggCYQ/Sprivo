# Multi-stage build: React 前端静态产物 + Python FastAPI/LangGraph/FastMCP 统一单容器
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
COPY assets/brand ./public/brand
RUN npm run build

FROM python:3.12-slim AS runtime
WORKDIR /app/workbench-source/backend

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 ffmpeg && \
    rm -rf /var/lib/apt/lists/*

COPY backend /app/workbench-source/backend
COPY skills /app/workbench-source/skills
COPY assets /app/workbench-source/assets
COPY eval /app/workbench-source/eval
COPY --from=frontend-builder /build/frontend/dist /app/workbench-source/frontend/dist

RUN pip install --no-cache-dir .

ENV SPRIVO_HOST=0.0.0.0 \
    SPRIVO_PORT=8000 \
    SPRIVO_DATA_DIR=/app/workbench-data \
    SPRIVO_FRONTEND_URL=http://localhost:8000

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
