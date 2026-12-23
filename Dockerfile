# CodeMap: React ön yüzü derlenir, FastAPI hem /api'yi hem ön yüzü sunar.
# docker compose ile Neo4j'nin yanında, Render gibi platformlarda tek başına çalışır.

# 1) Ön yüz derlemesi
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# 2) Backend
FROM python:3.12-slim

# GitPython için git; Tree-sitter dilleri hazır tekerleklerle gelir
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY --from=frontend /frontend/dist ./frontend/dist

# Render gibi platformlar portu PORT ortam değişkeniyle verir
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT}"]
