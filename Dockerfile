# CodeMap backend (FastAPI). docker compose ile Neo4j'nin yanında çalışır.
FROM python:3.12-slim

# GitPython için git; Tree-sitter dilleri hazır tekerleklerle gelir
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend

EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
