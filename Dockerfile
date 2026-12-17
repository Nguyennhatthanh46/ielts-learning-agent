# Stage 1 — Build React + Vite SPA
FROM node:20-alpine AS frontend-build
WORKDIR /fe
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2 — Single-process FastAPI + SQLite WAL + Built SPA (Hugging Face Spaces)
FROM python:3.11-slim
RUN useradd -m -u 1000 user
WORKDIR /app

COPY pyproject.toml README.md band_descriptors.txt ./
COPY backend ./backend
COPY evals ./evals
COPY scripts ./scripts
COPY skills ./skills
COPY data ./data

RUN pip install --no-cache-dir .
COPY --from=frontend-build /fe/dist /app/frontend/dist
RUN mkdir -p /app/data/runtime && chown -R user:user /app

USER user
ENV HOME=/home/user \
    PYTHONUNBUFFERED=1 \
    LLM_TIMEOUT_SECONDS=90

EXPOSE 7860

CMD ["sh", "-c", "python scripts/prepare_assets.py --index || echo 'Vector index skipped (configure GEMINI_API_KEY or EMBEDDING_PROVIDER=hash in Space Settings)'; exec uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-7860}"]
