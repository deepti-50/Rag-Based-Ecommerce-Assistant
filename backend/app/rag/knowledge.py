"""
The store-knowledge half of RAG: shipping, returns, payments, FAQ.

Markdown files in app/knowledge/ are split into chunks at each "## heading", embedded into their own
Chroma collection, and searched by meaning when a customer asks a policy question. One chunk = one
topic, so a retrieved chunk answers a question by itself.

The text in app/knowledge/ is SAMPLE policy text. Replace it with the store's real policies; the index
refreshes itself the next time the app starts (or run `python -m app.rag.knowledge`).
"""
import logging
from functools import lru_cache
from pathlib import Path

import chromadb
from chromadb.api.models.Collection import Collection
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.core.config import settings

logger = logging.getLogger("app.rag")
KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"
COLLECTION = "policies"


def load_chunks(directory: Path = KNOWLEDGE_DIR) -> list[dict]:
    chunks = []
    for path in sorted(directory.glob("*.md")):
        title, section, lines, n = path.stem, None, [], 0

        def flush():
            nonlocal n
            body = "\n".join(lines).strip()
            if section and body:
                n += 1
                chunks.append({"id": f"{path.stem}#{n}", "source": path.stem, "section": section,
                               "text": f"{title} - {section}\n{body}"})

        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
            elif line.startswith("## "):
                flush()
                section, lines = line[3:].strip(), []
            else:
                lines.append(line)
        flush()
    return chunks


def sync_index(collection: Collection, directory: Path = KNOWLEDGE_DIR) -> int:
    """Make the collection match the files exactly (upsert current chunks, drop removed ones)."""
    chunks = load_chunks(directory)
    if chunks:
        collection.upsert(
            ids=[c["id"] for c in chunks], documents=[c["text"] for c in chunks],
            metadatas=[{"source": c["source"], "section": c["section"]} for c in chunks],
        )
    stale = set(collection.get(include=[])["ids"]) - {c["id"] for c in chunks}
    if stale:
        collection.delete(ids=list(stale))
    logger.info("knowledge index refreshed chunks=%d removed=%d", len(chunks), len(stale))
    return len(chunks)


@lru_cache
def get_policy_collection() -> Collection:
    client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIR)
    collection = client.get_or_create_collection(
        name=COLLECTION, embedding_function=DefaultEmbeddingFunction(),
        configuration={"hnsw": {"space": "cosine"}},
    )
    sync_index(collection)   # ~20 small chunks: cheap, and means edits to the .md files are always live
    return collection


if __name__ == "__main__":
    print(f"Indexed {sync_index(get_policy_collection())} knowledge chunks.")
