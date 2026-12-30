# Backend (FastAPI) image. The Streamlit frontend is hosted separately.
FROM python:3.12-slim

RUN useradd --create-home app
WORKDIR /app

COPY requirements-backend.txt .
RUN pip install --no-cache-dir -r requirements-backend.txt

COPY --chown=app:app . .
RUN mkdir -p data logs && chown app:app /app data logs
USER app

ENV APP_ENVIRONMENT=production \
    APP_DEBUG=false \
    ANONYMIZED_TELEMETRY=false \
    TIKTOKEN_CACHE_DIR=/home/app/.cache/tiktoken

# Download the embedding model and tokenizer now, so a cold start doesn't.
RUN python -c "from config.settings import VectorStoreSettings; from services.rag.embeddings import get_embedding_provider; from services.rag.chunking import count_tokens; get_embedding_provider(VectorStoreSettings()).embed_texts(['warm up']); count_tokens('warm up')"

# The host chooses the port through PORT.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
