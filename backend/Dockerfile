FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first so this layer is cached until requirements.txt changes
COPY requirements.txt .
# The cache mount keeps downloaded wheels between builds (not inside the image), so a retry after a network blip
# doesn't start from zero. PIP_NO_CACHE_DIR=0 re-enables pip's cache just for this step.
RUN --mount=type=cache,target=/root/.cache/pip \
    PIP_NO_CACHE_DIR=0 pip install --default-timeout=100 --retries 10 -r requirements.txt

COPY . .

# Don't run as root; the app needs write access only for the local Chroma dir
RUN useradd --create-home --uid 1000 appuser && mkdir -p /app/chroma_db && chown -R appuser /app
USER appuser

# Bake the embedding model into the image (~80 MB). Otherwise every new pod downloads it on first search,
# which is slow and fails on clusters with no outbound internet.
RUN python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction as E; E()(['warm up'])"

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
